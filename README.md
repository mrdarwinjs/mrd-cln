# mrd cleaner

Windows 10/11 için yazdığım küçük bir temizlik ve hızlandırma aracı. Geçici dosyaları siliyor, sisteme bakıp ne yapılabileceğini öneriyor, içinde de [Win11Debloat](https://github.com/Raphire/Win11Debloat) var. En çok dikkat ettiğim şey sistem dosyalarına dokunmaması oldu, o yüzden test tarafı biraz kalabalık.

Şu anki sürüm: **0.9.2** (rc)

## Neler yapıyor

- Temp klasörleri, çökme dökümleri, hata raporları ve önbellekleri temizliyor. Windows, Program Files ve kullanıcı dosyaları hiçbir zaman silinmiyor.
- RAM, disk, başlangıç uygulamaları, güç planı ve arka plan servislerine bakıp öneri çıkarıyor. Güvenli olanları tek tuşla uygulayabiliyorsunuz.
- Otomatik hızlandırma var (Ayarlar'dan açılıyor). Bilgisayarda CCleaner, Razer Cortex gibi başka bir optimizasyon programı varsa çalışmıyor, ikisi birbirini bozmasın diye.
- Win11Debloat'un 98 ayarı ve 162 uygulaması Türkçe arayüzle geliyor. İsteyen orijinal Win11Debloat penceresini de açabilir.
- Sisteme bir şey yapmadan önce geri yükleme noktası alıyor, alamazsa hiç başlamıyor. Simülasyon modunda neyin değişeceğini önceden görebilirsiniz.
- Onarım sekmesinde SFC, DISM ve sistem geri yükleme var.
- winget ile kurulu uygulamaları güncelleyebiliyor.
- 5 tema var, seçtiğiniz tema hatırlanıyor.

## Kurulum

Python 3.12 veya üstü lazım (ben 3.15 ile deniyorum). Debloat ve Onarım için yönetici yetkisi, güncellemeler için winget gerekiyor.

```bash
git clone https://github.com/mrdarwinjs/mrd-cln.git
cd mrd-cln
pip install -r requirements.txt
python main.py              # arayüz
python main.py --cli        # komut satırı
python main.py --dry-run    # simülasyon, hiçbir şey değişmez
```

Kurcalamak istemeyen `Windows\run_mrd_cln.bat` dosyasını çalıştırabilir. EXE sürümünde `main.exe --cli` kendi konsolunu açıyor.

## Dallar

- `stable`: denenmiş ve sorunsuz çalışan sürüm. Kullanmak için bunu indirin.
- `rc`: üzerinde çalıştığım sıradaki sürüm. Yeni şeyler önce buraya geliyor, arada bir şey bozuk olabilir.

## Testler

```bash
python -m pytest -v
```

Testler gerçek sisteme dokunmuyor: süreç başlatma, dosya silme ve kayıt defterine yazma test sırasında engelli. En son çalışan test, testlerden önce ve sonra sistemin bir görüntüsünü alıp karşılaştırıyor. Kritik Windows dosyalarının SHA-256 özetlerine, yaklaşık 230 kayıt defteri değerine, güç planına ve gerçek `%TEMP%` içine bırakılan bir kanarya dosyasına bakıyor. Bir şey değiştiyse test kırılıyor. Ayrıntılar [doc.md](doc.md) dosyasında.

## EXE derleme

```bash
python builder.py
```

Derlemeden önce bütün testleri çalıştırıyor, biri bile geçmezse derlemiyor. Proje klasöründe `.venv` varsa onu kullanıyor, istemiyorsanız `--no-venv` verin.

## Lisans

GNU GPL v3.0, bkz. [LICENSE](LICENSE). Program olduğu gibi veriliyor, herhangi bir garantisi yok.

Win11Debloat Raphire'ın projesi ve MIT lisanslı ([vendor/Win11Debloat/LICENSE](vendor/Win11Debloat/LICENSE)). `vendor/Win11Debloat` altında hiç değiştirilmeden duruyor.
