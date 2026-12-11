# Lens for AI agents

Lens judges an iOS app's screens on the simulator. Use it to check UI work before saying it's done, and to find
problems a person would see: unreadable text, overlaps, clipping, `nil` on screen, text VoiceOver can't reach.

## The contract

- **stdout is data, stderr is progress.** When stdout is piped, output is JSON; `--json` forces it. Parse stdout only.
- **Exit codes:** `0` pass · `1` findings at or above `fail_on` · `2` couldn't judge (a scene never appeared, a rule
  crashed: a failed check, never a pass) · `3` lens.yml is wrong · `4` a tool, simulator or build is missing ·
  `64` bad command line. Errors print `{"error": {"type", "code", "message", "hint"}}` on stdout when JSON.
- **Asks only at a terminal.** `lens doctor` and `lens setup` offer to install what's missing when stdin and stderr
  are a terminal; piped or with `--no-input`, nothing asks. An agent runs `lens doctor --json`, and with the person's
  OK, `lens setup --yes` (some installs download gigabytes or ask for a password: say which first). Long steps
  (`--build`, a full run) take minutes; say so before starting.
- **Schemas:** `lens schema report`, `lens schema finding`, `lens schema config`.
- **Small output:** `--summary` (verdict, counts, path), `--fields verdict,counts`, `--limit N`, `--severity error`.

## The loop

```sh
lens doctor --json                              # once: what's installed, simulator, lens.yml, build
lens setup --yes                                # only if doctor reports something missing, and the person agrees
lens run --changed --json --summary             # the scenes your edit touched (git diff against HEAD)
lens report --json --severity error --limit 20  # what failed
# fix, then:
lens run --scene <name> --json --summary
```

Each finding has `rule`, `severity`, `message`, `box` ([x, y, w, h] in points on the screen), `elements`
(identifiers or labels), `measured` (the numbers behind it: a contrast ratio, the text and background colours, the
pixels past the edge) and `hint`. The capture folder (`path` in the report, then `<scene id>/`) holds `shot.png`,
`annotated.png` (findings boxed and numbered), `tree.json` and `findings.json`. Look at `annotated.png` before
changing code for a finding.

## Fixing what the person picked

The person picks issues in the Lens app (`lens app`, a checkbox per issue); the choice is saved in the run.

```sh
lens tasks --selected                 # the picked issues as a fix list (markdown; --json for fields)
lens tasks --pick T1a2b3c,Tbc29cb     # or by task id / capture#n, without the app
lens tasks --severity error           # or everything that must be fixed
```

Each task gives the page, look (light/dark, contrast, text size) and screen (closed, sideways, open) it appears on,
where on the screen (area, box in points, the element and its containers, the nearest text), the measurements, what
counts as fixed, search hits for its identifier and text in the source (tests and comments left out), the launch
arguments that open the screen, the `lens run` that checks it, and a picture of the spot boxed (`tasks/<id>-n.png`
in the run). Fix one task at a time, run the check, then:

```sh
lens compare --json                   # against the last run of the same screens: fixed, new_issues, still,
                                      # not_checked_again, and how many of the picked tasks are fixed
```

A task is done when `compare` lists it as fixed. Anything in `new_issues` is something the fix broke. A screen the
new run didn't capture is `not_checked_again`, never fixed: re-run its scene. Compare runs judged by the same rules
(`lens judge <old run>` first if a rule changed since). The code hits are a search, not
a certainty: a shared view (a headline) may need its colour changed where the screen passes it in.

## Motion

For something that moves (a drink, a loop), `lens.yml` lists it under `motions:` ([docs/motion.md](docs/motion.md)).

```sh
lens run --motion cup-lean --json     # warm up, record, judge: verdict pass | fail | cannot-judge
lens judge-video <video> -m cup-lean --marks marks.json   # a recording already made, with its own phase times
```

Each finding has `span` (seconds into the recording) besides `box`; `measured` in the result lists every check's
numbers, passed or not. `cannot-judge` (exit 2) is never a pass: read `reason`. A loaded Mac or a Debug build draws
too few frames, a motion that didn't play moves nothing, and an app that never logged its phases leaves nothing to
judge. Record a Release build on an idle Mac, and say a motion works only after a run that judged it.

Checks of what was drawn where (`needs: truth` in `lens rules`) run on the
app's **truth copy**: a launch argument that draws, beside the moving thing and in the same frame, a copy of it in flat
colours from the same state and values. Never a second launch: a chaotic motion differs between launches. If a motion
has none, the check refuses and says what the app must add. Add it to the app, never a guess from the art's pixels
([docs/motion.md](docs/motion.md), "Truth renders").
The copy is flat: before trusting a check on it, ask whether the flagged shape could be the view through a 3D object
(near wall in front of the far side). A frame that matches the rule's own definition is not proof of a flaw.

## Verifying a rule

Before calling a rule done, read [docs/verifying.md](docs/verifying.md): a person's labels (`lens score <run> --labels
…`), `called_by` in every fixture, and red-green against the old rule. A rule proven only on its own definition isn't
proven.

## Rules of thumb

- **A finding is evidence, not a verdict.** Read `measured` and look at the box. A contrast finding on a brand
  colour may be a design decision; ask the person instead of changing their palette.
- **Never silence a finding to pass.** To ignore one, add an entry to lens.yml's `ignore:` with a `why`, and tell the
  person. Never edit fixtures' `expect.json` to make `lens prove` pass.
- **`cannot-judge` is a failure.** A scene that never showed its `ready` identifier means the launch arguments or the
  identifier are wrong, or the app crashed. Read `scenes[].error.message`.
- **Changing a rule?** Run `lens prove` before and after. Every rule has a fixture it must flag and one it must pass.
- **Re-judging is free:** `lens judge` re-runs rules on the last captures without the simulator.
- **Adding a scene:** `lens discover <src> --json` lists the app's launch keys with their values, and the UI tests'
  working combinations. Prefer launch arguments over `steps:` taps (faster, steadier).

## Where things are

`src/lens/cli.py` (commands) · `capture.py` (simulator → capture folders) · `judge.py` · `rules/` (built-in rules;
a project adds its own under `rule_paths`) · `model/` (the scene model: elements, OCR, colour) · `discover.py` ·
`device/` (simctl, AXe, the trace dylib) · `ui/` (the web UI) · `fixtures/` (proofs) · `tests/` (pytest).

## Working on Lens itself

- **A new program means a new requirement.** Whenever Lens starts running a program it didn't before (a CLI, a
  Homebrew tool, an Xcode tool, a model's CLI for the AI review), add it to `PROGRAMS` in `src/lens/setup.py`, and,
  unless macOS ships it, a `Requirement` there: why Lens needs it, how to check it, and the command that installs it.
  `tests/test_setup.py` fails on a call to a program missing from `PROGRAMS`; it can't see a program run through a
  variable, so check by hand when adding one that way. A permission or a running app Lens depends on (Accessibility,
  Device Hub) is a requirement too.
- **Prove a rule change** with `lens prove` before and after, and give every new rule a fixture it must flag and one
  it must pass.
