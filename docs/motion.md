# Motion

Slice 1 judges still screens. Motion judges what moves (a drink sloshing, a loop, a transition) from a recording of
the simulator. Built: recording, frame decoding, pacing and the refusal, the first two checks (each proven on
fitness-app's kept cup recordings) and filmstrips. A live run of fitness-app's cup (Release, 2026-12-11) passes with
the same numbers as the kept good run. Goldens, state traces and the app's Motion view come next.

## Writing a motion

In `lens.yml`:

```yaml
motions:
  cup-lean:
    scene: today                            # opens like this scene: its args, env, url, steps
    args: [-cupScript, "YES", -cupIce, "NO"]   # more launch arguments: the app scripts the motion itself
    seconds: 27                             # how long to record
    phase_log:                              # when the app logs its phases: lines in its log, timed by their clock
      file: Documents/log/app.log           #   (in the app's data container)
      pattern: "cup script: (?P<phase>.+?) at"
    phases: {rest: 2.7, lean 25° right: 4.7, lean 45° left: 7.7, upright: 11.7, shake: 13.7, end: 26.7}
    regions:                                # in points; what each check watches
      drink: {box: [126.7, 333.3, 220, 146.7], colours: ["#CB6560", "#9F394C", "#A3BD6A", "#829E5D"], within: 25}
    checks:
      motion.edge-jitter: {region: drink, phases: [lean 25° right, lean 45° left]}
      motion.settles: {region: drink, phases: [end]}
```

- **Phases** are seconds into the recording, and each runs to the next. Lens starts the recorder, then launches the
  app, so fixed times line up with the app's timeline give or take the launch (about half a second).
- **`phase_log`** is better wherever the app can log its phases. Its times come from the app itself, so a stalled
  launch can't shift them.
- **`colours`** are what a region tracks: any of them, within ΔE `within` (CIELAB). Pick them from the art; the cup's are
  the print's strawberry and matcha.
- **A Release build** for motions: `app.motion_path` and `app.motion_build` (Lens's screenshots can stay on Debug).
  Motion is judged at real speed: fitness-app's Debug build ran the cup's solver at 37 % of real time and drew 10
  frames a second, which Lens refuses.
- Other keys:
  - `look` and `screen` (defaults: the first look and the default screen);
  - `scale`: pixels per point, 3 on today's iPhones;
  - `min_frame_rate`: new frames a second in fast motion below which a run is refused (default 20; a loaded Mac
    draws 10, a healthy run 50–60, an app animating at 30 on purpose about 30);
  - `expect_movement: false` for a motion meant to be still.

## Running

| Command | What it does |
|---|---|
| `lens run --motion cup-lean [--build]` | Warm up (one launch), record, judge. Writes `.lens/motions/<stamp>-<name>/`: `video.mp4`, `marks.json`, `result.json`, `filmstrip.png`. Globs work: `--motion 'cup-*'`. `--build`/`--install` use the motion build |
| `lens judge-video <file> -m cup-lean [--marks marks.json] [-r <check>] [--filmstrip out.png]` | Judge a recording that's already made. `--marks` replaces the phases (`{phase: seconds}`; cup-review's `{"bare": {...}}` works too) |
| `lens clip <file> <name> -m cup-lean --from 8.2 --to 12.2` | Cut part of a recording into a motion fixture (the region at half size, its phases moved to the clip) |
| `lens prove` | Proves motion fixtures with the rest |

The exit codes are slice 1's: 0 pass, 1 findings, 2 couldn't judge.

## Tested on

Every change is tested on a matrix, never one recording (Bogdan, 2026-12-11: "work for a lot of situations").

- **Synthetic recordings** (`tests/test_motion_synthetic.py`, 45 cases). Frames are drawn with numpy and encoded to
  H.264 by Lens's own video tool (`lens-video encode`), so each situation is a real recording:
  - jitter against ripples at 30, 60 and 120 fps, and at uneven intervals;
  - four writes per drawn frame;
  - a loaded Mac's 10 fps, which is refused;
  - an app animating at 30 fps on purpose, which is judged;
  - a still screen, phases past the end, a colour the region never shows, 2x scale, a region past the screen's edge;
  - a decaying slosh against an endless one;
  - a one-frame hole at eight timing offsets;
  - holes enclosed in strawberry or matcha, open to the top, a single pixel, and a transparent straw.
- **fitness-app's nine kept recordings.** Verdicts unchanged through every measure change.
- **Seven live states of the cup, each one launch with its truth copy in the same frames** (2026-12-11): 78 kcal,
  thin 52, your day 225, strawberry only 300, mid 400, both closed 500, and your day in dark mode. All judged; none
  refused. Glass through the drink shows only in the shake, and only where the cup in the same frame shows glass:
  - small gaps under wave crests at 52 (73 pt²), 78 (2.5 pt²) and 300 (10 pt²);
  - pockets between translucent matcha sheets in the full cups, 400 (6,342 pt²) and 500 (4,533 pt²);
  - none on your day, light or dark.

  Whether the big pockets are flaws or air a hard shake traps is a design call. The first matrix recorded the truth
  as a second launch, which showed a different shake (see "Truth renders"). Its pairings were wrong and are
  replaced by these.

The matrix found six flaws in Lens itself, all fixed:
1. Movement measured between frames in a window depended on the frame rate (30 fps read as "nothing moved").
2. Grey missed equal-brightness colour changes.
3. Colour change counted compression noise.
4. The median step missed jitter on under half the ticks.
5. A 30 new-frames-a-second floor refused apps that animate at 30 fps on purpose (now 20).
6. The truth render was a second launch: in a shake it showed a different state from the drawing (Bogdan circled
   the mismatches). It is now a copy in the same frames, from the same state.

## Runs Lens refuses (exit 2), never passes

- **Drawn too slowly.** Lens counts new frames a second wherever a region moves fast. Healthy runs draw 50–60. A loaded
  Mac drew 10 (fitness-app's `i78`, 2026-12-10), and so did a Debug build whose cup solver ran at 37 % of real time
  (2026-12-11). A frozen frame can't jitter, so such a run proves nothing.
- **Nothing moved** from the first phase on: the motion didn't play. A motion that is meant to be still says
  `expect_movement: false`.
- **No check could judge anything.** For example, the app never marked the phases: a first launch on a just-booted
  simulator stalled fitness-app for 30 s, and its script ran every phase at once before it drew (2026-12-11).
- Before recording, Lens launches the app once, then waits up to 30 s for the Mac's load to fall under its core
  count (not straight after a build). The pacing check, not the load, is what refuses a slow run.

**The filmstrip** shows one frame per phase (its middle), then each finding at its worst moment with its region in red.
Look at it before trusting a verdict: it shows whether the motion played (the drink leaning each way), which no
number does.

## Truth renders: what the app must expose

Some questions can't be answered from the real render's pixels: where exactly is the drink, and is that dry glass
or drink? The art's ink, the canvas weave, the ice, compression and a one-pixel shift all look like an answer.
fitness-app's `cup-review.py` tried with an empty cup as a reference. Its glass and blob checks flagged every
recording, good or bad, and the pre-fix runs scored the same as the accepted ones, so no threshold could separate
them (2026-12-11).

So Lens asks the app instead. **Checks of what was drawn where require the app to expose a truth copy**, drawn in
the same frame as the real drawing, beside it, from the same state. It's switched on by a launch argument, and it
draws the moving thing in flat colours, one per kind of pixel, computed from the same values as the real drawing
(coverage, the share of each liquid), with nothing else over it. A check that needs one (`needs: truth` in `lens
rules`) refuses a motion without one, and says what the app has to add.

```yaml
    regions:
      cup: {box: [120, 160, 233, 330]}
      cup-truth: {box: [30, 152, 82, 110]}  # where the app draws the copy, in the same frames
    truth:
      args: [-cupTruth, "YES"]              # the app's launch argument, added to the same launch
      region: cup-truth
      scale: 0.42                           # the copy's size against the real drawing (holes are measured in its points)
      classes: {strawberry: "#FF0000", matcha: "#00FF00", glass: "#0000FF", lid: "#FFFF00"}
      within: 100                           # RGB distance to a class colour (flat colours sit 255 apart)
```

Rules for the app's truth copy:
- **Same frame, same state.** Draw it in the same draw call as the real drawing, from the same simulation step, never
  in a second launch or a second view that advances the state again. The first version (2026-12-11) recorded the
  truth as a second launch. Two launches of fitness-app's scripted cup agree to 0.2 % of pixels while calm, but
  differ by up to 2.5 % in a shake. So the truth frame and the real frame showed different splashes, and its
  side-by-side comparisons were wrong (Bogdan circled them).
- **Same values as the real drawing.** It must come from the same coverage and shares, not a separate model. Then a
  hole in the real drawing is a hole in the copy.
- **Only what a person sees.** Leave out what the real drawing hides, as transparent, not a class: front art (the
  cup's eyes, mouth, lettering), and parts that are something else (the straw where no drink covers it). Draw
  nothing else over the copy.
- **Clear of the interface.** Put it where nothing covers it. fitness-app's sits left of the cup's upper half; the
  day's tags lie lower.
- **A test mode only.** It is never shown to a person.

fitness-app's is `-cupTruth YES` (`CupView` draws it; `cupDrinkSim`'s `truth`; the front art is erased with
`destinationOut`). Every drawn frame is judged, not a sample: a flaw that lasts one frame was caught or missed by
where ten-a-second ticks fell.

## The checks

| Rule | Measures | Calibrated on |
|---|---|---|
| `motion.edge-jitter` | How much the region's tracked colour grows or shrinks from one 30th of a second to the next while held: the **mean** step, after `skip_s` for the pose to arrive. Flags over 0.6 %. The mean, not the median: an edge that jumps on fewer than half the ticks has a median of zero | Column-built edges (`b52`, `b52b`): 0.97–2.1 %. Plane-built (six kept runs, seven live states): 0.06–0.46 %. Synthetic jumps averaging 1.3 px a frame: 1.1 %; a 0.3 px shimmer passes (the floor) |
| `motion.settles` | The region's median colour change a tick (each channel less 4 levels of compression noise) over the last `window_s` of each phase listed. Flags over 0.08 | A resting drink: 0.00–0.04. One still sloshing: 0.8. Synthetic: a decaying slosh passes, an endless one flags |
| `motion.truth-holes` (needs truth) | In every drawn frame of the truth copy: background-class pixels (dry glass) completely enclosed by the liquid classes, in pieces of at least `min_pt2` (2 pt² of the real drawing) | Seven live states, one launch each: holes only in the shake, matching visible glass on the cup in the same frame (a triangle under a wave crest at 52 kcal; pockets between matcha sheets in full cups). Your day and its dark version: none |

Measures run at about 1.5 pixels a point. Change is measured in colour, with each channel's compression noise taken
off (a red drink moving over an equally bright lilac barely changes in grey). Movement compares what was on screen
at two moments 100 ms apart, whatever the frame rate, and counts pixels changing by over 12 levels. Anything comparing one moment with the next samples the recording at a fixed
30 a second. simctl writes a frame whenever the screen changes, often repeating the last one, so raw frame-to-frame
steps depend on how busy the Mac was.

**What didn't work, kept so nobody tries it again:** generic pixel measures can't tell legitimate ripples on a big
drink from a jumping edge. I tried mean change, strong-change pixels, one-frame blinks, and excursions that return
within k frames. On every one of them `h400` and `g-berry` (still) scored as high as `b52b` (jittering). Tracking the
thing's own colour is what separates them, which is what fitness-app's proven check did.

## Proofs

| Fixture | Source | Must |
|---|---|---|
| `motion-drink-edge-from-columns` | `b52b`, held at 45° | flag `motion.edge-jitter` |
| `motion-drink-edge-plane` | `h78`, the same phase | stay quiet, and be judged |
| `motion-loaded-mac` | `i78`, the same phase | be refused |
| `motion-drink-still-sloshing` | `h78`, 1.4 s into the shake | flag `motion.settles` |
| `motion-drink-at-rest` | `h78`, the end | stay quiet |
| `motion-drink-glass-in-a-wave` | 52 kcal, one launch with its truth copy, in the shake: a wave crest closes over a triangle of glass, the same shape in the copy and on the cup | flag `motion.truth-holes` |
| `motion-drink-whole-in-a-shake` | your day (225), the same part of the shake | stay quiet |

Breaking each measure fails exactly its own fixture (checked 2026-12-11). The sloshing drink is a real moving drink,
not a bug: no kept recording shows a drink that never sleeps.

## Not built yet

1. **Flashes** (WCAG's three a second) and **one-frame snaps.** No kept recording shows either; each needs one that
   does before its rule can be proven.
2. **Goldens and `lens accept`** (a run's measures per phase kept as the baseline, later runs compared with it).
3. **State traces** (`-lensTrace <area>`: the app writes its own numbers per frame). This touches the cup's code, where
   another session has uncommitted work.
4. **The rest of `cup-review.py` on the truth render.** Cuts (a wet edge up a wall taller than the floor is deep) and
   the lid (drink shows through it only where it's against it) are next. Dark blobs need the real render compared
   with the truth render at the same moment, so both runs must replay the same state. The script is still the
   review until then.
5. **The Motion view in the Mac app,** and motions in the run report (so that `lens tasks` and `lens compare` see them).
6. **Recording on a folded or rotated screen** (Device Hub).
