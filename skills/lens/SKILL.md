---
name: lens
description: Check an iOS app's screens on the simulator with Lens (contrast on real pixels, overlap, clipping, truncation, nil on screen, VoiceOver gaps, touch size). Use after changing UI, before saying a screen is done, or when asked to review, audit or "check how it looks".
---

# Lens

Lens captures the app's screens on the simulator from outside the app and judges them with rules. Read the repo's
`lens.yml` for its scenes, and Lens's `AGENTS.md` for the full contract.

1. `lens doctor --json`: tools, simulator, lens.yml, build. Fix what fails first.
2. `lens run --changed --json --summary` after an edit (only the scenes whose `files:` changed), or
   `lens run --scene <name> --json --summary`. Add `--build` when the app must be rebuilt (minutes: say so).
3. On exit 1: `lens report --json --severity error --limit 20`. Open each finding's capture `annotated.png`
   (`<path>/<scene>/annotated.png`) before changing code. `measured` holds the numbers.
4. On exit 2: a scene couldn't be judged (it never appeared, a rule crashed). Treat it as a failure.
5. Fix, re-run the scene, and report what Lens found and what changed, with the numbers.

Never add an `ignore:` or change a fixture's `expect.json` to make a run pass without telling the person why. A
contrast finding on a brand colour may be a design choice: ask. To add a scene, `lens discover <src> --json` lists
the app's launch keys and the UI tests' working combinations.
