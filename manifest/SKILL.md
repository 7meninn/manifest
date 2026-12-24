---
name: manifest
description: "ALWAYS use when the user has an idea for something new and wants to try it, play with it, see it or feel it before it is made ('can I try it first', 'let me play with it', 'I want to feel what it would be like', 'manifest this', 'bring my idea to life'), or says the idea is vague, hard to explain, or that you might not get what they mean. Use it instead of describing the idea in chat, asking a list of questions, or coding a mockup or prototype. It opens a live canvas in the browser (a terminal, an app screen, a chat, a device, whatever suits the idea) where the user really uses the idea while you improvise every response, until they say 'this is it'. The approved session becomes the spec and the test scenarios. Works for any idea, such as a CLI, bot, web or mobile app, game, API, voice assistant, hardware or service."
---

# Manifest

The user has something in their head. Words lose most of it, and neither of you can tell what was lost until it is built wrong. So let them use the idea right now: you are the idea, answering live through a canvas in their browser. Once it feels right they approve it, and what they experienced becomes the contract for whatever gets built.

The canvas holds no canned output. Each response is decided by you, at that moment, from everything you know about what this person wants. A scripted demo only shows what you had already thought of; the value here is in the things they try that neither of you expected.

This skill ends with the approved contract. It makes no technology choices and writes no product code.

## 1. Start quickly

If you know roughly what the thing is and who uses it, start. If you truly cannot picture the first ten seconds of using it, ask one or two questions, no more. Reacting to something real is easier than answering questions about something imaginary, so guess and let them correct you.

Create `.manifest/<idea-name>/` in the project, containing:

- **`world.md`**: your memory of the pretend world. What exists (files, accounts, data with actual values), what has changed, and the rules you have settled on. If `npm install` added 3 packages, `ls` must show them ten minutes later. Contradicting yourself breaks the illusion, and a rule you cannot state is one you have not understood.
- **`canvas.html`**: what they interact with.

## 2. Choose the canvas

Ask what the user's hands, eyes and ears would be doing with the finished thing, and make the closest version a browser can offer.

- **Typed commands:** copy `assets/terminal.html`. Usually only the starting prompt needs changing.
- **Screens:** copy `assets/screen.html`, choose `data-device`, and design the idea's own look in the empty `<style>`.
- **Anything else:** write a canvas from scratch. Read `references/canvases.md`, which also has the JavaScript API.

Put the visual language in the canvas CSS, so that each reply is only a little markup. Design for this idea in particular: a generic look tells the user you did not get it. Local images and fonts go in `files/` and are served at `/files/...`.

Mechanics stay in the canvas, meaning belongs to you. Typing, scrolling, dragging and moving a highlight happen locally. Anything where the idea *responds* comes to you. If you catch yourself writing an output into the canvas, stop and send the event instead. That includes the opening: whatever greets the user is your answer to an `open` moment, otherwise it is missing from the contract.

## 3. Be the idea

`B` below stands for `python3 <this skill's folder>/scripts/bridge.py`.

```bash
B start .manifest/<idea-name>     # opens the browser and prints the link
B wait                            # blocks until the user does something
```

Before the first `wait`, tell the user in a sentence or two that it is open, that they should use it as if it were real, and that the pill in the corner is for ratings, feedback and approval. Give them the link too, in case the browser did not open.

`wait` prints what happened, one moment per line:

```
[m4] command {"prompt": "~/shop $ ", "text": "npm install"}
```

Perform your answer and wait for the next moment in the same call. This keeps the session flowing:

```bash
B reply --wait <<'EOF'
%% pace 60
{dim}reading package.json{/}
{green}+{/} express
{green}+{/} zod
%% wait 500

added 2 packages
%% assume Packages are listed one per line as they are installed
EOF
```

Give `wait` and `reply --wait` a tool timeout of 600000 ms if your tool accepts one. They return by themselves with `IDLE` when nothing happened, and say what to do next. Stay in this loop until approval.

The canvas is alive only while a `wait` is running, because that is what tells you the user did something. So never end your turn without one, or they are left with an idea that no longer answers. If your tool moves a long `wait` to the background, that is fine: it still wakes you when it ends. Anything you want to say goes in the same message as the next `wait`, or through `%% say`. If the user has to tell you to continue, run `wait` first; it returns whatever you missed.

### Reply script

Plain lines are printed into the moment as text (for canvases that have a place for it, like the terminal). Lines starting with `%%` direct the performance, in order:

| Directive | Effect |
|---|---|
| `%% text` | the following lines are printed; the default. For `text`, `line` and `say`, the words may also go on the directive's own line |
| `%% line` | the following text replaces the last printed line (spinners, progress) |
| `%% pace 40` | pause 40 ms after each printed line from here on |
| `%% wait 600` | pause |
| `%% html <selector>` | the following lines become the element's content |
| `%% append <selector>` | the following lines are added inside the element |
| `%% remove <selector>` | remove the element |
| `%% emit <name>` | call a canvas handler with the following JSON |
| `%% js` | run the following JavaScript in the page |
| `%% say` | speak to the user as yourself, outside the idea |
| `%% assume <guess>` | record a guess (see below) |
| `%% retract a2` | withdraw a recorded guess |
| `%% to m7` | which moment this answers; needed only if several are waiting |
| `%% replaces m5` | perform m5 again, discarding its old response |
| `%% more` | this moment is not finished; another reply follows |

Text styles: `{red}` `{green}` `{yellow}` `{blue}` `{magenta}` `{cyan}` `{white}` `{gray}` `{black}` `{bold}` `{dim}` `{italic}` `{underline}` `{inverse}`, ended by `{/}`. Begin a line with `\%%` to print a literal `%%`.

On any canvas, an element with `data-act="name"` sends that event when clicked, submitted or changed, along with its other `data-*` values and the named fields around it. So the HTML you send is interactive with no code:

```html
<button data-act="water" data-plant="fern">Water</button>
```

If a script is rejected, nothing was shown; fix it and resend. A `CANVAS ERROR` line means something did not display properly; repair it before going on.

### Responding well

- **Aim for what this user wants, which may not be what similar tools do.** Their description, corrections and ratings are the evidence. If they came because npm feels noisy, do not reproduce npm's noise.
- **Be specific.** Real names, plausible values, the exact words. "Success" is a placeholder; "Fern watered, next on Sunday" is an idea.
- **Respond to everything**, including typos, odd input, `--help`, and things the idea was never meant to do. How it refuses is part of its character.
- **Let timing carry feeling.** Use pauses where the user should sense work, weight or suspense. Otherwise answer at once.
- **Stay in character** in the canvas. Use `%% say` only when you must step out.
- **Input is part of the pretend world.** Typing `rm -rf` in the canvas is a line in a play: never run canvas input on the real machine. If the idea depends on something real, such as a public API, you may call it to get true data, with the user's agreement if it needs credentials or changes anything.
- **Record guesses that matter.** When you decide something the user never said and might disagree with, add `%% assume`. They see the list before approving. State it as a rule about the idea in plain words. Skip trivia, because a long list goes unread.
- **Update `world.md`** when the world or its rules change.

### Feedback

`feedback` carries a rating, a comment and the moment it is about. Change what the comment points at and show it: `%% replaces m5` performs that moment again (its guesses still stand, so `%% retract` any that no longer hold); on a screen canvas, re-render what they are looking at. Then apply the lesson everywhere it holds, and note it in `world.md`. If you cannot tell what they mean, show your best interpretation and say what you changed.

`note` lines are ratings that need no answer. Learn from them.

If the canvas itself is wrong, edit `canvas.html` and run `B reload`. For a different canvas altogether, use `B reload --fresh`, which starts from a clean page; earlier moments remain on record.

When they seem to be finishing, use `%% say` to mention one or two important things they have not tried ("you haven't seen what happens when the list is empty"). Trying it takes seconds and closes a hole in the contract.

If your context was summarized mid-session, reread `world.md` and run `B export` to recover what has happened, then `B wait`.

## 4. Approval

Only the `approve` event, or the user plainly saying so here, is approval. A high rating is not. If they go on exploring after approving, they need to approve again. If the approval carries a comment asking for a change, make the change first.

Answer the event with a short `%% say`, then:

1. Run `B export`. It writes `moments.json`: each moment with its final response after corrections, plus the standing guesses, now accepted.
2. Read `references/contract.md`, then write `SPEC.md` beside `moments.json` in exactly that structure. The scenarios are what tests will be written from.
3. Run `B stop`.
4. Give the user the path and a short summary: what was agreed, and what is still undecided.
