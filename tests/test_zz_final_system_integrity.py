"""FINAL TEST: did anything on the system change during the tests?

conftest.py took a read-only snapshot at the start of the test session.
This test runs AFTER all other tests (guaranteed by
pytest_collection_modifyitems), takes the same snapshot again and compares.
"""
import os

import pytest

from conftest import IS_WINDOWS, take_snapshot

pytestmark = pytest.mark.final


@pytest.fixture(scope="module")
def after():
    return take_snapshot()


def _before(request):
    return request.config._mrd_snapshot


def test_runs_last(request):
    items = request.session.items
    assert items[-1].get_closest_marker("final") is not None
    assert all(it.get_closest_marker("final") for it in items[items.index(request.node):])


@pytest.mark.skipif(not IS_WINDOWS, reason="Windows")
def test_critical_system_files_unchanged(request, after):
    before = _before(request)
    assert before["files"], "Snapshot is empty"
    changed = {k: (before["files"][k], after["files"].get(k)) for k in before["files"]
               if before["files"][k] != after["files"].get(k)}
    assert not changed, f"Critical system files changed: {changed}"
    hashed = [k for k, v in before["files"].items() if isinstance(v, dict) and "sha256" in v]
    assert len(hashed) >= 3, "Not enough files verified with SHA-256"


@pytest.mark.skipif(not IS_WINDOWS, reason="Windows")
def test_system_directories_unchanged(request, after):
    assert _before(request)["dirs"] == after["dirs"]


@pytest.mark.skipif(not IS_WINDOWS, reason="Windows")
def test_registry_unchanged(request, after):
    """All registry values Win11Debloat could touch + Run keys."""
    before = _before(request)["registry"]
    assert len(before) > 100, "Registry snapshot is incomplete"
    diff = {k: (before.get(k), after["registry"].get(k)) for k in set(before) | set(after["registry"])
            if before.get(k) != after["registry"].get(k)}
    assert not diff, f"Registry changed: {dict(list(diff.items())[:10])}"


@pytest.mark.skipif(not IS_WINDOWS, reason="Windows")
def test_power_plan_and_scheduled_task_unchanged(request, after):
    before = _before(request)
    assert before["power"] == after["power"]
    assert before["task"] == after["task"]


def test_real_temp_canaries_survived(request):
    """The 90-day-old canary file in the real %TEMP% must not have been deleted."""
    canaries = request.config._mrd_canaries
    assert canaries, "Could not create the canary file"
    missing = [c for c in canaries if not os.path.exists(c)]
    assert not missing, f"Tests deleted REAL temporary files: {missing}"


def test_vendor_still_byte_identical():
    from mrdcln import debloat
    assert debloat.verify_vendor() == []
