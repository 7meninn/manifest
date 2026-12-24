# Writing SPEC.md

The reader is an agent or a person who was not there. From this folder alone they must be able to make the thing, in any technology, and to write automated tests proving that it behaves as it did in the approved session.

Sources: `moments.json` (what happened), `world.md` (the rules), `snapshots/<moment>.html` (how each screen looked, viewable in a browser). Write only what these support. The user approved an experience; anything you add now is something they never saw.

## Structure

```markdown
# <Idea>

<Two or three sentences: what it is, who it is for, how it should feel.>

## Character
<What makes it feel like itself: tone, density, rhythm, look. Quote the user's own
feedback where it shaped this. Concrete enough to settle a choice nobody discussed.>

## Rules
R1. <General behaviour, stated so that it covers more than the example.> (m3, m7)
R2. ...

## Scenarios
### S1. <name> (m3)
Given <the exact state, with values>
When <the exact input>
Then <the exact response, verbatim, in order>
And <what is different afterwards>
Fixed: <what must match exactly>
Varies: <what may differ, and the pattern it follows>
Shows: R1

## Accepted guesses
<Those the user approved in the list.>

## Undecided
<What the user would see or do that the session raised but never settled. Ask them; do not invent.>
```

## What makes it testable

- **Rule and example together.** One example can be satisfied by hardcoding it. "Installs 3 packages" is a scenario; "installs every package listed in package.json" is the rule. Tests use both: replay the scenario, then try the rule with other values.
- **Given must be complete.** A test starts from nothing, so include every file, record or earlier step the response depends on. For a chain of moments, write one scenario with several When/Then steps.
- **Separate fixed from varying.** Wording, order, layout and flow are fixed unless the user said otherwise. Times, dates, generated ids and the like vary; give their format. Unmarked variation makes tests fail for no reason, and marking too much as varying gives the feel away.
- **Verbatim responses.** Copy text exactly, including blank lines, and mention colour or emphasis where it carries meaning. For screens, describe what is present and what each control does, and link the snapshot as the visual reference.
- **Only what was seen counts.** A moment with a `seen` field was interrupted by the user: its response is the `seen` text, and the rest of the script never reached them.
- **Keep only the final version.** `moments.json` already leaves out responses that were replaced. If later feedback changed a rule, older moments that break it are outdated: write the scenario as the rule now has it and say so. Leave out moments from an abandoned canvas, unless the behaviour carried over.

Before finishing, check that every remaining moment appears in a scenario, every rule has at least one scenario, and every scenario could be run by someone who has only this folder.
