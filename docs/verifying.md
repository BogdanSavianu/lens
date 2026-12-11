# Verifying the rules

A rule is trusted when it catches what a person calls a flaw and leaves alone what they call fine, on screens it
wasn't tuned on. Matching its own definition isn't enough. On 2026-12-11 a check "proven" on a frame of its own choosing
flagged the view through a glass as a hole. The same day, a person's labels showed that 44 × 44 targets were wrong on
all 20 controls flagged, and that WCAG's 4.5:1 flagged 13 of 30 texts they read easily.

## Who called the flaw

Every fixture's `expect.json` says, per flagged rule, who called its bad case:

```json
"called_by": {"text.contrast": "person: Bogdan's labels 2026-12-11"}
```

- **`person: …`:** the app's owner or a user called it.
- **`standard: …`:** a published standard (WCAG, Apple's HIG) defines it.
- **`lens: …`:** Lens's own definition. Not proof.

`lens prove` counts a rule as proven only on a person's or a standard's call. It lists the rest as "caught only on
Lens's own call" or "no bad case yet". The detector working on its own definition doesn't mean the definition is
right.

## Labels and scores

1. Run Lens on the app, then show a person every task with its picture. They mark each one real, not a flaw, or
   unsure, with a note where Lens is wrong. fitness-app's page saved them as `{task id: {v, note}}`.
2. Keep the labels: `docs/labels/<app>-<run>.json`.
3. Score the current rules against them:

   ```sh
   lens score <run> --labels docs/labels/<app>-<run>.json
   ```

   The run's screenshots are judged again with today's rules. For each rule you get:
   - how often it's right when it flags (precision);
   - how many of the real ones it catches (recall);
   - every miss, every wrong flag, and anything flagged that nobody labelled yet.
4. Turn the labels into fixtures: real ones as `flags`, "not a flaw" ones as `not_flags` or `quiet`, with `called_by`.
5. Red-green: run the old rule against the new fixtures. The "not a flaw" ones must fail under it, or they don't test
   the change.

A score on the labels a rule was tuned from shows the fix matches the person's judgement. Whether it holds elsewhere
needs labels from screens it hasn't seen: another run, another app.

## Before writing a rule

- Write down what natural things look like its flaw: the near wall in front of the far side; art lettering; a
  grabber that is meant to be small.
- Reason from the real object or a standard, and add a fixture for each look-alike.
- Get a person to call one real case before calling the rule done.

## Where the rules stand (2026-12-11)

| Rule | Labels (fitness-app, 69 tasks) | Proof |
|---|---|---|
| `text.contrast` | right 94 % when it flags (17 of 18), catches 17 of 17 | person |
| `text.placeholder-dash` | 8 of 8 | person |
| `text.label-not-drawn` | 1 of 1 | person |
| `text.unexposed` | 1 of 1 after the change (4 false ones cleared) | person |
| `touch.target` | nothing flagged (20 false ones cleared) | no bad case yet |
| `text.null` | its 1 flag was the simulator's reading of a slider's position (NaN), not what VoiceOver says: cleared | no bad case yet |
| `motion.edge-jitter` | — | person |
| `motion.settles` | — | Lens's own (a natural slosh) |
| `layout.*`, `text.truncated`, `text.repeated-number` | never flagged | no bad case yet |

These numbers come from the labels the changes were tuned on. The next labels (another app) will say whether they
hold.
