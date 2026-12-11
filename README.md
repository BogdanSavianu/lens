# Lens

Lens checks an iOS app's screens the way a careful reviewer would, on the simulator. It opens the app at each
screen, in light and dark, closed and sideways, takes a screenshot and reads the accessibility tree. Then it runs
rules over both:
- text that's hard to read against what's behind it (measured on the pixels, so it sees text over maps, photos and
  gradients);
- `nil`, `nan` or a lone dash where a value should be;
- text cut short, and text VoiceOver can't reach;
- controls too small to tap;
- things drawn on top of each other or off the edge.

Every finding comes with a box on the screenshot and the numbers behind it.

It works from **outside the app**: no test target, and no code added to the app beyond the launch arguments it
already has for opening screens. It's built for two kinds of user:
- people, with a Mac app that shows each problem on the screenshot;
- AI agents, with a CLI whose output is JSON, whose exit codes mean something, and which never stops to ask.

![The Issues view: findings grouped in plain words, each with a crop of the screenshot pointing at the spot](docs/images/issues.png)

## What it looks like

**Issues** groups the run's findings by problem, in plain words. The same text failing in light and dark is one
card. Each card shows:
- a crop of the screenshot zoomed on the spot, with the rest dimmed;
- for contrast, the colours Lens measured;
- which screens it appears on.

Above the cards, Lens says what changed since the last run: fixed, new, still there. Tick the issues you want fixed,
then **Copy fix list** hands them to an agent.

**One screen** shows the screenshot large, with the chosen finding spotlit, and every finding on that screen beside
it. Zoom the screenshot, step through the list with ↑ and ↓, and turn on the element frames.

![One screen: the chosen finding spotlit on the screenshot, the list beside it](docs/images/screen.png)

**Screens** shows every screenshot in the run, with numbered pins on its problems.

![Screens: every screenshot with numbered pins](docs/images/screens.png)

## Install

Install [uv](https://docs.astral.sh/uv/) and Xcode yourself; `lens setup` installs the rest.

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh                 # uv, if you don't have it
uv tool install git+https://github.com/BogdanSavianu/lens.git   # Lens, and the Python it needs (see below)
lens doctor                    # checks everything below; at a terminal, offers to install what's missing
lens setup --yes               # or installs it all without asking (for agents and scripts)
```

Or, to work on Lens itself: `git clone`, `uv sync`, then `uv tool install --editable .`.

Everything Lens needs:

| What | Why | Who installs it |
|---|---|---|
| A Mac (tested on macOS 27, Apple silicon; the Mac app needs macOS 15 or later) | the simulator, Vision and the Mac app are macOS only | — |
| Xcode (tested with 27.2; the Mac app needs Swift 6.2, so Xcode 26 at least) | the simulator, `simctl`, `xcodebuild`, the Swift compiler (Lens compiles two small helpers and the Mac app on your Mac) and `git` | you, from the App Store; `lens doctor` opens its page |
| Xcode's first launch | `simctl` and `xcodebuild` refuse to run until Xcode's licence and components are set up | `lens setup` (`sudo xcodebuild -runFirstLaunch`, asks for your password) |
| The simulator `lens.yml` names, and its iOS runtime | Lens runs your app on it | `lens setup`. A missing runtime is a download of about 8 GB, and the version matters (an app may need an older iOS, a device may need its own build), so at a terminal it asks which: the iOS this Xcode builds for, or a version or build you type. `device.runtime` in `lens.yml` answers for agents and scripts. A missing simulator named after a device model ("iPhone 17 Pro") is created |
| uv | installs Lens and runs it | you (the line above) |
| Python 3.12 or later, numpy, scipy, Pillow, PyYAML | Lens itself is Python | uv: it downloads its own Python when the Mac has no suitable one (macOS's `python3` is 3.9), about 200 MB with the packages |
| Homebrew | installs AXe | `lens setup` (Homebrew's own installer, asks for your password) |
| [AXe](https://github.com/cameroncooke/AXe) | reads the simulator's accessibility tree, and taps and types for scenes that need steps | `lens setup` (`brew install cameroncooke/axe/axe`) |
| Device Hub running *(folding or rotating screens only)* | Lens folds and rotates the simulator with its buttons | comes with Xcode 27; `lens setup` opens it |
| Accessibility permission *(folding or rotating screens only)* | macOS lets an app press another app's buttons only once you allow it | you: `lens device grant` says which app to switch on and opens the setting |

`lens doctor` checks each of these, says why Lens needs it, and gives the command that installs it. Xcode and the
Accessibility permission are the two only you can do; for those, Lens opens the right place and says what to do.

## Use it on your app

```sh
cd my-app
lens init                                       # writes a starter lens.yml
lens discover ios --probe -o lens.draft.yml     # finds the app's launch arguments and drafts scenes from them
lens doctor                                     # checks lens.yml, the simulator and the build
lens run --build                                # builds, installs, captures every scene, judges them
lens app                                        # opens the results in the Lens Mac app
```

Three words the rest of this README uses:
- A **scene** is one screen in one state. Lens opens it by launch arguments (`-openDetail workout`), a deep link,
  or a few taps, and waits for an identifier that shows it's up.
- A **look** is how the device is set: light, dark, Increase Contrast, larger text.
- A **screen** is a display or an orientation, such as a foldable's closed screen turned sideways.

A run captures every scene in every look on every screen. A small `lens.yml`:

```yaml
name: my-app
app:
  bundle: com.example.myapp
  build: xcodebuild -scheme MyApp -destination 'platform=iOS Simulator,name=iPhone 17' -derivedDataPath build build
looks:
  light: {appearance: light}
  dark: {appearance: dark}
scenes:
  today:   {args: [-openTab, today], ready: today.screen}
  workout: {args: [-openDetail, workout], ready: workout.screen, files: [Sources/Workout/]}
```

[docs/config.md](docs/config.md) explains every key.

`lens app` builds the Mac app the first time, which takes about a minute (it needs Xcode's Swift, nothing else),
then opens it on the project. Its buttons call the same CLI: **Run** captures everything again, and **Re-judge**
runs the rules again on the saved screenshots, without the simulator. `lens ui` shows the same results in a
browser.

## Fix with an agent

Tick issues in the app, or pick them on the command line, and Lens writes a fix list an agent can work from:

```sh
lens tasks --selected          # what you ticked in the app
lens tasks --severity error    # or everything that must be fixed
lens compare                   # after the fixes: which are fixed, which are still there, what's new
```

Each task gives:
- the screen, look and window size it fails on;
- where on the screen: the area, the box in points, the element and its containers, the nearest text;
- what Lens measured, and what counts as fixed;
- where it probably lives in the code: search hits for its identifier and text, with tests and comments left out;
- the launch arguments that open the screen, and the `lens run` that checks it again;
- a picture of the spot, boxed.

For example:

```markdown
## 2. Too small to tap: today.connect  (should check, `touch.target`, id Ta846e4)

- [ ] **What's wrong:** today.connect is 145 × 33 pt (needs 44 × 44)
- **Fixed when:** the control's hit area is at least 44 × 44 pt (padding and contentShape count; the drawing can stay small)
- **Where it appears:**
  - **today-no-access**, light mode, closed screen (display 1, 466 × 678 pt): bottom left of the screen,
    x 8%–39%, y 66%–71%, box [37.3, 450.0, 145.0, 32.7] pt, element `today.connect`, near “Connect Health”.
    Picture: `.lens/runs/20261211-000810/tasks/Ta846e4-1.png`
    Open it: launch arguments `-resetCache YES -fakeHealth needsAccess -openTab today`;
    check: `lens run --scene today-no-access --look light --screen closed`
- **In the code** (search hits for its identifier and text):
  - `ios/FitnessApp/Features/Today/Views/TodayView.swift:408` — `Button("Connect Health") { … }.accessibilityIdentifier("today.connect")`
```

`lens compare` matches each issue across runs by its screen and what it's about. A date that changed after
midnight is still the same issue at the same spot, and a screen the new run didn't capture is "not checked again",
never "fixed".

[AGENTS.md](AGENTS.md) is the contract for agents: the loop, the JSON fields, and what not to do (never silence a
finding to pass).

## Commands

| Command | What it does |
|---|---|
| `lens run` | Captures and judges. `--scene`, `--look`, `--screen` and `--rule` narrow it; `--changed [REF]` runs only the scenes whose `files:` changed; `--build`, `--install` |
| `lens app` | Opens the Mac app on this project |
| `lens tasks [run]` | The fix list. `--selected`, `--pick <id>`, `--severity`, `--rule`, `-o file.md` |
| `lens compare [run]` | What changed since the last run of the same screens. `--since <run>` to choose |
| `lens judge [run]` | Runs the rules again on a run's screenshots, without the simulator (after changing a rule or an ignore) |
| `lens report [run]`, `lens runs` | Prints a run's report; lists the runs |
| `lens ui` | The results in a browser |
| `lens discover [src]` | Finds launch arguments, identifiers and URL schemes, and drafts scenes. `--probe` picks each scene's `ready` on the simulator; `--trace` logs every settings key the app reads |
| `lens run --motion <name>` | Records a motion from `lens.yml` (a scripted lean, a loop) and judges it: edges that jitter, motion that doesn't settle; refuses a run drawn too slowly to judge ([docs/motion.md](docs/motion.md)) |
| `lens judge-video <file> -m <motion>`, `lens clip` | Judges a recording that's already made; cuts part of one into a motion fixture |
| `lens prove` | Runs every rule against its fixtures: bad screens it must flag, good ones it must pass, and who called each flaw |
| `lens score <run> --labels <file>` | How each rule does against a person's labels of a run's findings ([docs/verifying.md](docs/verifying.md)) |
| `lens fixture <capture> <name>` | Turns a capture into a fixture |
| `lens rules [id]` | Lists the rules, or explains one |
| `lens device status`, `lens device grant` | Device Hub (folding and rotating screens) and the Accessibility permission it needs |
| `lens doctor`, `lens setup`, `lens init`, `lens scenes`, `lens schema report\|config\|finding` | |

Output is text in a terminal and JSON when piped (`--json` or `--text` to choose). Exit codes:

| Code | Meaning |
|---|---|
| 0 | passed |
| 1 | findings at or above `fail_on` |
| 2 | couldn't judge: a scene didn't open, or a rule crashed |
| 3 | config error |
| 4 | environment error |

## How it decides

- **Contrast** is measured on the screenshot's pixels: the drawn glyphs' core colour against the ring of pixels
  around them. That catches text over maps and photos that the accessibility tree can't describe. Any halo, shadow
  or backing drawn behind the text counts. The thresholds are WCAG 2's (4.5:1, and 3:1 for large text).
- **Text** comes from both the accessibility tree and on-device OCR (Apple's Vision). Text that's drawn but missing
  from the tree is how Lens finds labels VoiceOver can't reach.
- **Every rule is proven.** Each one has a real screen it must flag and one it must pass (`fixtures/`), and
  `lens prove` runs them all. [docs/rules.md](docs/rules.md) describes each rule and how to write your own.

## Docs

- [docs/config.md](docs/config.md): every key in `lens.yml`
- [docs/rules.md](docs/rules.md): the rules, how they measure, how to write your own
- [docs/discover.md](docs/discover.md): how `lens discover` finds launch arguments, and where it can't
- [AGENTS.md](AGENTS.md): for AI agents: the contract, the loop, what not to do
- [docs/research.md](docs/research.md): the survey behind Lens (what others use, what's possible)
- [docs/design.md](docs/design.md): the design and the build order. Motion, physics and AI review come next.

The screenshots show Lens checking the fitness app it was built alongside.
