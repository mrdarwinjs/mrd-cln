"""Win11Debloat bridge and verbatim copy verification."""
import json
import re
from pathlib import Path

import pytest

from mrdcln import debloat, paths, regcheck


@pytest.fixture(scope="module")
def bridge():
    return debloat.Win11Debloat()


# ------------------------------------------------------------- verbatim copy
def test_vendor_is_byte_identical_to_upstream():
    diff = debloat.verify_vendor()
    assert diff == [], f"vendor/Win11Debloat differs from upstream: {diff[:10]}"


def test_vendor_manifest_metadata():
    data = json.loads(paths.VENDOR_MANIFEST.read_text(encoding="utf-8"))
    assert data["upstream"] == "https://github.com/Raphire/Win11Debloat.git"
    assert re.fullmatch(r"[0-9a-f]{40}", data["commit"])
    assert len(data["files"]) > 400
    for must in ("Win11Debloat.ps1", "LICENSE", "Config/Features.json", "Config/Apps.json",
                 "Config/Languages/tr-TR/Features.json", "Regfiles/Disable_Telemetry.reg"):
        assert must in data["files"]


def test_mit_license_preserved():
    text = (paths.VENDOR_DIR / "LICENSE").read_text(encoding="utf-8")
    assert "MIT License" in text and "Raphire" in text


def test_gitattributes_keeps_vendor_binary_exact():
    text = (paths.APP_DIR / ".gitattributes").read_text(encoding="utf-8")
    assert "vendor/** -text" in text


# ------------------------------------------------------------------ loading
def test_loads_features_apps_english(bridge):
    assert len(bridge.features) > 80
    assert len(bridge.apps) > 100
    assert bridge.features["DisableTelemetry"].label.startswith("Disable telemetry")
    assert dict(bridge.categories)["System"] == "System"
    assert bridge.version != "?"


def test_every_offered_feature_is_a_real_switch(bridge):
    for fid in bridge.features:
        assert fid in bridge.switch_params
        assert fid not in debloat.BLOCKED_PARAMS


def test_blocked_params_not_offered(bridge):
    for p in ("ForceRemoveEdge", "Sysprep", "SkipRegistryBackup", "ReplaceStart", "User"):
        assert p not in bridge.features


def test_app_aliases(bridge):
    pc = bridge.apps["Microsoft.PCManager"]
    assert pc.aliases == ("Microsoft.PCManager", "Microsoft.MicrosoftPCManager")


# -------------------------------------------------------------- validation
@pytest.mark.parametrize("bad", ["DisableTelemetry; Remove-Item C:\\", "Sysprep", "ForceRemoveEdge",
                                 "SkipRegistryBackup", "NonExisting", "-DisableTelemetry", "CLI"])
def test_rejects_invalid_or_dangerous_features(bridge, bad):
    with pytest.raises(ValueError):
        bridge.build_command([bad])


@pytest.mark.parametrize("bad", ["x,y", "Microsoft.BingNews\" -Sysprep", "", "../../evil", "NotAnApp"])
def test_rejects_invalid_apps(bridge, bad):
    with pytest.raises(ValueError):
        bridge.build_command([], [bad])


def test_group_exclusive(bridge):
    grp = next(g for g in bridge.groups.values() if len(g.options) >= 2 and
               all(f in bridge.features for f, _ in g.options[:2]))
    a, b = grp.options[0][0], grp.options[1][0]
    with pytest.raises(ValueError):
        bridge.build_command([a, b])


def test_empty_selection_rejected(bridge):
    with pytest.raises(ValueError):
        bridge.build_command([])


def test_command_shape(bridge):
    cmd = bridge.build_command(["DisableTelemetry", "DisableBing"], ["Microsoft.BingNews"], log_dir=Path("C:/x"))
    assert cmd[0].lower().endswith("powershell.exe")
    assert "-Silent" in cmd and "-File" in cmd
    assert "-DisableTelemetry" in cmd and "-DisableBing" in cmd
    assert cmd[cmd.index("-Apps") + 1] == "Microsoft.BingNews"
    for forbidden in ("-Sysprep", "-SkipRegistryBackup", "-ForceRemoveEdge", "-User", "-Command"):
        assert forbidden not in cmd


def test_performance_preset_is_reversible_and_not_risky(bridge):
    """Every setting used by automatic speed-up must have an Undo .reg file."""
    feats = json.loads((paths.VENDOR_DIR / "Config" / "Features.json").read_text(encoding="utf-8-sig"))["Features"]
    by_id = {f["FeatureId"]: f for f in feats}
    preset = bridge.performance_preset()
    assert len(preset) >= 8
    for fid in preset:
        assert not bridge.features[fid].risky
        undo = by_id[fid].get("RegistryUndoKey")
        assert undo, f"{fid} is not reversible"
        assert list((paths.VENDOR_DIR / "Regfiles").rglob(undo)), f"{undo} missing"


def test_risky_features_never_in_preset_or_defaults(bridge):
    assert not set(debloat.RISKY_FEATURES) & set(bridge.performance_preset())


# ------------------------------------------------------- run flow
def test_run_dry_run_executes_nothing(bridge, system_guard):
    logs = []
    rc = debloat.run(bridge, ["DisableTelemetry"], dry_run=True, log=logs.append)
    assert rc == 0 and system_guard.commands == []
    assert any("DRY RUN" in m for m in logs)


def test_run_requires_admin(bridge, monkeypatch, system_guard):
    monkeypatch.setattr(debloat.system, "is_admin", lambda: False)
    assert debloat.run(bridge, ["DisableTelemetry"], log=lambda m: None) == 5
    assert system_guard.commands == []


def test_run_aborts_without_restore_point(bridge, monkeypatch, fake_commands, system_guard):
    """If no restore point can be created, Win11Debloat is NEVER run."""
    monkeypatch.setattr(debloat.system, "is_admin", lambda: True)
    fake_commands["powershell"] = ("FAILED System Restore is off", 1)
    logs = []
    rc = debloat.run(bridge, ["DisableTelemetry"], log=logs.append)
    assert rc == 6
    assert len(system_guard.commands) == 1          # only the restore point attempt
    assert "-File" not in system_guard.commands[0]   # Win11Debloat.ps1 was not started


def test_run_full_flow_order(bridge, monkeypatch, fake_commands, system_guard):
    monkeypatch.setattr(debloat.system, "is_admin", lambda: True)
    fake_commands["powershell"] = ("CREATED", 0)
    rc = debloat.run(bridge, ["DisableTelemetry"], log=lambda m: None)
    assert rc == 0
    first, second = system_guard.commands
    assert "Checkpoint-Computer" in " ".join(first)
    assert "-File" in second and second[second.index("-File") + 1].endswith("Win11Debloat.ps1")
    # the working copy is under the temp LOCALAPPDATA, byte-identical
    script = Path(second[second.index("-File") + 1])
    assert script.read_bytes() == (paths.VENDOR_DIR / "Win11Debloat.ps1").read_bytes()


def test_restore_point_description_sanitized(monkeypatch, fake_commands, system_guard):
    fake_commands["powershell"] = ("CREATED", 0)
    debloat.create_restore_point("x'; Remove-Item C:\\ -Recurse; '", log=lambda m: None)
    script = system_guard.commands[0][-1]
    line = next(l for l in script.splitlines() if "Checkpoint-Computer" in l)
    m = re.fullmatch(r"\s*Checkpoint-Computer -Description '([^';\\]*)' -RestorePointType 'MODIFY_SETTINGS'", line)
    assert m, f"Description can escape the quotes: {line}"


# --------------------------------------------------------------- regcheck
def test_reg_parser_reads_vendor_files():
    vals = regcheck.parse_reg(regcheck.read_reg_file(paths.VENDOR_DIR / "Regfiles" / "Disable_DVR.reg"))
    names = {(v.name, v.kind, v.value) for v in vals}
    assert ("GameDVR_Enabled", "dword", 0) in names


def test_is_applied_logic():
    reg = paths.VENDOR_DIR / "Regfiles" / "Disable_Transparency.reg"
    assert regcheck.is_applied(reg, reader=lambda h, p, n: 0) is True
    assert regcheck.is_applied(reg, reader=lambda h, p, n: 1) is False

    def missing(h, p, n):
        raise FileNotFoundError

    assert regcheck.is_applied(reg, reader=missing) is False


def test_applied_states_uses_feature_reg_files(bridge):
    seen = []

    def fake(path):
        seen.append(path.name)
        return path.name == "Disable_Telemetry.reg"

    states = bridge.applied_states(["DisableTelemetry", "DisableBing", "NoSuchFeature"], checker=fake)
    assert states["DisableTelemetry"] is True
    assert states["DisableBing"] in (False, None)
    assert "NoSuchFeature" not in states
    assert all(n.endswith(".reg") for n in seen)
