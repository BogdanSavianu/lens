# Lens: research (2026-12-10)

What other people use to test apps, animations, simulations and designs, and what each finding means for Lens. The
survey covered twelve areas: iOS tooling, snapshot testing, design linting, motion, physics and fluids, AI review,
report UIs, agent-friendly CLIs, flakiness, accessibility looks, automated exploration and device performance.
Primary sources were read where the details mattered: the FlickerLib README, the AOSP motion library's sources, and the
Seenomaly, Owl Eyes, UIS-Hunter, O'Sullivan et al. and Um et al. papers. **Unverified** marks claims that come only
from secondary pages.

## 1. The one-paragraph answer

No existing tool does what Lens is for: judge a native iOS app's design, its motion and its simulated physics, on the
iPhone Duo, without a cloud service. The pieces exist separately:

- **Snapshot testing** (swift-snapshot-testing, Chromatic, Applitools) catches *changes*, but not whether the result
  was ever right.
- **Accessibility linters** (Apple's audit, Google's ATF, AccessibilitySnapshot) read the element tree, not the pixels.
- **Android's FlickerLib and its motion library** are the only serious *motion* testing systems, and they assert over
  traces of UI state per frame, not over video.
- **Game studios** test rendering with reference images (Unity, Unreal) and glitch-detecting CNNs (EA SEED). Physics
  engines test with determinism hashes (Box2D) and conservation or symmetry relations (metamorphic testing).
- **AI review** (Maestro, Midscene, Applitools Autonomous, the research on VLMs) helps, but only as an advisor. It is
  measurably weak on physics in video, and much better when given a reference image and a list of what counts as a bug.

Lens's job is to join these on one scene model, with the app exporting its own state the way Android's system UI
exports layer traces.

## 2. iOS capture and control

| Tool | What it gives Lens | Notes |
|---|---|---|
| **AXe** 1.8 (`/opt/homebrew/bin/axe`) | `describe-ui`: the full accessibility tree as JSON (type, label, identifier, frame in points, enabled, traits); `tap`/`swipe`/`type`/`gesture`/`batch` by identifier or point; `screenshot`; `record-video` (H.264, **max 30 fps**) | Works from outside the app: no test target, no code in the app. Tried on the Duo: 507 KB tree, the workout page's switch buttons with their identifiers and frames. |
| **simctl** | `io recordVideo` (full display rate, h264/hevc, `--display=` for the Duo's screens); `ui appearance light\|dark`, `ui increase_contrast`, `ui content_size increment\|decrement\|<size>`; `status_bar override` | `status_bar` was reported broken on iOS 16–17 simulators (Jesse Squires, 2022 and 2024): verify it on 27.2 or mask the status bar. Use recordVideo for motion (AXe's 30 fps cap is too low for 120 Hz motion). |
| **XCUITest** | `performAccessibilityAudit` (contrast, element detection, hit region, clipped text, Dynamic Type, traits, descriptions); `XCTHitchMetric` (iOS 26+; hitch count, hitch time ratio, frame rate) | Audit: Xcode 27.1–27.2 forum threads report false positives on SwiftUI and results that change after a sheet opens, so treat it as advisory with a known-issues list. Hitch metric: the simulator reports only duration, so full metrics need a device; reported not to see MTKView (our cup is Metal). |
| **Xcode 26+ UI recording** | Records taps into XCTest code; test reports with video of each run (WWDC25 #344) | Useful to write flows; not an oracle. |
| **Swift Testing attachments** | `Attachment.record` of images into the test report (image attachments ST-0014, Xcode 26.4-era) | Lets unit-level physics tests attach their own plots and frames. |
| **Xcode 27** | Device Hub's inspector for accessibility settings; agents can render previews with variants and drive the simulator; Swift 6.4 flaky-test repetition, an `evaluates` trait for AI output | Mostly secondary sources (blogs on WWDC26); check before relying on any. |
| **MCP servers** (XcodeBuildMCP, mobile-mcp, ios-simulator-mcp) | Agents drive simulators | None does visual or motion judging. Lens can offer its own `lens mcp`. |

**For Lens:** capture through AXe and simctl, with no code in the app beyond launch arguments. Use XCUITest only for
Apple's audit and the hitch metric on the phone.

## 3. Snapshot and visual regression testing

- **swift-snapshot-testing** (Point-Free) is the iOS standard. Its perceptual mode compares by CIELAB ΔE
  (`CILabDeltaE`), not raw bytes. **Prefire** and **Emerge/Sentry SnapshotPreviews** turn every `#Preview` into a
  snapshot test and render a component *alone*.
- **AccessibilitySnapshot** (Cash App) renders a picture of the accessibility hierarchy with a legend: a reviewable
  image of what VoiceOver sees. It's known to differ from real VoiceOver in places.
- **Hosted services**: Chromatic, Percy, Applitools, Happo; open source: Argos, Lost Pixel, reg-suit, BackstopJS.
  **Meticulous** records real sessions and replays them against new code.
  - **Chromatic's review**: a snapshot that differs from its baseline is "unreviewed". Accept updates the baseline;
    deny keeps the *old* baseline, and the change stays unreviewed in later builds. Baselines are per branch.
  - **Applitools' match levels**: Strict (anything a human sees), Layout (structure only, content ignored), Content
    (ignore colours), Dynamic (content that changes in a known pattern). The advice is Strict for the page and Layout
    regions for the parts that change.
- **Diff algorithms**:
  - **pixelmatch**: counts pixels, aware of anti-aliasing.
  - **odiff**: about 2× faster than pixelmatch.
  - **SSIM/dssim**: compares structure, robust to font noise.
  - **NVIDIA FLIP**: models human perception and was built for rendering, so it's unproven for UI. It's on pip as
    `flip-evaluator` 1.7, with an NVIDIA research licence.
- **Flakiness**: the causes are fonts, anti-aliasing, the GPU path, clocks, status bars and unstable sort order. The
  fix order is: pin the environment (one simulator and runtime), wait for the screen to settle, mask anything that
  changes by itself, and only then add tolerance.

**For Lens:**

- Keep baselines with Chromatic's accept/deny semantics.
- Give each region its own match level: strict on the page, layout or ignore on the living art (the cup).
- Diff with ΔE2000 and anti-alias awareness; FLIP is optional.
- Add an "object harness" scene: the cup rendered alone, the way SnapshotPreviews renders components.

## 4. The eye for design (static checks)

- **Google's ATF / Accessibility Scanner**: TouchTargetSize (48 dp), **ImageContrastCheck from the screenshot**, and
  UnexposedTextCheck (beta): it OCRs the screenshot and flags text that the accessibility tree doesn't expose.
- **Apple's HIG**: hit targets at least 44 × 44 pt; text should enlarge to at least 200 % without truncation; Reduce
  Motion should minimise or remove animations (scaling, spinning and peripheral motion are the named triggers).
- **Owl Eyes (ASE 2020) and Nighthawk (TSE 2022)**: CNNs on screenshots. Display issues in real apps, by share:
  | Issue | Share |
  |---|---|
  | component occlusion | 47 % |
  | missing image | 25 % |
  | text overlap | 21 % |
  | null value ("null" shown as text) | 6 % |
  | blurred screen | 1 % |

  Reported precision and recall: 0.85 and 0.84 for Owl Eyes, 0.84 and 0.84 for Nighthawk.
- **UIS-Hunter (ICSE 2021)** checks 71 Material "don't" guidelines with precision 0.81 and recall 0.90. Each guideline
  is **first-order logic over five kinds of "atomic UI information"**:
  - component metadata (type, frame, count, hierarchy, text)
  - typography as rendered (truncation, wrapping, resizing)
  - iconography
  - primary colour
  - edges

  Example smells: text truncation, illegible text, a single button in a confirmation dialog, a tab attached to the
  bottom navigation, two icons in one button.
- **GVT (ICSE 2018, used by over a thousand designers at Huawei)** compares an implementation against its mockup and
  reports each violation with a screenshot. GUIPilot reports +66 % over it.
- **Galen**: a layout spec language that places elements relative to each other ("near", "above", "aligned", "inside"),
  so one spec holds at every window size. That fits the Duo's changing windows.
- **Contrast**:
  - WCAG 2: 4.5 : 1 for text, 3 : 1 for large text.
  - APCA (the WCAG 3 draft) is polarity-aware and judges dark pairs as lower contrast than WCAG 2 does.
  - Neither standard was designed for text over pictures, which is exactly our poster type.
- **Text from pixels**: Apple's Vision OCR returns boxes for recognised text. Forum threads report an iOS 27 regression
  in the `.accurate` model; Lens runs Vision on macOS and must self-test it.
- **Screen parsing**: Microsoft's OmniParser v2 (YOLOv8 + Florence-2) finds UI elements in a screenshot with no tree.
  It's weak on small elements and needs human judgement. Useful for art drawn in Metal or a Canvas, which has no
  tree.

**For Lens:** this is the biggest design change. Build a **scene model** with UIS-Hunter's five layers plus our own:

- the accessibility tree (AXe)
- OCR boxes of the text as rendered
- a colour map
- edges
- the app's exported state

**Checks are rules over that model**, written as small predicates, in the Galen and UIS-Hunter manner. The project's
own rules live in the project, and many of fitness-app's CLAUDE.md lessons become machine checks, for example:

- "each number shows once per screen" → no repeated numeric text on a screen
- "content inside the content margins" → frames inside the margins
- "a sheet clear of the vertical bar's circles" → no overlap with the bar items
- "never leave the vertical-bar column empty" → the column has content
- "no fixed width" → the outer screen keeps 466 pt after a fold

Built-in rules come from ATF, Owl Eyes, UIS-Hunter and Apple's HIG.

## 5. Motion and animation

- **Android FlickerLib** (AOSP `platform_testing/libraries/flicker`) is the closest model.
  - It records a **trace** of the window manager's and layers' state per frame (a video only on request) for each
    run of a transition, repeated to catch flakes.
  - Assertions are scoped in time: `forAllEntries()`, `forRange(start, end)`, `inTheBeginning()`, `atTheEnd()`, and
    chained with `then()`. For example, `showsBelowAppWindow("wallpaper").then().hidesBelowAppWindow("wallpaper")`.
  - A failure names the trace file, the timestamp, the assertion and its reason, e.g. "first empty point: 0, 99".
- **The AOSP motion library** (`libraries/motion`):
  - `MotionTestRule` records an animation as a **`TimeSeries`**: `frameIds` (`TimestampFrameId` in ms, or a
    `SupplementalFrameId` label for frames before or after) and named `Feature`s, each with one data point per frame.
  - It's compared with a **golden JSON**, with a `.actual.json` written beside it as PASSED, FAILED or
    MISSING_REFERENCE, and a **filmstrip** (a screenshot per data frame) compared as a bitmap golden.
- **Jetpack Compose** pauses the test clock (`mainClock.autoAdvance = false`, `advanceTimeByFrame()`) to test
  animation frames deterministically. iOS has no equivalent; we already script motion with `-cupScript`.
- **Seenomaly (ICSE 2020)** lints animations against design "don'ts" from video at 5 fps, 8 frames, ≤ 5 s per action.
  - The guidelines: no scrim behind a dialog, an invisible bottom-sheet scrim, missing shadow, one surface passing
    through another, a card moving behind cards, card flips, a snackbar over the bottom bar, stacked snackbars,
    stacked banners.
  - Accuracy: 0.86–0.90 on synthetic data. Its point is that "design violations look normal in static images".
- **Lag from screencasts**: MobileGUIPerf and GUIWatcher measure responsiveness from screen recordings in CI.
- **Frame pacing from video**: the duplicate-frame method (Digital Foundry style). Compression makes identical frames
  differ, so compare with a tolerance, and handle tearing.
- **Flicker in video research**: *warping error* is the change between consecutive frames left after aligning them by
  optical flow (occlusions masked). It separates *motion* (explained by flow) from *flicker* (not explained), which is
  exactly the slosh-vs-flicker distinction the cup needs.
- **Apple's hitch targets**: a hitch time ratio of 5 ms/s or less is good (WWDC20 #10077); MetricKit's
  `MXAnimationMetric` reports the same in the field.
- **Flash safety**: WCAG 2.3.1 limits flashes to three per second, with separate general and saturated-red thresholds
  (G15 says use a tool; PEAT is Windows-only). A sloshing bright drink against a dark ground should never trip it, but
  a gag's flash might.
- **Point tracking**: CoTracker and SAM 2 track objects through occlusion in video. They're heavy, and only needed when
  the app can't export the positions itself.

**For Lens:** motion is checked on two kinds of trace, with FlickerLib-style assertions over time:

1. **State traces** the app writes itself (JSONL, one line per frame under a launch argument: the drink's levels,
   each cube's position and depth, foam height, the volume). These are the motion library's `TimeSeries`, kept as
   goldens with a filmstrip.
2. **Pixel traces** from the recording, per region:
   - frame pacing, stillness, snaps, fades, settling
   - **flow-compensated flicker**
   - loops after a cover
   - flash safety
   - Reduce Motion compliance (the same script with the setting on must move less)

## 6. Physics and simulation (the cup)

- **Determinism**: Box2D runs a "FallingHinges" determinism test in CI and compares a hash at the end; its 3D sibling
  and the Avian engine hash state **every step**, so a mismatch shows *where* runs diverge. Cross-platform determinism
  needs no fast-math and no FMA (`-ffp-contract=off`); on one binary and one platform it comes for free.
- **Metamorphic testing** checks relations across runs when no oracle exists: rotation and mirror invariance,
  conservation of energy, mass and momentum, time reversal, refinement. It has been used on PDE solvers, ocean models
  and a 2D physics engine.
- **Validation cases**: SPHERIC's benchmarks (Test 2, a 3D dam break; Test 12, a floating body at relative density
  0.68 with heave and roll measured against experiment) and the still tank, whose pressure should stay hydrostatic.
- **Perception** (O'Sullivan et al., SIGGRAPH 2003, read in full):
  - Viewers accept speed-*ups* more than slow-downs.
  - **Gaps at contact are far less acceptable when visible than when hidden** (p < 0.0001).
  - Delays of about **60 ms at a contact** are accepted on average.
  - Angular-velocity errors are tolerated more than linear ones.
  - They turn each threshold into a Gaussian "probability of looking right".
- **Liquid perception** (Um, Hu, Thuerey, SIGGRAPH 2017, read in full): pairwise studies with **a real reference
  video** are consistent across rendering styles (r = 0.97 between setups). Without one, opinions flip (r = −0.013
  between opaque and transparent renders). "The availability of a visual reference is crucial for a consistent
  evaluation of the liquid motion", and the reference needn't match the rendering style.
- **Particle-fluid surfaces** flicker when particles' neighbourhoods change from frame to frame. Temporal coherence is
  an open problem in surface reconstruction (Beta Mesh and later work); our 78 kcal jitter was this.
- **The drink's own physics**:
  - Ice (about 0.92 g/cm³) floats about 92 % submerged in water at rest (Archimedes), so a resting cube's submerged
    fraction is an oracle.
  - Milk foam is defined by drainage, coalescence and disproportionation, with a measured "half-lifetime" (oat milk's
    foam lasts longest; foam should last about 10–15 minutes for a cappuccino).
  - No source was found on layered drinks mixing when shaken (a gap).

**For Lens:** physics probes are relations over the state trace, each with a known-bad and a known-good run:

- the volume stays within ε every frame
- a left lean and a right lean give mirrored traces
- the same script twice gives the same per-step hash (fixed timestep)
- the drink comes to rest by a deadline
- a resting cube sits at its density's depth
- cubes never jump more than N mm in a frame and never cross a wall
- a submerged cube shows only near the glass (Bogdan's rule)
- foam only drains, never grows at rest
- layers stay ordered by density at rest
- contact gaps between ice and drink are zero where visible

**Reference videos of the real thing** are first-class: a real iced matcha with a strawberry layer, filmed shaken.
Lens shows them beside the app for human review and attaches them to every AI review.

## 7. AI review

| Source | Finding |
|---|---|
| Maestro `assertNoDefectsWithAI` / `assertWithAI` | A screenshot sent to an LLM for layout defects (spacing, alignment, clipping, overlap), with HTML and JSON reports. `optional` defaults to **true**, so an unstable AI answer never breaks CI. Needs Maestro Cloud. |
| Midscene.js `aiAssert` | Natural-language checks by a vision model; the verdict depends on the model. |
| UICrit (UIST 2024, Google; 983 screens, 3,059 critiques by 7 designers) | Few-shot examples plus *visual prompting* improved LLM UI critique by 55 %, but it "still falls short of human evaluators". Box IoU of LLM critiques is about 0.35. |
| VLMs on HTML5 canvas bugs (2025) | Up to 100 % per-app detection **when given the app's README, a list of bug types and a bug-free reference screenshot**; very app-dependent; best on state bugs. |
| VideoGameQA-Bench (NeurIPS 2025) | Frontier VLMs find glitches in images up to 82.8 % and in videos up to 78.1 %, struggle with clipping, and are weakest at visual regression (about 45 %, from a secondary source) and at pinpointing *when* a glitch starts. |
| PhysGame (880 glitch videos) | Video LLMs are poor at physics violations; fine-tuning helps a few points. |
| RESP / RefGlitch (2026) | Giving the model a **reference frame** from earlier in the same video fixes misses such as a missing object that a single frame can't reveal. |
| Set-of-Mark (Microsoft 2023) | Numbered marks drawn on the image let a model point at elements reliably. |
| LLM-as-judge studies | Position and style biases are systematic. Repeat runs and permutations calibrate them; disagreement between runs flags hard cases. |
| Claude's vision docs | Images over 1568 px on the long edge are scaled down; put images before text; up to 100 images per request; ask for absolute pixel coordinates. |

**For Lens:** the AI review is advisory and off by default.

- **Inputs, every time:** the project's design rules, a list of what counts as a defect, a **reference** (the accepted
  baseline, or the real-drink video), numbered boxes from the tree drawn on the shot, and the deterministic checks'
  findings, so it adds rather than repeats.
- **For motion:** filmstrips and metric plots, not raw video. It is never the physics oracle.
- **Each finding** comes back with a box, a severity and a confidence. It runs twice, and disagreement lowers the
  confidence.
- **Few-shot examples** are the project's past corrections (fitness-app's lessons are a ready-made UICrit of our own).
- **Backends:** `claude -p --output-format json --json-schema` (Bogdan's subscription; attaching images may need
  stream-json input or the Read tool, **to verify**) or the Anthropic API with a key.

## 8. Reports and the human UI

- **Playwright's HTML report and trace viewer**: a run list with pass/fail/flaky filters and search; each test's
  timeline of actions with the locator and time taken, and a live snapshot per step.
- **Chromatic**: per-snapshot accept/deny, unreviewed counts, baselines per branch; UI review as a separate sign-off.
- **Unity's Graphics Test results window**: reference vs actual vs diff, with accept as reference.
- **Perfetto UI** opens Chrome trace-event JSON (counters as `ph: "C"` tracks) or its own protobuf, so metric traces
  can be explored there for free.

**For Lens:** `lens ui` is a local web app with:

- runs, with filters and search
- a scene grid (shot, findings boxed, look, screen)
- a baseline review with a slider and onion skin, and accept/deny
- a **motion view**: filmstrip, a scrubber over the recording, metric charts and state-trace charts on one timeline,
  and the reference video beside it
- the AI review's notes

It exports to Perfetto as an escape hatch.

## 9. CLI for humans and agents

Practitioner conventions (no standard yet):

- stdout carries only data (JSON when piped or with `--json`); progress goes to stderr
- one result envelope (`schema`, `ok`, `findings`, …)
- stable, documented exit codes
- no prompts ever; everything is a flag
- `lens schema` prints the JSON Schemas
- flags to keep the output small (`--summary`, `--fields`, `--limit`)
- renames only with a major version
- an MCP mode lets agents call the same commands as tools

## 10. Choosing what to run

**Test impact analysis**: Tuist's selective testing re-runs only the targets that changed; SwiftTestSelection maps
XCUITest flows to features; coverage-based selection maps tests to the files they ran.

**For Lens:** `files:` globs per scene and per motion choose what `--changed` runs; full mode runs everything.

## 11. Proving the probes

Mutation testing scores a suite by the share of seeded faults it catches (Muter does this for Swift). A surviving
mutant often means a weak oracle.

**For Lens:** `lens prove` runs every probe on its known-bad fixtures (each must fail) and known-good fixtures (each
must pass), and reports a kill rate. fitness-app's lesson "prove each check on the frame it's meant to catch" becomes
part of the engine. Lens also refuses a run it can't judge: a loaded Mac (most frames duplicated), a blank reference,
or zero counts.

## 12. Further out

- **LLM-driven exploration** (DroidAgent, GPTDroid, VisionDroid, GraphDroid) finds non-crash functional bugs by
  driving the app and judging each new screen. A later `lens explore` could drive the app through AXe and run the
  scene checks on every screen it reaches.
- **Mockup vs build** (GVT): compare a screen against its HTML mock or Penpot board.
- **Pseudo-localisation and right-to-left**: launch arguments for doubled strings and RTL find truncation (the app is
  English-only, so optional).

## Sources

iOS and capture:
- [Apple: XCTHitchMetric](https://developer.apple.com/documentation/xctest/xcthitchmetric)
- [WWDC20 #10077: Eliminate animation hitches with XCTest](https://developer.apple.com/videos/play/wwdc2020/10077/)
- [WWDC23 #10035: Perform accessibility audits](https://developer.apple.com/videos/play/wwdc2023/10035/)
- [Forum: SwiftUI support in accessibility audits (Xcode 27.1)](https://developer.apple.com/forums/thread/851560)
- [Forum: Element detection and contrast with sheets (Xcode 27.2)](https://developer.apple.com/forums/thread/854036)
- [WWDC25 #344: Record, replay and review](https://developer.apple.com/videos/play/wwdc2025/344/)
- [Swift Testing attachments](https://developer.apple.com/documentation/testing/attachments)
- [ST-0014: image attachments](https://forums.swift.org/t/accepted-st-0014-image-attachments-in-swift-testing-apple-platforms/81868)
- [simctl status_bar still broken (2024)](https://www.jessesquires.com/blog/2024/01/04/simctl-status_bar-still-broken/)
- [Xcode 27 roundup (secondary)](https://www.kxcoding.com/en/article/xcode-27-release-highlights)
- [mobile-mcp listing](https://github.com/joshuayoes/ios-simulator-mcp)

Snapshots and visual regression:
- [swift-snapshot-testing perceptual precision PR](https://github.com/pointfreeco/swift-snapshot-testing/pull/628)
- [Prefire](https://github.com/stefanceriu/Prefire)
- [SnapshotPreviews](https://www.github.com/EmergeTools/SnapshotPreviews-iOS)
- [AccessibilitySnapshot](https://www.github.com/cashapp/AccessibilitySnapshot)
- [Chromatic: in-PR workflow](https://www.chromatic.com/docs/in-pull-request)
- [Applitools match levels](https://applitools.com/docs/eyes/concepts/best-practices/match-levels)
- [Argos: fixing flaky visual tests](https://argos-ci.com/blog/fix-flaky-visual-tests)
- [Argos: best visual regression tools 2026](https://argos-ci.com/blog/best-visual-regression-testing-tools)
- [NVIDIA FLIP](https://research.nvidia.com/publication/flip)
- [flip-evaluator](https://pypi.org/project/flip-evaluator/)
- [Pixelmatch limitations](https://camoa.github.io/dev-guides/testing/visual-regression/pixelmatch/pixelmatch-limitations/)
- [Unity Graphics Test Framework](https://docs.unity3d.com/Packages/com.unity.testframework.graphics@9.0/manual/test-authoring/graphics-tests-introduction.html)
- [Unreal screenshot comparison](https://dev.epicgames.com/documentation/en-us/unreal-engine/screenshot-comparison-tool-in-unreal-engine)

Design linting:
- [Owl Eyes](https://arxiv.org/abs/2009.01417)
- [Nighthawk](https://arxiv.org/abs/2205.13945)
- [UIS-Hunter / Don't Do That!](https://xin-xia.github.io/publication/icse213.pdf)
- [GVT](https://arxiv.org/abs/1802.04732)
- [Galen](https://www.galenframework.com)
- [ATF checks (Calm engineering)](https://blog.calm.com/engineering/automated-accessibility-testing-for-android)
- [Accessibility Scanner](https://support.google.com/accessibility/android/answer/6376570)
- [Apple HIG: Accessibility](https://developer.apple.com/design/human-interface-guidelines/accessibility)
- [Apple HIG: Motion](https://developer.apple.com/design/human-interface-guidelines/motion)
- [APCA introduction](https://github.com/Myndex/apca-introduction)
- [Vision text recognition](https://developer.apple.com/documentation/vision/recognizing-text-in-images)
- [Forum: iOS 27 OCR regression](https://developer.apple.com/forums/thread/851862)
- [OmniParser v2](https://huggingface.co/microsoft/omniparser-v2.0)

Motion:
- [FlickerLib README](https://android.googlesource.com/platform/platform_testing/+/main/libraries/flicker/README.md)
- [AOSP motion library](https://android.googlesource.com/platform/platform_testing/+/main/libraries/motion/)
- [Compose: test animations](https://developer.android.com/develop/ui/compose/animation/testing)
- [Seenomaly](https://chunyang-chen.github.io/publication/Seenomaly_ICSE20.pdf)
- [GUIWatcher](https://arxiv.org/html/2502.04202v1)
- [Learning blind video temporal consistency (warping error)](https://arxiv.org/pdf/1808.00449)
- [Frame-time analysis from video](https://www.jamesfmackenzie.com/projects/building-a-frame-time-analysis-tool-to-measure-framerates/)
- [WCAG 2.3.1](https://www.w3.org/WAI/WCAG20/Understanding/three-flashes-or-below-threshold)
- [PEAT](https://trace.umd.edu/?p=719)
- [CoTracker](https://arxiv.org/abs/2307.07635)
- [SAM-PT](https://arxiv.org/abs/2307.01197)
- [Material motion choreography](https://m1.material.io/motion/choreography.html)

Physics:
- [Box2D determinism](https://box2d.org/posts/2024/08/determinism/)
- [Jolt docs](https://docsearch.algolia.com/mcp/docs/repo/jrouwe/joltphysics)
- [Avian determinism test](https://docs.rs/crate/avian3d/0.6.0/source/src/tests/determinism_2d.rs)
- [Metamorphic testing of simulation models (NIST)](https://www.nist.gov/publications/metamorphic-testing-continuum-verification-and-validation-simulation-models)
- [Ocean model property testing](https://arxiv.org/pdf/2510.13692)
- [SPHERIC validation tests](https://www.spheric-sph.org/validation-tests)
- [SPHERIC Test 12](https://spheric-sph.org/tests/test-12)
- [O'Sullivan et al. 2003](https://gv2.scss.tcd.ie/cosulliv/Pubs/fidelity.pdf)
- [Um, Hu, Thuerey 2017](https://arxiv.org/abs/2011.10257)
- [Robinson-Mosher et al. 2008, two-way coupling](https://www.cs.ucr.edu/~shinar/papers/2008_solid_fluid.pdf)
- [Milk foams, Soft Matter 2024](https://pubs.rsc.org/en/content/articlehtml/2024/sm/d4sm00518j)
- [Temporally coherent surfaces](https://www.cs.ubc.ca/sites/default/files/tr/2013/TR-2013-02_0.pdf)

AI review:
- [Maestro assertNoDefectsWithAI](https://docs.maestro.dev/api-reference/commands/assertnodefectswithai)
- [Maestro assertWithAI](https://docs.maestro.dev/api-reference/commands/assertwithai)
- [UICrit](https://arxiv.org/abs/2407.08850)
- [Visual prompting for critique](https://arxiv.org/abs/2412.16829)
- [VLMs on canvas bugs](https://arxiv.org/abs/2501.09236)
- [VideoGameQA-Bench](https://arxiv.org/abs/2505.15952)
- [GlitchBench](https://arxiv.org/abs/2312.05291)
- [PhysGame](https://arxiv.org/abs/2412.01800)
- [RESP / RefGlitch](https://arxiv.org/abs/2604.11082)
- [Set-of-Mark](https://arxiv.org/abs/2310.11441)
- [Position bias in LLM judges](https://arxiv.org/html/2406.07791v9)
- [Claude vision](https://platform.claude.com/docs/en/build-with-claude/vision)
- [Claude Code headless](https://code.claude.com/docs/en/headless)
- [VisionDroid](https://arxiv.org/abs/2407.03037)
- [GraphDroid](https://arxiv.org/pdf/2609.10031)

Reports, CLI, selection, proving:
- [Playwright trace viewer](https://playwright.dev/docs/trace-viewer)
- [Perfetto: other formats](https://perfetto.dev/docs/getting-started/other-formats)
- [Agentic CLI design](https://dev.to/tumf/agentic-cli-design-7-principles-for-designing-cli-as-a-protocol-for-ai-agents-2c10)
- [Writing CLI tools agents want](https://dev.to/uenyioha/writing-cli-tools-that-ai-agents-actually-want-to-use-39no)
- [Tuist selective testing](https://tuist.dev/blog/2025/02/18/selective-testing-for-xcode-projects)
- [Martin Fowler: test impact analysis](https://martinfowler.com/articles/rise-test-impact-analysis.html)
- [Muter](https://github.com/muter-mutation-testing/muter)
- [Mutation testing survey](https://mutationtesting.uni.lu/survey.pdf)
