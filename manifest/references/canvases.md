# Canvases beyond the templates

## Finding the form

Think of the moment of use, then find the nearest thing a browser can do. Starting points, not limits:

| Idea | Canvas |
|---|---|
| Voice assistant | One button to talk (`SpeechRecognition` where available, always with a text box as well); you emit a line and the canvas speaks it with `speechSynthesis` |
| Hardware, wearable, smart home | A drawing of the object with working buttons, lights and dials, in a hint of the room it lives in |
| API or library | A request pane or small editor on the left; your response on the right |
| Game | Movement, physics and drawing run locally; you decide what the world does: dialogue, encounters, levels, outcomes |
| Chat or messaging bot | The real surroundings: other people, channels, timestamps |
| Automation, background agent | The places its effects appear (inbox, calendar, folder), plus a control to move time forward |
| Editor, spreadsheet, browser add-on | The host program sketched around it, with the new part fully alive |
| Service or physical experience | The scenes a person passes through, with choices at each step |

Full-screen terminal programs need a canvas of their own: draw the panes, move the cursor locally, and send an event when something is chosen.

If an idea involves several people or devices, show them side by side on one canvas.

## API

`manifest` is available to every script in the canvas.

| | |
|---|---|
| `manifest.send(type, data)` | Send a moment. Resolves once your reply has been performed |
| `manifest.on(name, fn)` | Handle `%% emit name`; receives `(data, {live, moment})` |
| `manifest.onEvent(fn)` | Runs for every moment, live or replayed: `({id, type, data}, {live})`. Draw the user's side here (echo, chat bubble) |
| `manifest.ready(fn)` | Runs when history has been restored: `({replayed})` |
| `manifest.interrupt()` | Cut short the reply being performed. Follow it with `send('interrupt', {during, visible})`, giving the moment id and what was on show, so the record holds only what was seen |
| `manifest.busy`, `manifest.playing` | Waiting or performing; performing |
| `manifest.styled(text)` | Text with `{green}` markup, as a DOM fragment |

- Begin with a moment, so that the first thing they meet comes from you and is on record:
  `manifest.ready(({ replayed }) => { if (!replayed) manifest.send('open'); });`
- A page reload replays the whole session without pauses. State built through `onEvent`, `on` handlers and replies therefore restores itself. Handlers that make sound or animate should check `live`.
- To let plain reply text print into a moment, create an element with `data-moment="<id>"` in `onEvent`; a child with `data-out` receives the text. Style the classes `mf-line`, `mf-green`, `mf-bold` and so on.
- `html[data-manifest-busy]` is set while waiting. Use it for a quiet hint only: the corner pill already says the agent is thinking, and the product should not look slow.
- `data-act` clicks are ignored while a moment is in progress. Use `manifest.send` directly for actions that may overlap.
- Put `data-scope` on a container to limit which fields are sent with a `data-act` inside it.
- Password fields are sent as their length only.
