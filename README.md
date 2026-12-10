# Lens

Lens looks at an iOS app the way a careful reviewer would, on the simulator. It opens the app at each screen,
takes a screenshot and reads the element tree. Then it runs rules over both: text that doesn't stand out from
what's behind it, things on top of each other, text cut short, `nil` on screen, text VoiceOver can't reach, and
controls too small to touch. Each finding comes with a box on the screenshot and the numbers behind it.

It works from **outside the app**: no test target, and no code in the app beyond the launch arguments it already
has for opening screens. It's built for two kinds of user: people, with a local web UI, and AI agents, with a CLI
whose output is JSON, whose exit codes mean something, and which never asks a question.

```
$ lens run --scene workout-map
run 20261211-000531: 1 capture(s)
[1/1] workout-map--light--closed
FAIL  1 scene(s), 5 error(s), 14 warning(s), 4 ignored
  E workout-map--light--closed  text.contrast  "Heart" is 1.83:1 against what's behind it (needs 4.5:1)
  E workout-map--light--closed  text.contrast  "Route" is 1.87:1 against what's behind it (needs 4.5:1)
  E workout-map--light--closed  text.null      workout.scrub.chart reads "Pace along the run nan" (nan)
```

## Install

Needs macOS and [uv](https://docs.astral.sh/uv/). Lens checks for everything else and offers to install it.

```sh
git clone <this repo> lens && cd lens && uv sync
uv tool install --editable .     # puts `lens` on your PATH
lens doctor                      # checks what Lens needs; at a terminal, offers to install what's missing
lens setup --yes                 # or install it all without asking (an agent's or a script's way)
```

What it checks: Xcode (installed and selected, first launch done), an iOS simulator runtime, the Swift compiler,
Homebrew and [AXe](https://github.com/cameroncooke/AXe); and, for projects with folding or rotating screens, Device
Hub running and Accessibility allowed. Each comes with why Lens needs it and the command that installs it. Xcode
itself comes from the App Store and Accessibility is a switch only you can turn on, so for those Lens opens the right
place and says what to do.

## Start on an app

```sh
cd my-app
lens init                                       # writes a starter lens.yml
lens discover ios --probe -o lens.draft.yml     # finds the app's launch arguments and drafts scenes
lens doctor                                     # checks lens.yml, the simulator and the build
lens run --build                                # builds, installs, captures every scene, judges them
lens app                                        # opens the results in the Lens Mac app (`lens ui`: in a browser)
```

A **scene** is one screen in one state, opened by launch arguments (`-openDetail workout`), a deep link, or a few
taps. A **look** is how the device is set (light, dark, Increase Contrast, larger text). A **screen** is a display
or orientation (the iPhone Duo's closed screen, turned sideways). A run captures scenes × looks × screens.

## Commands

| Command | What it does |
|---|---|
| `lens run` | Captures and judges. `--scene`, `--look`, `--screen`, `--rule` narrow it; `--changed [REF]` runs only the scenes whose `files:` changed; `--build`/`--install` |
| `lens judge [run]` | Re-runs the rules on a run's captures without the simulator (after changing a rule or an ignore) |
| `lens report [run]` / `lens runs` | Prints a run's report, lists runs |
| `lens app` | The Mac app (SwiftUI, built on your Mac the first time, about a minute): runs in a sidebar; issues grouped in plain words, each with a crop of the screenshot zoomed on the spot; every screen with numbered pins; one screen with the chosen finding spotlit (zoomable, ↑↓ to step), Copy for agent, and Run / Re-judge buttons that call this CLI |
| `lens ui` | The same results as a web page in a browser |
| `lens discover [src]` | Finds launch arguments, identifiers and URL schemes; drafts scenes. `--probe` picks each scene's `ready` on the simulator; `--trace` runs the app with a tracer that logs every settings key it reads |
| `lens prove` | Runs every rule against its fixtures: bad screens it must flag, good ones it must pass |
| `lens fixture <capture> <name>` | Turns a capture into a fixture |
| `lens rules [id]` | Lists the rules, or explains one |
| `lens doctor`, `lens setup`, `lens scenes`, `lens schema report\|config\|finding`, `lens init` | |

Output is text in a terminal and JSON when piped (`--json`/`--text` to choose). Exit codes: **0** pass, **1**
findings at or above `fail_on`, **2** couldn't judge (a scene didn't open, a rule crashed), **3** config,
**4** environment.

## Docs

- [docs/config.md](docs/config.md): every key in `lens.yml`
- [docs/rules.md](docs/rules.md): the rules, how they measure, how to write your own
- [docs/discover.md](docs/discover.md): how `lens discover` finds launch arguments, and where it can't
- [AGENTS.md](AGENTS.md): for AI agents: the contract, the loop, what not to do
- [docs/research.md](docs/research.md): the survey behind Lens (what others use, what's possible)
- [docs/design.md](docs/design.md): the design and the build order (motion, physics and AI review come next)
