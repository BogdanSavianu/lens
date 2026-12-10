"""Discovery on a small app written the ways keys hide in real code."""
from lens import discover as D

SOURCES = {
    "App/Launch.swift": '''
enum Route: String { case home, settings
    case profile = "me" }
enum Scenario: String { case day, empty }
struct Keys { static let mode = "chartMode" }
struct Launch {
    /// `-openRoute settings` opens there.
    let route = UserDefaults.standard.string(forKey: "openRoute").flatMap(Route.init)
    let scenario = pick(UserDefaults.standard.string(forKey: "fakeData"))
    let mode = UserDefaults.standard.string(forKey: Keys.mode)
    let flag = ProcessInfo.processInfo.arguments.contains("-uiTesting")
    let env = ProcessInfo.processInfo.environment["MOCK_SERVER"]
    static func pick(_ s: String?) -> Scenario? { s.flatMap(Scenario.init) }
    func later() {
        let theme = UserDefaults.standard.string(forKey: "theme")
        switch theme {
        case "noir": break
        case "paper": break
        default: break
        }
    }
}
struct V { @AppStorage("parallax.strength") var strength: Double = 1 }
''',
    "AppUITests/FlowTests.swift": '''
func testSettings() { app.launchArguments += ["-openRoute", "settings", "-openSheet", "YES"] }
''',
    "README.md": "Run with `-chartMode week` to see the week.",
}


def make(tmp_path):
    for rel, text in SOURCES.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    return D.scan_source(tmp_path)


def test_finds_keys_however_they_are_written(tmp_path):
    found = make(tmp_path)
    k = {x.name: x for x in found["keys"]}
    assert k["openRoute"].values == ["home", "settings", "me"] and k["openRoute"].role == "opens"
    assert k["fakeData"].values == ["day", "empty"]            # through a helper function
    assert "chartMode" in k and k["chartMode"].examples == ["week"]   # a constant; its value from the README
    assert k["uiTesting"].kind == "flag"
    assert k["MOCK_SERVER"].kind == "env"
    assert k["theme"].values == ["noir", "paper"]             # a variable switched on further down
    assert k["parallax.strength"].kind == "double"            # @AppStorage
    assert "-openSheet" in found["combos"][0]["args"]          # a UI test's working combination


def test_drafts_scenes(tmp_path):
    found = make(tmp_path)
    scenes, _ = D.draft_scenes(found)
    assert scenes["route-settings"]["args"] == ["-openRoute", "settings"]
    assert "route-me" in scenes


def test_pick_ready_prefers_the_identifier_only_that_scene_has():
    trees = {"a": {"tab.bar", "home.screen"}, "b": {"tab.bar", "settings.screen", "settings.row"}}
    assert D.pick_ready(trees, set()) == {"a": "home.screen", "b": "settings.screen"}
