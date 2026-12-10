# lens discover

Finds how an app can be opened at each screen, to draft `lens.yml`'s scenes. It never writes `lens.yml` itself:
`-o lens.draft.yml` writes a draft to review.

```sh
lens discover ios                      # scan the source
lens discover ios --probe              # …and launch each drafted scene to pick its `ready` identifier
lens discover ios --trace              # …and run the app with a tracer that logs every settings key it reads
lens discover --app path/to/App.app    # no source: what the built app gives away
```

## From source

| Where a key hides | Example | How it's found |
|---|---|---|
| A plain read | `UserDefaults.standard.bool(forKey: "openMap")` | the read itself |
| A value turned into an enum | `.string(forKey: "openTab").flatMap(AppTab.init)` | the enum's cases become its values (the enum in the same file wins when several share a name) |
| Through a helper function | `scenario(defaults.string(forKey: "fakeHealth"))` | the helper's body: an enum, or `== "literal"` |
| A variable used further down | `let t = d.string(forKey: "theme")` … `switch t { case "noir": … }` | the next 40 lines: `switch`, `== "…"`, `Enum(rawValue: t)` |
| A constant | `forKey: Keys.mode`, `LaunchKey.mode.rawValue` | `static let mode = "chartMode"`, an enum's case |
| A property wrapper | `@AppStorage("parallax.strength")` | the wrapper (a launch argument sets it too) |
| An environment variable | `ProcessInfo.processInfo.environment["MOCK"]`, `getenv("MOCK")` | listed as `env`; scenes pass them with `env:` |
| Objective-C | `[defaults boolForKey:@"openMap"]` | the selector |
| An argument flag | `arguments.contains("-uiTesting")` | listed as `flag` |

Values and combinations also come from where people already launch the app: UI tests' `launchArguments` (each list
is a combination known to work, and a bool opener that needs a parent gets it from there, as `-openWorkoutMap YES`
with `-openDetail workout`), doc comments and docs (`` `-detailScrollY 700` ``), scripts.

Keys are sorted by role from their names: **opens** (open…, show…, tab…, start…) become scenes; **data** (fake…,
mock…, demo…, reset…) are offered for `app.base_args`; the rest are listed.

## `--trace`: at runtime

Some keys no scan can read: built at runtime (`"open\(name)"`), in a binary-only framework, or behind a wrapper the
scan doesn't know. `--trace` compiles `lens-trace.dylib` (`src/lens/device/trace.m`) for the simulator and launches
the app with it (`DYLD_INSERT_LIBRARIES`), once plain and once per drafted scene. It swaps in logging versions of
`NSUserDefaults`' getters (`objectForKey:`, `boolForKey:`, `stringForKey:` …), `-[NSProcessInfo arguments]` and
`getenv`, and writes each key with whether the app's own code read it and the function that did (demangled), to
`tmp/lens-trace.tsv` in the app's container. Apple's frameworks' own switches are left out.

On fitness-app it found 33 keys the scan missed, among them `@AppStorage` settings (`parallax.strength`,
`slosh.intensity`, `sleepBuddy`), stores (`noirTheme`, `sidebarPages`) and the hot-reload tool's variables.

It sees only what the visited screens read: a key read on a screen the trace never opens stays unseen. Use it with
the scan, not instead of it. An app with the hardened runtime or library validation refuses the library (Lens says
so); simulator builds from Xcode don't.

## From a binary only

`--app App.app` reads the Info.plist's URL schemes and the executable's strings. Swift keeps strings of 15 bytes or
less inside the instructions, so short keys (`openTab`) don't appear; `--trace` (which needs only the installed app)
finds them.

## `--probe`

Launches each drafted scene, reads its element tree, and picks as `ready` the identifier only that scene shows
(preferring names ending in `.screen`, `.detail`, `.view`, `.page`). Drafts that show the same tree as another are
marked "looks the same as …" (the key probably needs another scene's arguments with it).
