# lens.yml

One file in the app's repo root. `lens doctor` checks it; every mistake is reported by its path in the file
(`scenes.home.raedy: unknown key`). `lens schema config` prints its JSON schema.

```yaml
name: fitness-app
app:
  bundle: dev.savianu.fitness.dev          # required
  path: ios/build/sim/Build/Products/Debug-iphonesimulator/FitnessApp.app   # installed by --install/--build
  build: xcodebuild … build                # run by `lens run --build`, from the repo root
  base_args: [-resetCache, "YES"]          # every launch gets these first
  motion_path: ios/build/sim-release/Build/Products/Release-iphonesimulator/FitnessApp.app
  motion_build: xcodebuild … -configuration Release … build   # optional: motions are judged at real speed, so
                                           # `lens run --motion --build/--install` use these when given

device:
  simulator: 652908F2-…                    # a name or a UDID (required)
  runtime: 24B91016s                       # optional: the iOS version (27.2) or build `lens setup` downloads when the
                                           # simulator is missing. Without it, setup asks at a terminal and otherwise
                                           # takes the iOS this Xcode builds for. Set it when the app needs an older
                                           # iOS or the device has a runtime of its own (the iPhone Duo's)
  screens:                                 # default [main]; a plain list of names works too
    closed: {display: "1"}                 # simctl --display; `class:0` finds a display by class (the Duo's inner)
    sideways: {display: "1", rotate: right}          # rotate: right | left | upside-down (through Device Hub)
    open: {display: "class:0", fold: open}           # fold: open | closed | partial (through Device Hub)
  default_screens: [closed]                # what a run uses without --screen
  enter: {sideways: ./my-hook.sh}          # optional shell commands run when a run moves onto a screen…
  leave: {sideways: ./my-undo.sh}          # …and off it (for anything Device Hub doesn't do)

looks:                                     # default: {light: {appearance: light}}
  light: {appearance: light}
  dark: {appearance: dark}
  big-type: {appearance: light, content_size: accessibility-extra-large}
  contrast: {appearance: light, contrast: true}
  # args: [...] adds launch arguments for this look

scenes:
  workout:
    args: [-fakeHealth, day, -openDetail, workout]   # launch arguments that open the screen
    ready: workout.map        # an accessibility identifier that shows it's up (Lens waits up to 25 s)
    wait: 3                   # seconds after ready (default 1)
    still: 10                 # then up to this long for the screen to stop moving (default 10; 0 = don't wait)
    files: ["ios/FitnessApp/Features/Workout/**"]    # `lens run --changed` re-checks this scene when these change
    looks: [light]            # only these looks (default all)
    screens: [closed]         # only these screens (default device.default_screens)
    url: myapp://workout/42   # a deep link opened after launch
    env: {MOCK_SERVER: "1"}   # environment variables for the app
    steps:                    # after launch: for screens without a launch argument
      - {tap: settings.button}          # by accessibility identifier
      - {tap_label: "Privacy"}          # by label
      - {swipe: [200, 600, 200, 200]}   # points
      - {type: "hello"}
      - {wait_for: privacy.screen}
      - {sleep: 1.5}
    ignore:                   # regions (points) where findings don't count
      - {x: 0, y: 0, w: 466, h: 40, why: "the status bar"}
    rules: {touch.target: off}   # this scene's own rule settings
    note: what this scene is for

rule_paths: [lens/rules]      # the project's own rules (files or folders of .py)
rules:                        # per rule: off | on | error | warn | info | {severity, enabled, <options>}
  layout.near-miss: off
  text.contrast: {min_ratio: 4.5, min_ratio_large: 3.0}
ignore:                       # findings to leave out, matched on any of scene, look, rule, contains, inside
  - {rule: text.unexposed, inside: workout.map, why: "the map's own place names"}
fail_on: error                # the lowest severity that fails a run (exit 1)
out: .lens/runs               # where runs go (default .lens/runs; add .lens/ to .gitignore)
```

## Notes

- **Device Hub.** A screen with `fold` or `rotate` is reached by pressing Xcode's Device Hub buttons through the
  Accessibility API; Lens counts its quarter turns and returns the device to rest (closed, upright) after the run.
  macOS must trust the app that runs Lens (Terminal, or Claude Code's versioned binary) in Privacy & Security →
  Accessibility, the Mac must be unlocked, and Device Hub open. `lens device status` checks all three; when it isn't allowed, Lens explains why it
  needs Accessibility (a notification and a line in the terminal), opens the pane and shows the app to switch on in
  Finder, at most once every ten minutes and never with `CI` or `LENS_NO_OPEN=1` set; `lens device grant` does it on demand; `lens device press "Rotate Right"` presses a button by hand. A run that doesn't visit such a screen
  doesn't need any of it.

- **Launch arguments.** `-key value` lands in the app's `UserDefaults` for that launch, so any key the app reads with
  `UserDefaults.standard.bool/string/integer(forKey:)` (or `@AppStorage`) can be set. `lens discover` lists them.
- **Stillness.** After `ready` and `wait`, Lens shoots until two shots in a row differ in under 0.3 % of their pixels,
  so a falling confetti or a fade isn't judged mid-air. If the screen never stops (a looping animation), the run
  logs "still moving after N s" and judges the last shot; the scene's `meta.json` records how much was moving. Hold
  such a moment still with the app's own argument if it has one.
- **Status bar.** Lens sets 9:41, full bars and battery, so shots compare; the clock isn't counted as unexposed text.
