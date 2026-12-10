import pytest

from lens import config as C
from lens.errors import ConfigError

BASE = """
app: {bundle: com.example.app}
device: {simulator: iPhone 17}
scenes:
  home: {args: [-openTab, home], ready: home.screen, steps: [{tap: settings}, {sleep: 1}], env: {UITEST: "1"}}
"""


def write(tmp_path, text):
    p = tmp_path / "lens.yml"
    p.write_text(text)
    return p


def test_loads_defaults(tmp_path):
    cfg = C.load(write(tmp_path, BASE))
    s = cfg.scenes["home"]
    assert s.ready == "home.screen" and s.steps == [{"tap": "settings"}, {"sleep": 1}] and s.env == {"UITEST": "1"}
    assert list(cfg.looks) == ["light"] and cfg.fail_on == "error" and cfg.device.screens == ["main"]


@pytest.mark.parametrize("bad, says", [
    (BASE.replace("ready:", "raedy:"), "unknown key"),
    (BASE + "fail_on: sometimes\n", "fail_on"),
    (BASE.replace("{tap: settings}", "{click: settings}"), "isn't a step"),
    (BASE.replace("app: {bundle: com.example.app}", "app: {}"), "bundle"),
    (BASE + "device: {simulator: x, screens: [a], enter: {b: echo}}\n", "isn't one of device.screens"),
])
def test_explains_mistakes(tmp_path, bad, says):
    with pytest.raises(ConfigError) as e:
        C.load(write(tmp_path, bad))
    assert says in e.value.message


def test_rule_settings(tmp_path):
    cfg = C.load(write(tmp_path, BASE + "rules: {touch.target: off, text.contrast: {severity: warn, min_ratio: 3}}\n"))
    from lens import rules as R
    R.load_builtins()
    assert R.settings("touch.target", cfg.rules)[0] is False
    on, sev, opts = R.settings("text.contrast", cfg.rules)
    assert on and sev == "warn" and opts["min_ratio"] == 3
