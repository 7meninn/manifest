#!/usr/bin/env python3
"""Live bridge between a browser canvas and the agent. Standard library only.

  bridge.py start DIR [--no-open]     serve DIR/canvas.html and open the browser
  bridge.py wait  [-s DIR] [-t SEC]   block until the user does something
  bridge.py reply [-s DIR] [--wait]   perform a reply script read from stdin
  bridge.py reload [-s DIR] [--fresh] reload the page after editing canvas.html
  bridge.py status|export|stop [-s DIR]
"""
import argparse, hmac, json, os, queue, re, secrets, shutil, subprocess, sys, threading, time
import urllib.error, urllib.request, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from mimetypes import guess_type
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

ASSETS = Path(__file__).resolve().parent.parent / "assets"
META = ("feedback", "approve")          # events about the idea, not moments inside it
IDLE_EXIT = 3 * 3600
# How long one wait may block. Antigravity moves it to the background and wakes the agent when it
# ends, so there one long wait is best: every early return is a chance for the agent to walk away.
WAIT = IDLE_EXIT if "ANTIGRAVITY_AGENT" in os.environ else 540
MAX_BODY = 20_000_000


# ---------------------------------------------------------------- reply script
class ScriptError(ValueError):
    pass


STYLES = set("black red green yellow blue magenta cyan white gray "
             "bold dim italic underline inverse".split())
BODY_OPS = {"text", "line", "html", "append", "js", "emit", "say"}


def parse_script(src):
    """Turn the %% script into a reply record. See SKILL.md for the grammar."""
    out = {"to": [], "steps": [], "assume": [], "retract": [], "replaces": None, "done": True}
    cur = {"op": "text", "body": []}

    def flush():
        nonlocal cur
        if cur is None:
            return
        body = "\n".join(cur.pop("body"))
        op = cur["op"]
        if op in ("text", "line"):
            for tag in re.findall(r"\{([a-z]+)\}(?=.*?\{/\})", body):
                if tag not in STYLES:
                    raise ScriptError(f"unknown text style {{{tag}}}; use one of: {' '.join(sorted(STYLES))}")
        if op == "text" and not body.strip() and not cur.get("explicit"):
            cur = None
            return
        cur.pop("explicit", None)
        if op == "emit":
            try:
                cur["data"] = json.loads(body) if body.strip() else None
            except json.JSONDecodeError as e:
                raise ScriptError(f"%% emit {cur['name']}: body is not valid JSON ({e})")
        else:
            cur["body"] = body
        out["steps"].append(cur)
        cur = None

    for n, line in enumerate(src.rstrip("\n").split("\n"), 1):
        if line.startswith("\\%%"):
            line = line[1:]
        elif line.startswith("%%"):
            word, _, arg = line[2:].strip().partition(" ")
            arg = arg.strip()
            flush()
            if word in BODY_OPS:
                cur = {"op": word, "body": [], "explicit": True}
                if word in ("html", "append"):
                    if not arg:
                        raise ScriptError(f"line {n}: %% {word} needs a CSS selector")
                    cur["sel"] = arg
                elif word == "emit":
                    if not arg:
                        raise ScriptError(f"line {n}: %% emit needs a name")
                    cur["name"] = arg
                elif arg:               # "%% line done" means the same as putting it below
                    cur["body"].append(arg)
            elif word in ("wait", "pace"):
                if not arg.isdigit():
                    raise ScriptError(f"line {n}: %% {word} needs milliseconds")
                out["steps"].append({"op": word, "ms": int(arg)})
            elif word == "remove" and arg:
                out["steps"].append({"op": "remove", "sel": arg})
            elif word in ("to", "retract") and arg:
                out[word] += re.split(r"[\s,]+", arg)
            elif word == "replaces" and arg:
                out["replaces"] = arg
            elif word == "assume" and arg:
                out["assume"].append(arg)
            elif word == "more":
                out["done"] = False
            else:
                raise ScriptError(f"line {n}: unknown or incomplete directive {line!r} "
                                  "(start the line with \\%% to print it literally)")
            continue
        if cur is None:
            if not line.strip():
                continue
            cur = {"op": "text", "body": []}
        cur["body"].append(line)
    flush()
    return out


# ---------------------------------------------------------------- session state
class Session:
    def __init__(self, root):
        self.root, self.log = root, root / "log.jsonl"
        self.cv = threading.Condition()
        self.records, self.clients, self.errors, self.unseen = [], [], [], []
        self.delivered = set()
        self.touched = self.active = time.time()
        if self.log.exists():
            for line in self.log.read_text("utf-8").splitlines():
                try:
                    self.records.append(json.loads(line))
                except json.JSONDecodeError:
                    pass                # a half-written last line after a crash

    def add(self, rec):                 # caller holds cv
        rec["at"] = round(time.time(), 2)
        self.records.append(rec)
        with self.log.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        self.push({"kind": "record", "record": rec}, len(self.records))
        self.cv.notify_all()

    def push(self, msg, ident=None):
        for q in self.clients:
            q.put((msg, ident))

    def events(self):
        return [r for r in self.records if r["t"] == "event"]

    def open_events(self):
        done = {i for r in self.records if r["t"] == "reply" and r["done"] for i in r["to"]}
        return [e for e in self.events() if not e.get("quiet") and e["id"] not in done]

    def event(self, type_, data, quiet):
        with self.cv:
            rec = {"t": "event", "id": f"m{len(self.events()) + 1}", "type": type_,
                   "data": data, "quiet": quiet}
            if quiet:
                self.unseen.append(rec)
            self.active = time.time()
            self.add(rec)
            return rec

    def reply(self, rep):
        with self.cv:
            ids = {e["id"] for e in self.events()}
            pending = [e["id"] for e in self.open_events()]
            if not rep["to"]:
                known = [i for i in pending if i in self.delivered]
                if len(known) > 1:
                    raise ScriptError(f"several moments are waiting ({', '.join(known)}): "
                                      "say which with %% to <id>")
                rep["to"] = known
                if not known and not rep["replaces"] and any(x["op"] in ("text", "line") for x in rep["steps"]):
                    raise ScriptError("this text answers no moment. Run `wait` to see what the user did")
            for i in rep["to"] + ([rep["replaces"]] if rep["replaces"] else []):
                if i not in ids:
                    raise ScriptError(f"no such moment: {i}")
            n = sum(len(r["assume"]) for r in self.records if r["t"] == "reply")
            rep["assume"] = [{"id": f"a{n + k}", "text": a} for k, a in enumerate(rep["assume"], 1)]
            rep["t"] = "reply"
            self.add(rep)

    def wait(self, timeout):
        end = time.time() + timeout
        with self.cv:
            while not self.open_events() and time.time() < end:
                self.cv.wait(min(1.0, max(0.01, end - time.time())))
                self.touched = time.time()
            events = self.open_events()
            self.delivered |= {e["id"] for e in events}
            res = {"events": events, "notes": self.unseen, "errors": self.errors,
                   "browser": bool(self.clients), "quiet": time.time() - self.active}
            self.unseen, self.errors = [], []
            return res

    def replay(self):
        start = max((i + 1 for i, r in enumerate(self.records) if r["t"] == "fresh"), default=0)
        return self.records[start:]


def final_moments(records):
    """What each moment looked like in the end, after corrections."""
    moments, feedback, assumed, approved = {}, [], {}, None
    canvas = 1
    for r in records:
        if r["t"] == "fresh":
            canvas += 1
        elif r["t"] == "event":
            if r["type"] == "feedback":
                feedback.append({"id": r["id"], **(r["data"] or {})})
            elif r["type"] == "approve":
                approved = {"id": r["id"], "at": r["at"], **(r["data"] or {})}
            else:
                approved = None         # they kept exploring: approval must be given again
                moments[r["id"]] = {"id": r["id"], "canvas": canvas, "type": r["type"],
                                    "input": r["data"], "response": [], "revisions": 0}
                cut = (r["data"] or {}).get("during") if r["type"] == "interrupt" else None
                if cut in moments:      # the script went on, but this is all the user saw
                    moments[cut]["seen"] = r["data"].get("visible")
        elif r["t"] == "reply":
            target = r["replaces"] or (r["to"][0] if r["to"] else None)
            if r["replaces"]:
                if target in moments:
                    moments[target]["response"] = []
                    moments[target].pop("seen", None)
                    moments[target]["revisions"] += 1
                if approved:
                    approved = None
            if target in moments:
                moments[target]["response"] += [s for s in r["steps"] if s["op"] != "say"]
            for a in r["assume"]:
                assumed[a["id"]] = {**a, "moment": target}
            for i in r["retract"]:
                assumed.pop(i, None)
    return {"approved": approved, "moments": list(moments.values()),
            "assumptions": list(assumed.values()), "feedback": feedback}


# ---------------------------------------------------------------- server
def serve(root):
    S, key = Session(root), secrets.token_urlsafe(18)

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def out(self, body, code=200, ctype="application/json"):
            if not isinstance(body, bytes):
                body = (body if isinstance(body, str) else json.dumps(body)).encode()
            self.send_response(code)
            if ctype.startswith("text/") or ctype == "application/json":
                ctype += "; charset=utf-8"
            for k, v in (("Content-Type", ctype), ("Content-Length", str(len(body))),
                         ("Cache-Control", "no-store"), ("Referrer-Policy", "no-referrer"),
                         ("X-Content-Type-Options", "nosniff")):
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def allowed(self, q):
            given = self.headers.get("X-Manifest-Key") or q.get("k", [""])[0]
            return hmac.compare_digest(given.encode(), key.encode())

        def local(self):                # refuse DNS-rebinding hosts
            return (self.headers.get("Host") or "").rsplit(":", 1)[0] in ("localhost", "127.0.0.1")

        def do_GET(self):
            S.touched = time.time()
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if not self.local():
                return self.out("forbidden", 403, "text/plain")
            if u.path == "/__manifest/client.js":
                return self.out((ASSETS / "client.js").read_bytes(), ctype="text/javascript")
            if u.path.startswith("/files/"):
                base = (root / "files").resolve()
                f = (base / unquote(u.path[7:])).resolve()
                if f.is_file() and base in f.parents:
                    return self.out(f.read_bytes(), ctype=guess_type(f.name)[0] or "application/octet-stream")
                return self.out("not found", 404, "text/plain")
            if u.path not in ("/", "/__manifest/stream", "/__manifest/wait", "/__manifest/status"):
                return self.out("not found", 404, "text/plain")
            if not self.allowed(q):
                return self.out("Open the full link the agent gave you.", 403, "text/plain")
            if u.path == "/":
                page = (root / "canvas.html").read_text("utf-8")
                inject = (f"<script>window.__manifestKey={json.dumps(key)}</script>"
                          '<script src="/__manifest/client.js"></script>')
                page, n = re.subn(r"(?i)<head(\s[^>]*)?>", lambda m: m.group(0) + inject, page, count=1)
                return self.out(page if n else "<!doctype html>" + inject + page, ctype="text/html")
            if u.path.endswith("/stream"):
                return self.stream()
            if u.path.endswith("/wait"):
                return self.out(S.wait(float(q.get("t", ["540"])[0])))
            with S.cv:
                self.out({"browser": len(S.clients), "waiting": [e["id"] for e in S.open_events()],
                          "moments": len(S.events())})

        def stream(self):
            q = queue.Queue()
            with S.cv:
                last = self.headers.get("Last-Event-ID", "")
                if last.isdigit():      # dropped connection: send only what was missed
                    for i, r in enumerate(S.records[int(last):], int(last) + 1):
                        q.put(({"kind": "record", "record": r}, i))
                else:
                    q.put(({"kind": "replay", "records": S.replay()}, len(S.records)))
                S.clients.append(q)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            try:
                while True:
                    try:
                        msg, ident = q.get(timeout=10)
                        head = f"id: {ident}\n" if ident is not None else ""
                        self.wfile.write(f"{head}data: {json.dumps(msg)}\n\n".encode())
                    except queue.Empty:
                        self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    S.touched = time.time()
            except OSError:
                pass
            finally:
                with S.cv:
                    S.clients.remove(q)

        def do_POST(self):
            S.touched = time.time()
            size = int(self.headers.get("Content-Length") or 0)
            if size > MAX_BODY:
                self.close_connection = True
                return self.out("too large", 413, "text/plain")
            raw = self.rfile.read(size)
            if not self.local() or not self.allowed({}):
                return self.out("forbidden", 403, "text/plain")
            path = urlparse(self.path).path
            try:
                d = json.loads(raw or b"{}")
                if path == "/__manifest/event":
                    return self.out(S.event(str(d["type"]), d.get("data"), bool(d.get("quiet"))))
                if path == "/__manifest/error":
                    with S.cv:
                        S.errors.append(str(d["message"])[:500])
                    return self.out({})
                if path == "/__manifest/snapshot":
                    if re.fullmatch(r"m\d+", d["id"]):
                        (root / "snapshots").mkdir(exist_ok=True)
                        (root / "snapshots" / f"{d['id']}.html").write_text(d["html"], "utf-8")
                    return self.out({})
                if path == "/__manifest/reply":
                    S.reply(parse_script(d["script"]))
                    return self.out({})
                if path == "/__manifest/reload":
                    with S.cv:
                        if d.get("fresh"):
                            S.add({"t": "fresh"})
                        S.push({"kind": "reload"})
                    return self.out({})
                if path == "/__manifest/stop":
                    self.out({})
                    return threading.Thread(target=server.shutdown).start()
            except (KeyError, TypeError, ValueError) as e:
                return self.out({"error": str(e)}, 400)
            self.out("not found", 404, "text/plain")

    server = ThreadingHTTPServer(("127.0.0.1", 0), H)
    server.daemon_threads = True
    info = root / "server.json"
    info.touch(mode=0o600)
    info.write_text(json.dumps({"port": server.server_port, "key": key, "pid": os.getpid()}))

    def reaper():
        while time.time() - S.touched < IDLE_EXIT:
            time.sleep(30)
        server.shutdown()
    threading.Thread(target=reaper, daemon=True).start()
    try:
        server.serve_forever()
    finally:
        info.unlink(missing_ok=True)


# ---------------------------------------------------------------- command line
def call(root, path, body=None, timeout=15):
    try:
        info = json.loads((root / "server.json").read_text())
    except (OSError, ValueError):
        raise ConnectionError(f"no bridge running for {root}")
    req = urllib.request.Request(
        f"http://127.0.0.1:{info['port']}/__manifest/{path}",
        data=None if body is None else json.dumps(body).encode(),
        headers={"X-Manifest-Key": info["key"], "Content-Type": "application/json"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # never via a proxy
    try:
        with opener.open(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read())["error"]
        except (ValueError, KeyError, TypeError):
            msg = str(e)
        sys.exit(f"rejected, nothing was shown to the user: {msg}")
    except urllib.error.URLError as e:
        raise ConnectionError(f"bridge for {root} is not answering ({e.reason})")


def alive(root):
    try:
        call(root, "status", timeout=3)
        return True
    except (ConnectionError, OSError):
        return False


def find_session(given):
    if given:
        return Path(given).resolve()
    live = [p.parent for p in Path.cwd().glob(".manifest/*/server.json") if alive(p.parent)]
    if len(live) == 1:
        return live[0].resolve()
    sys.exit("say which session with -s DIR; running here: " + (", ".join(map(str, live)) or "none"))


def open_browser(url):
    for tool in ("wslview", "open", "xdg-open"):
        if shutil.which(tool):
            subprocess.Popen([tool, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
    webbrowser.open(url)


def show_wait(root, seconds):
    try:
        r = call(root, f"wait?t={seconds}", timeout=seconds + 15)
    except KeyboardInterrupt:
        sys.exit(130)
    for m in r["errors"]:
        print(f"CANVAS ERROR: {m}")
    for e in r["notes"]:
        print(f"note [{e['id']}] {e['type']} {json.dumps(e['data'], ensure_ascii=False)}")
    for e in r["events"]:
        print(f"[{e['id']}] {e['type']} {json.dumps(e['data'], ensure_ascii=False)}")
    if not r["events"]:
        print("IDLE: nothing happened yet." + ("" if r["browser"] else " No browser tab is connected."))
        if r["quiet"] < 2 * WAIT:
            print("Run `wait` again now. Never end your turn unless a `wait` is running.")
        else:
            print(f"Quiet for a while. Run `wait -t {IDLE_EXIT}` in the background, then tell the user "
                  "the canvas is still open.")


def main():
    for s in (sys.stdin, sys.stdout):
        s.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("start", "_serve"):
        c = sub.add_parser(name)
        c.add_argument("dir")
        c.add_argument("--no-open", action="store_true")
    for name in ("wait", "reply", "reload", "status", "export", "stop"):
        c = sub.add_parser(name)
        c.add_argument("-s", "--session")
        c.add_argument("-t", "--timeout", type=int, default=WAIT)
        if name == "reply":
            c.add_argument("--wait", action="store_true")
        if name == "reload":
            c.add_argument("--fresh", action="store_true")
    a = p.parse_args()

    if a.cmd == "_serve":
        return serve(Path(a.dir).resolve())
    if a.cmd == "start":
        root = Path(a.dir).resolve()
        if not (root / "canvas.html").is_file():
            sys.exit(f"write {root / 'canvas.html'} first (templates are in {ASSETS})")
        if not alive(root):
            (root / "server.json").unlink(missing_ok=True)
            (root / ".gitignore").write_text("server.json\nserver.log\n")
            with (root / "server.log").open("w") as err:
                subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "_serve", str(root)],
                                 stdin=subprocess.DEVNULL, stdout=err, stderr=err, start_new_session=True)
            for _ in range(100):
                if alive(root):
                    break
                time.sleep(0.05)
            else:
                sys.exit(f"bridge did not start:\n{(root / 'server.log').read_text()}")
        info = json.loads((root / "server.json").read_text())
        url = f"http://localhost:{info['port']}/?k={info['key']}"
        if not a.no_open:
            open_browser(url)
        print(url)
        return print("Now, in one message: give the user this link and call `wait`. "
                     "Never end your turn unless a `wait` is running: it is what wakes you.")

    root = find_session(a.session)
    if a.cmd == "export":
        log = root / "log.jsonl"
        lines = log.read_text("utf-8").splitlines() if log.exists() else []
        final = final_moments([json.loads(x) for x in lines])
        (root / "moments.json").write_text(json.dumps(final, indent=2, ensure_ascii=False) + "\n", "utf-8")
        print(f"{root / 'moments.json'}: {len(final['moments'])} moments, "
              f"{len(final['assumptions'])} standing assumptions, "
              f"approved: {'yes' if final['approved'] else 'NO'}")
        if final["approved"]:
            print(f"Now read {ASSETS.parent / 'references' / 'contract.md'} and write {root / 'SPEC.md'} "
                  "in exactly that structure: rules, then Given/When/Then scenarios.")
        return
    if a.cmd == "reply":
        call(root, "reply", {"script": sys.stdin.read()})
        if a.wait:
            show_wait(root, a.timeout)
    elif a.cmd == "wait":
        show_wait(root, a.timeout)
    elif a.cmd == "reload":
        call(root, "reload", {"fresh": a.fresh})
    elif a.cmd == "stop":
        call(root, "stop", {})
    elif a.cmd == "status":
        print(json.dumps(call(root, "status")))


if __name__ == "__main__":
    try:
        main()
    except ConnectionError as e:
        sys.exit(str(e))
