# Lens for AI agents

Lens judges an iOS app's screens on the simulator. Use it to check UI work before saying it's done, and to find
problems a person would see: unreadable text, overlaps, clipping, `nil` on screen, text VoiceOver can't reach.

## The contract

- **stdout is data, stderr is progress.** When stdout is piped, output is JSON; `--json` forces it. Parse stdout only.
- **Exit codes:** `0` pass · `1` findings at or above `fail_on` · `2` couldn't judge (a scene never appeared, a rule
  crashed: a failed check, never a pass) · `3` lens.yml is wrong · `4` a tool, simulator or build is missing ·
  `64` bad command line. Errors print `{"error": {"type", "code", "message", "hint"}}` on stdout when JSON.
- **Never interactive.** No prompts, ever. Long steps (`--build`, a full run) take minutes; say so before starting.
- **Schemas:** `lens schema report`, `lens schema finding`, `lens schema config`.
- **Small output:** `--summary` (verdict, counts, path), `--fields verdict,counts`, `--limit N`, `--severity error`.

## The loop

```sh
lens doctor --json                              # once: tools, simulator, lens.yml, build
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
