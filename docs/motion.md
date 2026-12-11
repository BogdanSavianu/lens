# Motion (slice 2, the plan)

Status: **proposed, not built.** This is the outline for approval; it becomes the motion docs as the slice lands.

Slice 1 judges still screens. Slice 2 judges what moves: a transition, a loop, the cup's drink. The model is Android's
FlickerLib and motion test library (state traces and filmstrips with goldens), plus pixel metrics for apps that log
nothing. It starts from what fitness-app already does by hand: `scripts/tools/cup-review.py` (record a scripted run,
check cuts, glass through the drink, blobs, flicker while held, asleep at the end, each check proven on the frame it
was built for).

## What a person writes

```yaml
motions:
  cup-lean:
    scene: today                       # opens like a scene (args, ready)
    args: [-cupScript, "YES"]          # the app scripts the motion itself (the simulator has no motion sensor)
    seconds: 12
    regions:                           # boxes in points on the screen; metrics are per region
      cup: [120, 160, 230, 330]
    expect:
      settles: {region: cup, within_s: 4}      # change per frame falls under a floor and stays there
      no_flicker: {region: cup, while: held}   # flow-compensated: motion is allowed, flashing isn't
      no_snaps: {region: cup}                  # no one-frame jumps
  open-workout:
    scene: today
    steps: [{tap: today.tile.workout}]         # AXe drives it
    seconds: 2
    expect:
      pacing: {dropped_frames_max: 2}
```

## What Lens does

1. **Record.** `simctl io recordVideo` while the script or steps run, then decode the frames with AVFoundation through a
   small Swift helper compiled once (as the OCR tool is). No ffmpeg, so no new install. Frames are read in memory; only
   a filmstrip and the flagged frames are written (a 12 s run keeps a few MB, not hundreds).
2. **Refuse a run it can't judge.** Count repeated frames. A Mac under load (just after a simulator boot) drew one
   frame in four, and no jitter check means anything then (fitness-app, 2026-12-10). Such a run is `cannot-judge`
   with the reason, never a pass.
3. **Pixel metrics per region, per frame:**
   - change;
   - stillness;
   - pacing (repeated and missing frames);
   - **flow-compensated flicker** (change left after aligning each frame to the last by block matching, so a slosh
     isn't flicker but a blink is);
   - snaps (one-frame jumps);
   - settle time;
   - loop period;
   - flashes (three a second is the WCAG limit).
4. **State traces** (optional, from apps that write them): `-lensTrace <area>` makes the app write one JSON line per
   frame (the drink's levels and lean, an animation's progress). Assertions on them are FlickerLib's kind: a value
   within a range during a time span, monotonic, settled by time t. Pixels can't tell a cube's depth; a trace can.
5. **Filmstrips and goldens.** Frames at fixed times in one strip, and the metrics as a time series. `lens accept`
   stores them as the baseline; later runs are compared with a tolerance, and the difference is drawn.
6. **Report.** Findings like slice 1's: a rule, the frame range, the region boxed on the frames, the numbers. `lens
   tasks` and `lens compare` work on them unchanged.
7. **The app gets a Motion view:** the filmstrip, a scrubber over the recording, the metrics charted over time with
   the flagged frames marked, and the baseline beside it.

## Proof, as for every rule

Each motion check needs a recording it must flag and one it must pass:
- flicker: the 52 kcal strawberry that "fades away and keeps flickering" (2026-12-10), against the fixed one;
- jitter: the 78 kcal surface that jumped a cell at a time, against the plane surface;
- pacing: the loaded-Mac run that drew one frame in four.

These come from fitness-app's kept cup-review runs (`shots/cup-review/*/run.mp4` and `checks.mp4`, 1.4 GB), so no new
recordings are needed to prove them. `lens judge-video <file>` judges a recording that's already made, which is also
how they become fixtures.

The design's acceptance test for the slice: it flags the column-built cup and passes the plane. Both are kept
recordings (`b52b`, and the later `h`/`i` runs), so the test needs no rebuild of an old commit.

## The cup's checks move in

`cup-review.py`'s checks (cuts, glass through the drink, blobs, asleep) are specific to the cup. They become
fitness-app's own rules in `lens/rules/cup.py` (`rule_paths:` in lens.yml), built on the motion API. The script then
shrinks to `lens run --motion cup-*`.

## Order

1. Recording, frame decoding, pacing, and the refusal (`lens run --motion`).
2. Change, stillness, settle, snaps, flashes, and flow-compensated flicker, each proven on a kept recording.
3. Filmstrips, goldens, and `lens accept`.
4. State traces and their assertions.
5. The cup's checks as fitness-app rules, and the acceptance test.
6. The Motion view in the app.

## Open questions

- **The cup's trace means touching the cup's code.** Another session has uncommitted work in `CupSim`, `CupMotion`
  and `CupShaders` right now. Steps 1–3 need nothing from the app; step 4 waits until that work is in.
- **Disk.** Steps 1–3 and 5 run on kept recordings and need little space. New recordings need a build, and the disk
  guard refuses builds under 6 GB; about 6 GB is free now.
