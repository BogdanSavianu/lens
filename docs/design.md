# Lens: design (2026-12-10, revised after `research.md`)

Lens judges a native app's **design**, **motion** and **simulated physics** on a simulator, from outside the app, and
reports to humans (a local web UI) and to agents (JSON, exit codes, MCP). One engine; each project adds a `lens.yml`
and a few launch arguments. First project: fitness-app. Second: cassette-player, to prove that adding a project needs
no engine change.

## What changed after the research

| Was (first proposal) | Now | Why |
|---|---|---|
| A Swift `LensKit` inside each app's UI tests captures every scene | **AXe + simctl capture from outside**; XCUITest only for Apple's audit and the phone's hitch metric | AXe reads the full tree and drives the app with no code in the app; it's faster and portable |
| Probes as separate scripts | **A scene model + rules** over it: tree, OCR text as rendered, colour, edges, app state | UIS-Hunter's guidelines are logic over five kinds of "atomic UI information"; Galen's relative layout specs |
| Motion probes on pixels only | **Two traces**: the app's own state per frame (JSONL) and pixel metrics per region; FlickerLib-style assertions scoped in time | Android's FlickerLib and motion library test motion on state traces with goldens and filmstrips; pixels alone can't tell a cube's depth |
| "Flicker" as change per frame | **Flow-compensated flicker** (change left after optical-flow alignment) | Separates slosh (motion) from flicker, as the video temporal-consistency research does |
| Physics judged by eye and stills | **Physics relations**: conservation, mirror symmetry, a per-step determinism hash, settling, buoyancy depth, no teleports, foam only drains | Metamorphic testing of simulations; Box2D's and Avian's determinism tests |
| AI critique with the shot and CLAUDE.md | **Advisory AI review with a reference, numbered boxes, the defect list, past corrections as examples, two runs** | VLMs improve sharply with a reference and bug types; Set-of-Mark; UICrit; judge-bias studies |
| — | **Reference videos of the real drink** beside the app's motion, for humans and the AI | Um et al.: without a real reference, judgments of liquid realism don't agree (r = −0.013 vs 0.97) |
| One diff threshold | **Baselines with accept/deny and match levels per region** (strict / layout / ignore) | Chromatic's review semantics; Applitools' match levels for living content |
| A report page | **`lens ui`**: runs, scene grid, baseline review, a motion timeline (filmstrip, scrubber, charts), the reference beside it | Playwright's trace viewer, Chromatic, Unity's results window |

## Shape

```
lens/                                  (this repo; Python 3.14, uv)
├── src/lens/
│   ├── cli.py              lens init | doctor | scenes | run | prove | review | report | ui | mcp | schema
│   ├── config.py           lens.yml: load, validate, explain errors
│   ├── device/             simulator.py (simctl: boot, install, launch, ui looks, recordVideo, screenshot),
│   │                       axe.py (describe-ui, taps), fold.py (Device Hub, Duo screens)
│   ├── capture.py          scene × look × screen → captures/<id>/{shot.png, tree.json, meta.json, log.txt}
│   ├── model/              scene.py (the scene model: elements, text boxes, colours, edges, state),
│   │                       ocr.swift (Vision on macOS, self-tested), colour.py (ΔE2000, WCAG, APCA)
│   ├── rules/              built-in rules (each: id, severity, cost tier, a predicate, proof fixtures)
│   │   ├── layout.py       overlap, occlusion, alignment near-misses, margins, safe edges, relative specs
│   │   ├── text.py         contrast on pixels, truncation, unexposed text, "null" shown, repeated numbers
│   │   ├── touch.py        targets under 44 pt, controls only a gesture reaches
│   │   └── apple_audit.py  performAccessibilityAudit through a tiny XCUITest runner (advisory)
│   ├── visual/             baselines (accept/deny), diff (ΔE + anti-alias aware; FLIP optional), regions
│   ├── motion/             record.py, pixel metrics (pacing, stillness, flow flicker, snaps, fades, settle,
│   │                       loops, flash), trace.py (state traces, TimeSeries goldens, filmstrips),
│   │                       assert.py (forAll / range / beginning / end / then)
│   ├── physics/            relations over state traces: volume, mirror, determinism hash, settle, buoyancy,
│   │                       teleport, walls, foam, layers, visible contact gaps
│   ├── review/             the AI review: prompt pack, Set-of-Mark rendering, claude-cli and API backends
│   ├── report/             JSON envelope, HTML, Perfetto export
│   └── ui/                 the local web app (server + static files)
├── fixtures/               known-bad and known-good inputs for every rule and probe (lens prove)
├── docs/                   for humans: quickstart, concepts, config, rules, motion, physics, AI review, UI, CLI
├── AGENTS.md               for agents: commands, JSON contracts, exit codes, how to read a report
├── skills/lens/SKILL.md    a Claude Code skill that projects install
└── tests/                  pytest: rules on fixtures, config, CLI contracts
```

A project:

```
fitness-app/
├── lens.yml                app, devices, looks, scenes, regions, motions, references, rules, ignores
├── lens/rules/*.py         the project's own rules (CLAUDE.md lessons as predicates)
├── lens/references/        real-drink videos, mockups
└── lens/baselines/         accepted shots, traces and filmstrips (git)
```

The app adds only launch arguments: scenes it can open into (it already has most), `-lensTrace <area>` to write a
state trace (one JSON line per frame), and object harness scenes (`-lensObject cup …`: the cup alone at fixed sizes).

## The run

1. **Doctor**: Xcode, simulator, AXe, disk (refuses under the disk guard's limit), load (refuses on a loaded Mac).
2. **Build once, install, settle** the simulator: status bar override (or mask), the look's settings.
3. **For each scene × look × screen**: launch with its arguments, wait for its `ready` identifier, capture the
   screenshot, tree and log, and build the scene model.
4. **Rules** run on each scene model; visual diffs against baselines.
5. **Motions**: run the script, record at display rate, write the state trace, compute pixel metrics, run trace
   assertions and physics relations, and render a filmstrip.
6. **AI review** (only with `--review`): advisory notes per scene and motion.
7. **Report**: `lens-report.json` (one envelope), the HTML report, and the exit code. Big files are deleted unless
   `--keep`.

## Modes

| Mode | Runs | About |
|---|---|---|
| fast | scenes touched by the diff (`files:`), light look, outer screen; rules; visual diffs | 1–3 min |
| medium | every scene in light and dark on both screens; motions touched by the diff | 10–15 min |
| full | every look (dark, contrast, big type, Reduce Motion), fold and unfold, every motion and physics relation, `lens prove`, the phone's hitch run, the AI review if on | 40–60 min |

## CLI contract

- stdout: data only (JSON when piped or `--json`); stderr: progress for people.
- Exit codes: 0 pass, 1 findings at or above the fail level, 2 the run couldn't judge (loaded Mac, blank reference,
  app didn't reach the scene), 3 config error, 4 environment missing.
- `lens schema` prints the JSON Schemas; `--summary`, `--fields`, `--limit` keep output small; never interactive.
- `lens mcp` serves the same commands as MCP tools.

## Build order

Each slice is shown to Bogdan before the next.

1. **Core and static rules**:
   - the repo, the CLI, `lens.yml`, AXe/simctl capture and the scene model
   - layout, text (contrast on pixels, OCR) and touch rules, each with proofs
   - the JSON report and a first `lens ui` (runs, scene grid, findings boxed)
   - docs and AGENTS.md
   - fitness-app's adapter with about 12 scenes

   Acceptance: revert the route switch's contrast fix and the day map flags "Heart" and "Route"; put it back and it
   passes.
2. **Motion**: recording, pixel metrics (flow flicker included), state traces from the cup (`-lensTrace cup`), time
   assertions, goldens and filmstrips, and the motion view in the UI. The cup's old checks move in.

   Acceptance: flags the column-built cup (`b52b`) and passes the plane.
3. **Physics**: the relations, the determinism hash, reference videos in the UI. This is the base the new cup physics
   is built against.
4. **Baselines and review**: accept/deny, match levels, the AI review with both backends, Perfetto export.
5. **Duo and accessibility**: both screens, fold/unfold, big type, contrast, Reduce Motion, flash safety, Apple's
   audit, the phone's hitch run.
6. **Second project**: cassette-player adopts it with no engine change; `lens mcp` and the skill.

## Open decisions for Bogdan

1. **Reference videos**: can you film the real thing? An iced matcha with a strawberry layer and ice, phone on a
   stand, shaken gently, shaken violently, set down to settle. 4–6 short clips.
2. **AI review backend**: the `claude` CLI on your subscription (no key), or an Anthropic API key.
3. **Which rules from fitness-app's CLAUDE.md lessons** should fail a run and which only warn (I'll propose a list in
   slice 1).

## Status (2026-12-11)

**Slice 1 is built**: the CLI (`run`, `judge`, `report`, `runs`, `ui`, `discover`, `prove`, `fixture`, `rules`,
`doctor`, `scenes`, `schema`, `init`), capture through simctl and AXe with a wait for stillness, the scene model
(tree, Vision OCR, pixels), nine rules, the web UI, the docs, and fitness-app's adapter (13 scenes, light and dark).

Acceptance met: with the route switch's white labels put back, `text.contrast` flags "Heart" (1.83:1) and "Route"
(1.87:1) over the day map; with the fix, neither, in light or dark (fixtures `switch-white-labels-on-day-map`,
`switch-ink-labels-on-day-map`, `switch-white-labels-on-night-map`). The first runs also found a real bug nobody had
seen: the full map's pace chart reads "Pace along the run nan" to VoiceOver.

Added beyond the plan, from Bogdan's questions: `lens discover` (launch keys from source, values from enums, helpers,
constants, wrappers, tests and docs; `--probe`; `--trace`, a dylib that logs every settings key the app reads at
runtime) and scene `steps:`/`url:`/`env:` for apps without launch arguments.

Not yet: the iPhone Duo's sideways and inner screens need Device Hub, which macOS trusts per Claude Code version
(grant `~/.local/share/claude/versions/<version>` in Accessibility); `performAccessibilityAudit` through XCUITest;
baselines; motion (slice 2) and physics (slice 3).

## AI review backends (decided 2026-12-11, built in a later slice)

Bogdan: "we need to have the option for both claude/other AI CLI in case the user has a subscription or with the API
key". The AI review is one interface with two kinds of backend, chosen in lens.yml:

```yaml
ai:
  backend: claude-cli        # claude-cli | codex-cli | gemini-cli | anthropic-api | openai-api | command
  model: claude-opus-5-5     # optional; the CLI's default otherwise
  command: ...               # backend: command — any program that takes a prompt and image paths, prints JSON
  budget: {scenes: 20}       # at most this many scenes per run go to the model
```

- **A CLI** uses the subscription the user is already signed into (Claude Code's `claude -p` with the screenshots
  attached, `codex exec`, `gemini`). No key in Lens or the repo; Lens checks the CLI is installed and signed in
  (`lens doctor`).
- **An API** reads its key from the environment only (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`), never from lens.yml.
- Either way the model gets the screenshot, the element list and the rule findings, answers in a fixed JSON schema
  (findings with boxes and reasons), and its findings are marked `source: ai`, warn by default, never errors, until
  proven on fixtures like any rule. `--no-ai` skips it; a run without a backend skips it with a note.
