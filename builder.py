"""mrd-cln EXE derleyici (Nuitka).

    python builder.py            # testleri calistirir, gecerse derler
    python builder.py --no-test  # testsiz derle (onerilmez)
    python builder.py --no-venv  # .venv yerine o anki Python'u kullan
"""
import os
import subprocess
import sys

DIST_DIR = "derlenmis_program"
MAIN_FILE = "main.py"


def run(cmd):
    """Komutu canli ciktiyla calistirir (shell kullanmaz)."""
    print("> " + " ".join(cmd))
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8", errors="replace")
    for line in proc.stdout:
        print(line, end="")
    return proc.wait()


def _reexec_in_venv():
    """Proje .venv'i varsa derlemeyi onun Python'uyla yapar (global Python'a paket kurmaz)."""
    venv_py = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".venv", "Scripts", "python.exe")
    if os.path.exists(venv_py) and os.path.normcase(os.path.abspath(sys.executable)) != os.path.normcase(venv_py):
        print(f"> .venv kullaniliyor: {venv_py}")
        sys.exit(subprocess.call([venv_py, os.path.abspath(__file__)] + sys.argv[1:]))


def build(skip_tests=False):
    print("🚀 mrd-cln Builder")

    print("\n[1/4] Bağımlılıklar kuruluyor...")
    run([sys.executable, "-m", "pip", "install", "-r", "requirements.txt", "nuitka"])

    if "WindowsApps" in sys.executable:
        print("\nUYARI: Microsoft Store Python'u Nuitka'da 'Access Denied' verebilir; python.org sürümünü kullanın.\n")

    if not skip_tests:
        print("\n[2/4] Güvenlik testleri çalışıyor (sistem bütünlüğü en son denetlenir)...")
        if run([sys.executable, "-m", "pytest", "-q"]) != 0:
            print("\n❌ Testler başarısız, derleme iptal edildi.")
            return 1

    print("\n[3/4] Win11Debloat birebir kopya doğrulaması...")
    if run([sys.executable, os.path.join("tools", "vendor_manifest.py"), "check"]) != 0:
        print("\n❌ vendor/Win11Debloat upstream ile birebir değil.")
        return 1

    print("\n[4/4] Nuitka derlemesi...")
    cmd = [
        sys.executable, "-m", "nuitka", "--onefile",
        "--windows-console-mode=disable", "--enable-plugin=tk-inter", "--follow-imports",
        "--windows-uac-admin",
        "--include-package=mrdcln",
        "--include-data-dir=vendor=vendor",
        "--include-data-dir=appicon=appicon",
        f"--output-dir={DIST_DIR}", "--remove-output", "--assume-yes-for-downloads",
    ]
    icon = os.path.join("appicon", "favicon.ico")
    if os.path.exists(icon):
        cmd.append(f"--windows-icon-from-ico={icon}")
    cmd.append(MAIN_FILE)
    if run(cmd) != 0:
        print("\n❌ Derleme başarısız.")
        return 1
    print(f"\n✅ Derlendi: {DIST_DIR}{os.sep}main.exe")
    return 0


if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    if "--no-venv" not in sys.argv:
        _reexec_in_venv()
    sys.exit(build(skip_tests="--no-test" in sys.argv))
