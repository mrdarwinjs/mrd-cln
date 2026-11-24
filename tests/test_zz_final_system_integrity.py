"""SON TEST: Testler boyunca sistemde hicbir sey degismedi mi?

conftest.py test oturumu basinda salt okunur bir anlik goruntu aldi.
Bu test, tum diger testlerden SONRA (pytest_collection_modifyitems ile
garanti edilir) ayni goruntuyu yeniden alir ve karsilastirir.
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
    assert before["files"], "Anlık görüntü boş"
    changed = {k: (before["files"][k], after["files"].get(k)) for k in before["files"]
               if before["files"][k] != after["files"].get(k)}
    assert not changed, f"Kritik sistem dosyaları değişti: {changed}"
    hashed = [k for k, v in before["files"].items() if isinstance(v, dict) and "sha256" in v]
    assert len(hashed) >= 3, "SHA-256 ile doğrulanan dosya sayısı yetersiz"


@pytest.mark.skipif(not IS_WINDOWS, reason="Windows")
def test_system_directories_unchanged(request, after):
    assert _before(request)["dirs"] == after["dirs"]


@pytest.mark.skipif(not IS_WINDOWS, reason="Windows")
def test_registry_unchanged(request, after):
    """Win11Debloat'un dokunabilecegi tum kayit defteri degerleri + Run anahtarlari."""
    before = _before(request)["registry"]
    assert len(before) > 100, "Kayıt defteri anlık görüntüsü eksik"
    diff = {k: (before.get(k), after["registry"].get(k)) for k in set(before) | set(after["registry"])
            if before.get(k) != after["registry"].get(k)}
    assert not diff, f"Kayıt defteri değişti: {dict(list(diff.items())[:10])}"


@pytest.mark.skipif(not IS_WINDOWS, reason="Windows")
def test_power_plan_and_scheduled_task_unchanged(request, after):
    before = _before(request)
    assert before["power"] == after["power"]
    assert before["task"] == after["task"]


def test_real_temp_canaries_survived(request):
    """Gercek %TEMP% icindeki 90 gunluk kanarya dosyasi silinmemis olmali."""
    canaries = request.config._mrd_canaries
    assert canaries, "Kanarya dosyası oluşturulamadı"
    missing = [c for c in canaries if not os.path.exists(c)]
    assert not missing, f"Testler GERÇEK geçici dosyaları sildi: {missing}"


def test_vendor_still_byte_identical():
    from mrdcln import debloat
    assert debloat.verify_vendor() == []
