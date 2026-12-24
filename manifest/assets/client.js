// Runs inside every canvas. Carries what the user does to the agent, performs what the agent answers.
(() => {
  const key = window.__manifestKey;
  const post = (path, body) => fetch('/__manifest/' + path, {
    method: 'POST', headers: { 'X-Manifest-Key': key, 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }).then(r => { if (!r.ok) throw new Error('bridge refused ' + path); return r.json(); });

  const handlers = {}, eventFns = [], readyFns = [], resolvers = {};
  const open = new Map();            // moments still waiting for the agent
  const moments = [];                // for the feedback picker
  const assumptions = new Map();
  let chain = Promise.resolve(), cut = 0, replaying = false, ready = false, sending = 0, playing = 0;

  const problem = message => { if (!replaying) post('error', { message }).catch(() => {}); };
  addEventListener('error', e => problem(`${e.message} (${e.filename}:${e.lineno})`));
  addEventListener('unhandledrejection', e => problem('unhandled rejection: ' + e.reason));

  // ---- text with {green}markup{/}
  const COLORS = 'black red green yellow blue magenta cyan white gray'.split(' ');
  const TAG = new RegExp(`\\{(\\/|${COLORS.join('|')}|bold|dim|italic|underline|inverse)\\}`, 'g');
  function styled(text) {
    for (const m of text.matchAll(/\{([a-z]+)\}(?=.*?\{\/\})/g))
      if (!m[0].match(TAG)) problem(`unknown text style ${m[0]} was shown as plain text`);
    const root = document.createDocumentFragment();
    let at = root, last = 0;
    const put = s => { if (s) at.append(s); };
    for (const m of text.matchAll(TAG)) {
      put(text.slice(last, m.index));
      last = m.index + m[0].length;
      if (m[1] === '/') at = root;   // {/} resets everything, as in a terminal
      else { const s = document.createElement('span'); s.className = 'mf-' + m[1]; at.append(s); at = s; }
    }
    put(text.slice(last));
    return root;
  }
  function lineEl(text) {
    const d = document.createElement('div');
    d.className = 'mf-line';
    d.append(styled(text));
    if (!d.textContent) d.append('\u200b');
    return d;
  }

  const momentEl = id => document.querySelector(`[data-moment="${id}"]`);
  const outEl = id => { const m = momentEl(id); return m && (m.querySelector('[data-out]') || m); };

  // ---- performing a reply
  async function perform(rec) {
    const live = !replaying, token = cut, target = rec.replaces || rec.to[0];
    const stopped = () => live && token !== cut;
    const sleep = ms => live ? new Promise(r => {
      const end = performance.now() + ms;
      (function tick() { stopped() || performance.now() >= end ? r() : setTimeout(tick, Math.min(30, end - performance.now())); })();
    }) : null;
    let pace = 0;
    playing++;
    paint();
    if (rec.replaces && outEl(target)) outEl(target).textContent = '';
    for (const s of rec.steps) {
      if (stopped()) break;
      try {
        if (s.op === 'wait') await sleep(s.ms);
        else if (s.op === 'pace') pace = s.ms;
        else if (s.op === 'say') { if (live) say(s.body); }
        else if (s.op === 'text' || s.op === 'line') {
          const out = outEl(target);
          if (!out) { problem(`no [data-moment="${target}"] element to print text into; use %% html <selector>`); continue; }
          if (s.op === 'line' && out.lastElementChild) out.lastElementChild.remove();
          for (const l of s.body.split('\n')) {
            if (stopped()) break;
            out.append(lineEl(l));
            manifest.onprint?.();
            if (pace) await sleep(pace);
          }
        } else if (s.op === 'emit') {
          if (!handlers[s.name]) problem(`canvas has no handler for "${s.name}"`);
          for (const f of handlers[s.name] || []) await f(s.data, { live, moment: target });
        } else if (s.op === 'js') {
          await new (async () => {}).constructor('manifest', 'live', s.body)(manifest, live);
        } else {
          const el = document.querySelector(s.sel);
          if (!el) { problem(`%% ${s.op} ${s.sel}: nothing matches that selector`); continue; }
          if (s.op === 'html') el.innerHTML = s.body;
          else if (s.op === 'append') el.insertAdjacentHTML('beforeend', s.body);
          else if (s.op === 'remove') el.remove();
        }
      } catch (e) { problem(`%% ${s.op}: ${e.message}`); }
    }
    playing--;
    if (rec.done) for (const id of rec.to) {
      open.delete(id);
      resolvers[id]?.();
      delete resolvers[id];
    }
    paint();
    if (live) settleDock();
    if (live && rec.done && target) snapshot(target);
  }

  function snapshot(id) {
    const c = document.documentElement.cloneNode(true);
    c.querySelectorAll('script, #manifest-dock').forEach(n => n.remove());
    post('snapshot', { id, html: '<!doctype html>\n' + c.outerHTML }).catch(() => {});
  }

  // ---- records from the bridge
  function take(rec) {
    if (rec.t === 'event') {
      if (!rec.quiet) open.set(rec.id, rec);
      if (rec.type !== 'feedback' && rec.type !== 'approve') { moments.push(rec); approved = false; }
      else if (rec.type === 'approve') approved = true;
      for (const f of eventFns) try { f(rec, { live: !replaying }); } catch (e) { problem(e.message); }
      paint();
      return;
    }
    if (rec.t !== 'reply') return;
    const target = rec.replaces || rec.to[0];
    if (rec.replaces) approved = false;
    rec.assume.forEach(a => assumptions.set(a.id, { ...a, moment: target }));
    rec.retract.forEach(id => assumptions.delete(id));
    return perform(rec);
  }

  addEventListener('DOMContentLoaded', () => {
    buildDock();
    const es = new EventSource('/__manifest/stream?k=' + encodeURIComponent(key));
    es.onopen = () => { offline = false; paint(); };
    es.onerror = () => { offline = true; paint(); };
    es.onmessage = m => {
      const msg = JSON.parse(m.data);
      if (msg.kind === 'reload') return location.reload();
      if (msg.kind === 'record') {
        // The user's own action shows at once; only the agent's replies queue behind playback.
        if (msg.record.t === 'event') take(msg.record);
        else chain = chain.then(() => take(msg.record));
        return;
      }
      chain = chain.then(async () => {
        replaying = true;
        for (const r of msg.records) await take(r);
        replaying = false;
        ready = true;
        paint();
        readyFns.forEach(f => f({ replayed: msg.records.length > 0 }));
        settleDock();
      });
    };
  });

  // ---- public API for canvases
  const manifest = window.manifest = {
    async send(type, data = {}, { quiet = false } = {}) {
      sending++; paint();
      try {
        const rec = await post('event', { type, data, quiet });
        if (!quiet) await new Promise(r => { resolvers[rec.id] = r; });
        return rec.id;
      } catch (e) { offline = true; throw e; }
      finally { sending--; paint(); }
    },
    on(name, fn) { (handlers[name] ||= []).push(fn); },
    onEvent(fn) { eventFns.push(fn); },
    ready(fn) { ready ? fn({ replayed: moments.length > 0 }) : readyFns.push(fn); },
    interrupt() { cut++; },
    get busy() { return sending > 0 || open.size > 0 || playing > 0; },
    get playing() { return playing > 0; },
    styled, moment: momentEl, out: outEl, onprint: null,
  };

  // ---- anything marked data-act reaches the agent without extra code
  const val = el => el.type === 'password' ? `(hidden, ${el.value.length} chars)`
    : el.type === 'checkbox' ? el.checked
    : el.type === 'file' ? [...el.files].map(f => ({ name: f.name, size: f.size, type: f.type }))
    : el.type === 'select-multiple' ? [...el.selectedOptions].map(o => o.value) : el.value;
  function fields(scope) {
    const o = {};
    scope.querySelectorAll('input[name],select[name],textarea[name]').forEach(el => {
      if (el.type === 'radio' && !el.checked) return;
      o[el.name] = val(el);
    });
    return o;
  }
  function act(el, extra) {
    if (manifest.busy) return nudge();
    const { act: type, ...data } = el.dataset;
    const f = fields(el.closest('[data-scope]') || (el.matches('form') ? el : document));
    if (Object.keys(f).length) data.fields = f;
    manifest.send(type, { ...data, ...extra }).catch(() => {});
  }
  const FIELD = 'input:not([type=button]):not([type=submit]),select,textarea';
  document.addEventListener('click', e => {
    const el = e.target.closest?.('[data-act]');
    if (!el || el.matches('form') || el.matches(FIELD)) return;
    e.preventDefault();
    act(el, { label: (el.getAttribute('aria-label') || el.innerText || '').trim().slice(0, 80) });
  });
  document.addEventListener('submit', e => {
    e.preventDefault();              // a canvas never navigates away
    if (e.target.matches('[data-act]')) act(e.target, e.submitter?.value ? { button: e.submitter.value } : {});
  });
  document.addEventListener('change', e => {
    if (e.target.matches?.('[data-act]') && e.target.matches(FIELD)) act(e.target, { value: val(e.target) });
  });

  // ---- the dock: the one part of the page that is not the product
  let dock, $, stars = 0, offline = false, approved = false, alone = null, silent = false;
  function buildDock() {
    const host = document.createElement('div');
    host.id = 'manifest-dock';
    document.body.append(host);
    dock = host.attachShadow({ mode: 'open' });
    dock.innerHTML = `<style>
      :host{all:initial;position:fixed;right:16px;bottom:16px;z-index:2147483647;font:13px/1.45 system-ui,sans-serif;color:#1d1b26}
      *{box-sizing:border-box;font:inherit} [hidden]{display:none!important}
      button{cursor:pointer;border:0;background:none;color:inherit}
      button:focus-visible,textarea:focus-visible,select:focus-visible{outline:2px solid #6b4eff;outline-offset:2px}
      .col{display:flex;flex-direction:column;align-items:flex-end;gap:8px}
      .pill{display:flex;align-items:center;gap:8px;padding:8px 14px;border-radius:99px;background:#fff;box-shadow:0 2px 14px #0004;font-weight:550}
      .dot{width:8px;height:8px;border-radius:50%;background:#2aa66a}
      .busy .dot{background:#6b4eff;animation:p 1s infinite alternate}.off .dot{background:#d33}
      .nudge{animation:n .3s}
      @keyframes p{to{opacity:.25}}@keyframes n{50%{transform:translateX(-6px)}}
      @media (prefers-reduced-motion:reduce){.busy .dot,.nudge{animation:none}}
      .panel,.say{width:320px;max-width:calc(100vw - 32px);background:#fff;border-radius:14px;box-shadow:0 6px 30px #0005;padding:14px}
      .panel{max-height:75vh;overflow:auto;display:grid;gap:10px}
      .say{white-space:pre-wrap;display:flex;gap:8px;justify-content:space-between}
      select,textarea{width:100%;border:1px solid #cfccda;border-radius:8px;padding:7px;background:#fff;color:inherit}
      textarea{min-height:70px;resize:vertical}
      .stars button{font-size:22px;line-height:1;padding:2px 4px;color:#c9c5d6}.stars .on{color:#e8a100}
      .row{display:flex;gap:8px}.row button{flex:1;padding:8px;border-radius:8px;background:#eceaf4;font-weight:550}
      .row .go{background:#6b4eff;color:#fff}
      ul{margin:0;padding-left:18px;color:#55516a}b{font-weight:600}p{margin:0}
    </style><div class="col">
      <div class="say" role="status" hidden><span></span><button aria-label="Dismiss message">✕</button></div>
      <div class="panel" hidden>
        <label>About<select></select></label>
        <div class="stars" role="group" aria-label="How right does it feel?">${[1, 2, 3, 4, 5].map(n => `<button data-n="${n}" aria-label="${n} of 5">★</button>`).join('')}</div>
        <textarea aria-label="Feedback" placeholder="What should feel different?"></textarea>
        <div class="guesses" hidden><b>Guesses I made for you</b><ul></ul></div>
        <p class="confirm" hidden>Approving makes everything you experienced, and the guesses above, the agreed idea.</p>
        <div class="row"><button class="send">Send feedback</button><button class="go">This is it</button></div>
      </div>
      <button class="pill" aria-expanded="false"><span class="dot"></span><span class="label"></span></button>
    </div>`;
    $ = s => dock.querySelector(s);
    const text = $('textarea'), sel = $('select');
    const setStars = n => { stars = n; dock.querySelectorAll('.stars button').forEach(b => b.classList.toggle('on', +b.dataset.n <= n)); };
    const unconfirm = () => { $('.confirm').hidden = true; $('.go').textContent = 'This is it'; };
    const toggle = show => {
      $('.panel').hidden = !show;
      $('.pill').setAttribute('aria-expanded', show);
      unconfirm();
      if (!show) return;
      sel.replaceChildren(new Option('The whole idea', ''), ...moments.slice().reverse().map(m => new Option(describe(m), m.id)));
      sel.value = moments.at(-1)?.id || '';
      $('.guesses').hidden = !assumptions.size;
      $('ul').replaceChildren(...[...assumptions.values()].map(a => Object.assign(document.createElement('li'), { textContent: a.text })));
    };
    $('.pill').onclick = () => toggle($('.panel').hidden);
    dock.querySelectorAll('.stars button').forEach(b => { b.onclick = () => setStars(+b.dataset.n); });
    $('.say button').onclick = () => { $('.say').hidden = true; };
    const done = () => { text.value = ''; setStars(0); toggle(false); };
    $('.send').onclick = () => {
      const comment = text.value.trim();
      if (!comment && !stars) return text.focus();
      // A happy rating with no words needs no answer, so it does not interrupt the agent.
      manifest.send('feedback', { about: sel.value || null, rating: stars || null, comment },
        { quiet: !comment && stars >= 4 }).catch(() => {});
      done();
    };
    $('.go').onclick = () => {
      if ($('.confirm').hidden) { $('.confirm').hidden = false; $('.go').textContent = 'Yes, approve'; return; }
      manifest.send('approve', { rating: stars || null, comment: text.value.trim() }).catch(() => {});
      done();
    };
    // Typing in the dock must not trigger the product's own shortcuts.
    for (const t of ['keydown', 'keyup', 'keypress', 'paste']) host.addEventListener(t, e => e.stopPropagation());
    paint();
  }
  // Stay out of the product's way: if the pill covers a control, use a free corner.
  const CORNERS = [['bottom', 'right'], ['top', 'right'], ['bottom', 'left'], ['top', 'left']];
  function settleDock() {
    if (!dock || !$('.panel').hidden) return;
    const host = dock.host, { width: w, height: h } = $('.pill').getBoundingClientRect();
    const covers = ([v, x]) => {
      const left = x === 'left' ? 16 : innerWidth - 16 - w, top = v === 'top' ? 16 : innerHeight - 16 - h;
      return [0, .5, 1].some(i => [0, .5, 1].some(j => document.elementsFromPoint(left + i * (w - 1), top + j * (h - 1))
        .some(el => el !== host && el.closest('button,a,input,select,textarea,[role=button],[data-act]:not(form)'))));
    };
    const [v, x] = CORNERS.find(c => !covers(c)) || CORNERS[0];
    for (const side of ['top', 'bottom', 'left', 'right']) host.style[side] = side === v || side === x ? '16px' : 'auto';
    $('.col').style.flexDirection = v === 'top' ? 'column-reverse' : 'column';
    $('.col').style.alignItems = x === 'left' ? 'flex-start' : 'flex-end';
  }
  addEventListener('resize', settleDock);
  function describe(m) {
    const d = m.data || {}, s = d.text ?? d.label ?? d.value ?? '';
    return `${m.id} · ${m.type}${s ? ': ' + String(s).slice(0, 40) : ''}`;
  }
  function say(t) { $('.say span').textContent = t; $('.say').hidden = false; }
  function nudge() { const p = $('.pill'); p.classList.remove('nudge'); void p.offsetWidth; p.classList.add('nudge'); }
  function paint() {
    const thinking = (sending || open.size) && !playing;
    document.documentElement.toggleAttribute('data-manifest-busy', manifest.busy);
    if (!thinking) { clearTimeout(alone); alone = null; silent = false; }
    else alone ||= setTimeout(() => { silent = true; paint(); }, 60000);
    if (!dock) return;
    $('.pill').className = 'pill' + (offline ? ' off' : thinking ? ' busy' : '');
    $('.label').textContent = offline ? 'Agent disconnected' : silent ? 'No answer yet. Tell the agent “continue”' : thinking ? 'Agent is imagining…'
      : approved ? 'Approved' : 'How does it feel?';
  }
})();
