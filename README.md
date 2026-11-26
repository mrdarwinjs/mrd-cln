# 🚀 mrd cleaner (v0.9.1)

Windows 10/11 için temizlik, hızlandırma ve sadeleştirme aracı. **[Win11Debloat](https://github.com/Raphire/Win11Debloat)** tam entegre, sistem dosyalarına dokunmayacak şekilde tasarlandı ve test edildi.

## ✨ Özellikler

- **🧹 Güvenli temizlik:** Geçici dosyalar, çökme dökümleri, hata raporları, önbellekler. Windows, Program Files ve kişisel dosyalarınız korunur.
- **⚡ PC hızlandırma önerileri:** Sisteminizi analiz eder (RAM, disk, başlangıç uygulamaları, güç planı, arka plan servisleri) ve tek tıkla uygulanabilir öneriler sunar.
- **🤖 Otomatik hızlandırma:** Ayarlar'dan açılır. Bilgisayarınızda başka bir optimizasyon programı (CCleaner, Razer Cortex, Advanced SystemCare…) **varsa uyarır ve izin vermez.**
- **🪶 Win11Debloat:** 98 ayar ve 162 uygulama, Türkçe arayüzle. İsterseniz orijinal Win11Debloat penceresini de açabilirsiniz.
- **🛡️ Güvenlik:** Her sistem değişikliğinden önce geri yükleme noktası. Oluşturulamazsa işlem yapılmaz. Simülasyon modu ile önce ne olacağını görün.
- **🔧 Onarım:** SFC, DISM, sistem geri yükleme.
- **📦 Güncellemeler:** winget ile tüm uygulamaları güncelleyin.
- **🎨 5 tema:** Seçiminiz kaydedilir.

## 🚀 Kurulum

Gereksinimler: Python 3.12+ (3.15 ile test edildi) ([python.org](https://www.python.org/downloads/)), yönetici yetkisi (Debloat/Onarım için), winget.

```bash
git clone https://github.com/mrdarwinjs/mrd-cln.git
cd mrd-cln
pip install -r requirements.txt
python main.py              # arayüz
python main.py --cli        # komut satırı (EXE'de: main.exe --cli kendi konsolunu açar)
python main.py --dry-run    # simülasyon: hiçbir şey değişmez
```

veya `Windows\run_mrd_cln.bat`.

## 🧪 Testler

```bash
python -m pytest -v
```

Testler gerçek sisteme dokunamaz (süreç başlatma, silme ve kayıt defteri yazma engellenir). **Son test**, testlerden önce ve sonra alınan sistem anlık görüntüsünü karşılaştırır: kritik Windows dosyaları (SHA-256), ~230 kayıt defteri değeri, güç planı, gerçek `%TEMP%` içindeki kanarya dosyası. Ayrıntılar: [doc.md](doc.md).

## 🏗️ EXE derleme

```bash
python builder.py
```

Önce tüm testleri çalıştırır; geçmezse derlemez. Proje klasöründe `.venv` varsa derleme onunla yapılır (`--no-venv` ile kapatılır).

## 📜 Lisans

Bu proje **GNU General Public License v3.0** ile lisanslanmıştır, bkz. [LICENSE](LICENSE). Yazılım "olduğu gibi" sunulur, garanti verilmez.

Win11Debloat © Raphire, **MIT Lisansı** ([vendor/Win11Debloat/LICENSE](vendor/Win11Debloat/LICENSE)). Değiştirilmeden `vendor/Win11Debloat` altında bulunur.
