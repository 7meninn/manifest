# manifest

**Use your idea before it exists.**

You have something in your head. You explain it to a coding agent, and you are never quite sure it understood. `manifest` lets you find out before anything is built: the agent opens a live canvas in your browser, and you use your idea as if it were real.

Nothing on the canvas is scripted. Every command you type and every button you press goes to the agent, which decides on the spot how your idea should respond. If something feels wrong, say so, and that moment is performed again. When it feels right, press **This is it**.

![A lighthouse game being played before it exists](docs/lighthouse.png)

*"You are a lighthouse keeper and ships talk to you by radio at night. I can't explain it well, I want to play with it first." No game was built. The agent is every ship.*

## Install

```bash
npx skills add 7meninn/manifest
```

## Use

```
/manifest a CLI like npm that installs everything in package.json, but quiet and calm
```

Or just describe an idea and say you want to try it first. It can be a CLI, an app, a game, a bot, a device with no screen, anything. The agent picks a canvas that suits it.

- **Use it as if it were real.** What you type on the canvas is never run on your computer.
- **Give feedback** with the button in the corner: rate a moment, or say what should feel different.
- **Check the guesses.** Where you left something open, the agent guesses and shows you the list before you approve.

## What you get

A folder in your project, `.manifest/<idea>/`, with:

- `SPEC.md`: the rules of your idea, Given/When/Then scenarios ready to become automated tests, and what is still undecided
- `moments.json`: everything you approved, exactly as it happened
- `snapshots/`: how each screen looked

It contains no code and no technology choices. Whatever gets built from it should behave the way it did when you approved it.

## Needs

Python 3 and a browser. There is nothing else to install. The canvas is served only on your own computer. Your agent sees what you do on it, just as it sees your chat, so don't type real passwords or secrets.

Tested with Antigravity CLI (`agy`), and written to work with Claude Code and other agents that support skills. In `agy`, use a normal interactive session, because replies are slower in `--print` mode.

## License

MIT
