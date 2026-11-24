# mrd cleaner — Teknik Dokümantasyon

> Sürüm 0.9.0 · Python 3.12+ · Windows 10/11 · GPL-3.0
> Win11Debloat entegrasyonu: [Raphire/Win11Debloat](https://github.com/Raphire/Win11Debloat) (MIT)

Bu belge projenin **nasıl çalıştığını**, **sistem dosyalarını nasıl koruduğunu** ve **nasıl test edildiğini** anlatır. Kullanıcı tanıtımı için [README.md](README.md) dosyasına bakın.

---

## 1. Genel bakış

mrd cleaner beş işi tek arayüzde toplar:

| Sekme | Ne yapar | Sisteme etkisi |
|---|---|---|
| **Temizlik** | Geçici dosyaları tarar ve siler | Yalnızca beyaz listedeki geçici klasörler |
| **Hızlandır** | Sistemi analiz eder, öneri sunar, tek tıkla uygular | Öneriye göre (aşağıda) |
| **Debloat** | Win11Debloat'un tüm ayarları ve uygulama kaldırma | Kayıt defteri + uygulamalar (yedekli) |
| **Onarım** | SFC, DISM, geri yükleme noktası | Windows'un kendi onarım araçları |
| **Güncellemeler** | `winget upgrade` | Uygulama güncellemeleri |
| **Ayarlar** | Otomatik hızlandırma, simülasyon modu, güvenlik tercihleri | — |

Çalıştırma modları:

```bash
python main.py             # grafik arayüz (varsayılan)
python main.py --cli       # komut satırı menüsü
python main.py --auto      # arayüzsüz otomatik hızlandırma (Görev Zamanlayıcı bunu çağırır)
python main.py --dry-run   # simülasyon: hiçbir dosya silinmez, hiçbir ayar değişmez
```

---

## 2. Klasör yapısı

```
mrd-cln/
├── main.py                     Giriş noktası (--gui / --cli / --auto / --dry-run)
├── builder.py                  Testleri çalıştırır, sonra Nuitka ile EXE derler
├── mrdcln/
│   ├── safety.py               ★ Sistem dosyası koruma katmanı (tüm silmeler buradan geçer)
│   ├── cleaner.py              Geçici dosya temizliği
│   ├── optimizer.py            Sistem analizi, öneriler, otomatik hızlandırma
│   ├── conflicts.py            Çakışan optimizasyon programlarının tespiti
│   ├── debloat.py              Win11Debloat köprüsü (+ geri yükleme noktası)
│   ├── regcheck.py             Win11Debloat .reg dosyalarını salt okunur karşılaştırır
│   ├── maintenance.py          SFC/DISM, winget, Görev Zamanlayıcı
│   ├── settings.py             Kalıcı ayarlar
│   ├── system.py               Tek süreç başlatma noktası (shell yok, stdin boş)
│   ├── paths.py                Uygulama/veri klasörleri
│   ├── gui.py                  customtkinter arayüzü (kenar çubuğu + sayfalar)
│   ├── widgets.py              CanvasList: tek tuvale çizilen, akıcı kayan liste
│   └── glass.py                Windows 11 cam (acrylic) arka planı
├── vendor/
│   ├── Win11Debloat/           Upstream'in BİREBİR kopyası (491 dosya)
│   └── Win11Debloat.manifest.json   Her dosyanın SHA-256 özeti + upstream commit
├── tools/vendor_manifest.py    Manifest yazma/doğrulama
├── tests/                      pytest güvenlik ve işlev testleri
└── .gitattributes              vendor/** için satır sonu dönüşümünü kapatır
```

Kullanıcı verileri `%LOCALAPPDATA%\mrd-cln\` altında tutulur:
`settings.json`, `logs\`, `Win11Debloat\` (çalışma kopyası).

---

## 3. Sistem dosyası koruması (`mrdcln/safety.py`)

Uygulamadaki **her dosya silme** işlemi bu modülden geçer. Statik test (`tests/test_static_safety.py`) başka bir modülde `os.remove`, `shutil.rmtree` vb. çağrısı bulursa test başarısız olur.

### 3.1 Kurallar

1. **Beyaz liste.** Yalnızca açıkça tanımlı temizlik köklerinin (*içindeki*) öğeler silinebilir. Kökün kendisi asla silinmez.
2. **Kara liste (hard-protected).** Aşağıdakilerin içindeki hiçbir şey, beyaz listede olsa bile silinemez:
   - `Windows\System32`, `SysWOW64`, `WinSxS`, `servicing`, `Boot`, `Fonts`, `Installer`, `assembly`, `Microsoft.NET`, `SystemApps`, `INF`, `SoftwareDistribution`, `Prefetch` ve diğer kritik Windows alt klasörleri
   - `Program Files`, `Program Files (x86)`, `System Volume Information`, `Recovery`, `EFI`
   - Kullanıcı verileri: `Belgeler`, `Masaüstü`, `Resimler`, `Videolar`, `Müzik`, `İndirilenler`, `OneDrive`, `AppData\Roaming`
3. **Kök doğrulama.** Bir temizlik kökü sürücü kökü, `Windows`, `Users`, `%USERPROFILE%`, `%ProgramData%`, `%LOCALAPPDATA%` gibi kritik bir yol olamaz ve kritik bir yolu kapsayamaz. Örneğin `%TEMP%` ortam değişkeni bozulup `C:\Windows\System32`'yi gösterirse temizlik **reddedilir**.
4. **Link/junction takip edilmez.** Gerçek yol (`realpath`) izin verilen kökün dışına çıkıyorsa silme reddedilir. Junction'ın kendisi de silinmez, atlanır.
5. **Yaş sınırı.** Varsayılan olarak son 24 saatte değişen dosyalar silinmez (kullanımda olabilirler).
6. **Kullanımdaki dosyalar** sessizce atlanır.
7. **Kapalı başarısızlık (fail-closed).** Erişilemeyen veya doğrulanamayan her yol "silinemez" kabul edilir.

### 3.2 Temizlik hedefleri (`cleaner.py`)

| Kimlik | Konum | Varsayılan | Yönetici |
|---|---|---|---|
| `user_temp` | `%TEMP%` | ✔ | |
| `windows_temp` | `%SystemRoot%\Temp` | ✔ | ✔ |
| `crash_dumps` | `%LOCALAPPDATA%\CrashDumps` | ✔ | |
| `wer_archive` / `wer_queue` | `%ProgramData%\Microsoft\Windows\WER\...` | ✔ | ✔ |
| `d3d_cache` | `%LOCALAPPDATA%\D3DSCache` | ✔ | |
| `thumb_cache` | `...\Explorer\thumbcache_*.db` | ✔ | |
| `recycle_bin` | Windows API (`SHEmptyRecycleBinW`) | ✘ (onay ister) | |

**Bilerek dokunulmayanlar:** Windows Update önbelleği (devam eden güncellemeyi bozabilir), Prefetch (silmek açılışı yavaşlatır), kayıt defteri "temizliği" (kazancı yok, riski yüksek), tarayıcı verileri.

---

## 4. PC hızlandırma (`mrdcln/optimizer.py`)

### 4.1 Analiz (salt okunur)

`collect_snapshot()` şunları okur, hiçbirini değiştirmez:
RAM kullanımı, sistem diski boş alanı, temizlenebilir dosya boyutu, başlangıç uygulaması sayısı (Run anahtarları + Başlangıç klasörleri), açık kalma süresi, etkin güç planı, pil varlığı, Win11Debloat ayarlarının uygulanıp uygulanmadığı (`regcheck.py` Win11Debloat'un kendi `.reg` dosyalarını kayıt defteriyle karşılaştırır).

### 4.2 Öneriler

`suggest(snapshot)` saf bir fonksiyondur (yan etkisiz, test edilebilir):

| Öneri | Koşul | Eylem | Otomatik? |
|---|---|---|---|
| Gereksiz dosyaları temizle | ≥ 200 MB | Temizlik | ✔ |
| Disk dolmak üzere | Boş alan < %15 | Depolama Algısı'nı açar | ✘ |
| Güç tasarrufu açık | Güç planı = Güç tasarrufu | Dengeli plana geç | ✔ |
| Yüksek performans | Masaüstü (pil yok) + Dengeli | Yüksek performans planı | ✘ |
| Çok fazla başlangıç uygulaması | > 8 | Başlangıç ayarlarını açar | ✘ |
| Yeniden başlatın | Açık kalma > 72 saat | Bilgi | ✘ |
| Bellek kullanımı yüksek | RAM ≥ %85 | Görev Yöneticisi | ✘ |
| Arka plan yükünü azalt | Performans ön ayarından uygulanmamış var | Win11Debloat | ✔ |
| Görsel efektleri azalt | RAM ≤ 8 GB + efektler açık | Win11Debloat | ✘ |

**Performans ön ayarı** (`debloat.PERFORMANCE_PRESET`): Telemetri, öneriler, Bing araması, kilit ekranı ipuçları, Edge reklamları, Copilot, Recall, Click to Do, AI servis otomatik başlatma, başlangıç gecikmesi, oyun kaydı (DVR), Teslim İyileştirme. Test, bu listedeki **her** ayarın Win11Debloat'ta bir geri alma (`Undo`) `.reg` dosyası olduğunu doğrular. Geri alınamayan ayarlar (örn. `DisableWidgets`, `DisableStoreSearchSuggestions`) bu yüzden listeye alınmadı.

### 4.3 Otomatik hızlandırma

Ayarlar → **Otomatik PC hızlandırma** açıldığında:

1. **Çakışma denetimi** (aşağıda). Çakışan program varsa anahtar **açılmaz**, uyarı gösterilir.
2. Uygulama her açıldığında (veya Görev Zamanlayıcı görevi oturum açılışında `--auto` ile) çalışır:
   - Çakışma tekrar denetlenir; varsa **hiçbir şey yapılmaz** ve otomatik mod kapatılır.
   - Son çalışmadan beri seçilen aralık (varsayılan 24 saat) geçmediyse çalışmaz.
   - Yalnızca `auto_safe` öneriler uygulanır.
   - Yönetici değilse yalnızca kullanıcı düzeyinde temizlik yapılır.
   - Win11Debloat adımından önce geri yükleme noktası oluşturulur.
3. Görev Zamanlayıcı görevi: `mrd-cln\AutoOptimize`, oturum açılışından 5 dk sonra, en yüksek yetkiyle. Ayarlar'dan açılıp kapatılır.

---

## 5. Çakışan programlar (`mrdcln/conflicts.py`)

İki optimizasyon aracı aynı ayarları (güç planı, servisler, kayıt defteri) birbirinin üzerine yazar. Bu yüzden şu programlardan biri **kurulu** (Programlar ve Özellikler) veya **çalışıyor** (`tasklist`) ise otomatik hızlandırmaya izin verilmez:

CCleaner · IObit Advanced SystemCare · Wise Care 365 · Wise Game Booster · Razer Cortex · Glary Utilities · AVG TuneUp · Avast Cleanup · Ashampoo WinOptimizer · Auslogics BoostSpeed · Iolo System Mechanic · Advanced System Optimizer · Norton Utilities · Smart Game Booster · Microsoft PC Manager · Process Lasso · BleachBit · O&O ShutUp10 · Optimizer (hellzerg)

Manuel işlemlerde (tek öneri uygulama, Debloat) çakışma varsa onay penceresinde **uyarı** gösterilir; karar kullanıcıya bırakılır. Listeye program eklemek için `KNOWN_OPTIMIZERS` demetine bir `KnownOptimizer` ekleyin.

---

## 6. Win11Debloat entegrasyonu (`mrdcln/debloat.py`)

### 6.1 Birebir kopya

`vendor/Win11Debloat/` upstream deposunun (`3d8feef…`, sürüm 2026.10.30) **değiştirilmemiş** kopyasıdır: PowerShell betikleri, 13 dildeki çeviriler, `Regfiles` (+ `Undo`), WPF arayüz şemaları, Pester testleri, MIT lisansı.

- `vendor/Win11Debloat.manifest.json` her dosyanın SHA-256 özetini tutar.
- `.gitattributes` (`vendor/** -text`) Git'in satır sonlarını değiştirmesini engeller.
- Hem normal test hem son bütünlük testi kopyanın birebir olduğunu doğrular.

**Güncelleme:**

```bash
git clone --depth 1 https://github.com/Raphire/Win11Debloat.git /tmp/w11d
rm -rf vendor/Win11Debloat && cp -r /tmp/w11d vendor/Win11Debloat && rm -rf vendor/Win11Debloat/.git
python tools/vendor_manifest.py write <commit-sha>
python -m pytest
```

### 6.2 Nasıl çalıştırılır

1. Arayüz özellikleri `Config/Features.json`, kategoriler, karşılıklı dışlayan seçenek grupları (`UiGroups`) ve Türkçe etiketler (`Config/Languages/tr-TR/*.json`) okunarak oluşturulur.
2. Seçimler doğrulanır: yalnızca `Win11Debloat.ps1` `param()` bloğundaki gerçek `[switch]` parametreleri kabul edilir, uygulama kimlikleri `Apps.json`'da olmalıdır, aynı gruptan iki seçenek seçilemez.
3. **Asla gönderilmeyen parametreler:** `-ForceRemoveEdge`, `-Sysprep`, `-User`, `-SkipRegistryBackup`, `-ReplaceStart*`, `-Config`, `-AppRemovalTarget`.
4. Yönetici yetkisi denetlenir.
5. **Geri yükleme noktası mrd-cln tarafından ÖNCE oluşturulur.** Win11Debloat sessiz modda nokta oluşturamazsa devam eder; mrd-cln ise oluşturamazsa **durur** (çıkış kodu 6). Son 24 saatte oluşturulmuş bir nokta varsa o kabul edilir (Windows sınırı).
6. Betik `%LOCALAPPDATA%\mrd-cln\Win11Debloat\` çalışma kopyasından `powershell.exe -File Win11Debloat.ps1 -Silent -LogPath … -<Ayarlar> [-RemoveApps -Apps …]` olarak çalıştırılır. stdin boş bağlanır: beklenmedik bir soru çıkarsa cevap "hayır" olur, işlem kilitlenmez.
7. Win11Debloat kendi kayıt defteri yedeğini alır (`%LOCALAPPDATA%\Win11Debloat\Backups`). Geri almak için **Orijinal Win11Debloat arayüzü → Yedekten geri yükle** kullanılır.

**Riskli olarak işaretlenen ayarlar** (⚠, otomatik modda asla kullanılmaz): BitLocker otomatik şifreleme, sürücü güncellemeleri, Cihazımı Bul, Depolama Algısı, tüm kullanıcıların Başlat menüsü, Modern Standby ağı, Sandbox/WSL kurulumu.

---

## 7. Testler

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m pytest -v
```

### 7.1 Test güvenlik ağı (`tests/conftest.py`)

Testler **gerçek sisteme hiçbir şey yapamaz**:

| Koruma | Nasıl |
|---|---|
| Süreç başlatma | `mrdcln.system._popen` ve `os.startfile` engellenir; ihtiyaç duyan testler sahte komut çalıştırıcı kullanır |
| Dosya silme | `os.remove/unlink/rmdir`, `shutil.rmtree` pytest geçici klasörü dışında engellenir |
| Kayıt defteri | `winreg.SetValue*/CreateKey*/DeleteKey*/DeleteValue` engellenir |
| Geri Dönüşüm Kutusu | Boşaltma engellenir |
| Kullanıcı verisi | `%LOCALAPPDATA%` geçici klasöre yönlendirilir |

Engellenen her girişim kaydedilir ve testi başarısız yapar. `tests/test_guard.py` bu engellemelerin gerçekten çalıştığını doğrular.

### 7.2 Son test: sistem bütünlüğü

Oturum başında **salt okunur** bir anlık görüntü alınır; `tests/test_zz_final_system_integrity.py` (`@pytest.mark.final`) **her zaman en son** çalışır ve karşılaştırır:

- 13 kritik Windows dosyası (boyut + değiştirilme zamanı; `ntdll.dll`, `kernel32.dll`, `cmd.exe`, `hosts` için SHA-256)
- `System32\drivers`, `WindowsPowerShell`, `Fonts` klasörlerindeki dosya sayısı
- Win11Debloat'un değiştirebileceği **tüm** kayıt defteri değerleri (~230 değer) + HKCU/HKLM `Run` anahtarları
- Etkin güç planı ve `mrd-cln\AutoOptimize` görevinin varlığı
- Gerçek `%TEMP%` içine bırakılan 90 günlük **kanarya dosyası** (gerçek bir temizlik çalışsaydı silinirdi)
- `vendor/Win11Debloat` birebirliği

Tek bir fark bile testi başarısız yapar. Not: `System32\config\SYSTEM` ve `SOFTWARE` kayıt defteri dosyaları yönetici olmadan okunamaz; standart kullanıcıyla çalışırken bunlar yalnızca "erişilemez" olarak karşılaştırılır.

### 7.3 Test dosyaları

| Dosya | Kapsam |
|---|---|
| `test_safety.py` | Gerçek sistem yolları silinemez, `..` kaçışı, junction/symlink kaçışı, ele geçirilmiş ortam değişkenleri, yaş sınırı, simülasyon |
| `test_cleaner.py` | Gerçek temizlik akışı, `%TEMP%=System32` saldırısı, desenli hedefler |
| `test_debloat.py` | Birebir kopya, MIT lisansı, parametre enjeksiyonu, engelli parametreler, geri yükleme noktası olmadan durma, komut sırası |
| `test_optimizer.py` | Öneri kuralları, çakışma tespiti (yanlış pozitif yok), otomatik modun engellenmesi, aralık, yönetici olmayan mod, ayarlar |
| `test_static_safety.py` | Kaynak kodda `shell=True`, `bcdedit`, `takeown`, `reg delete`, `vssadmin`, `Remove-Item`… yok; silme sadece `safety.py`'de |
| `test_gui.py` | Tüm sekmeler/temalar, gerçek tıklama olaylarıyla liste etkileşimi, radyo grubu dışlaması, uygulama arama, kategoriye kaydırma, çakışmada otomatik anahtarın açılmaması, Türkçe büyük harf |
| `test_guard.py` | Test güvenlik ağının kendisi |
| `test_zz_final_system_integrity.py` | **Son test:** sistem değişmedi |

`builder.py` derlemeden önce tüm testleri ve vendor doğrulamasını çalıştırır; biri bile başarısızsa EXE üretilmez.

---

## 8. Derleme

```bash
python builder.py
```

Nuitka `--onefile` ile `derlenmis_program\main.exe` üretir. `vendor/` ve `appicon/` EXE'ye gömülür, EXE yönetici izni ister (`--windows-uac-admin`). Onefile geçici klasörü program kapanınca silindiği için Win11Debloat `%LOCALAPPDATA%\mrd-cln\Win11Debloat\` altına kopyalanıp oradan çalıştırılır (kopya manifest özetiyle damgalanır).

---

## 9. Arayüz

- **Yerleşim:** Solda gezinme çubuğu (Segoe Fluent simgeleri), sağda sayfa. Sayfalar kaydırma gerektirmeyecek şekilde yerleşir; liste ve log alanları kalan yüksekliği doldurur.
- **Yazı tipi:** Windows 11'in *Segoe UI Variable* ailesi (başlıklar Display, metin Text), loglar *Cascadia Mono*. Yoksa Segoe UI / Consolas kullanılır. Pencere DPI farkındalığıyla açılır (bulanık yazı olmaz).
- **Kaydırma:** customtkinter'in kaydırılabilir çerçevesi her satır için ayrı bir yerel pencere oluşturur; yüzlerce satırda kaydırırken yazılar kayar ve üst üste biner. Bu yüzden tüm uzun listeler (`widgets.CanvasList`) **tek bir tk.Canvas üzerine çizilir**: onay kutusu, radyo, anahtar ve "Uygula" düğmesi tuval öğeleridir. Kaydırma tek bir boyama işlemidir, yazılar her karede keskindir.
- **Cam efekti (`glass.py`):** Windows 11 22H2+ üzerinde, koyu temalarda. Pencere zemini bir anahtar renkle boyanıp saydam yapılır ve DWM acrylic arka planı açılır. Kartların arasındaki boşluklar bulanık cam olur, kartlar **tamamen opak** kalır, böylece yazı kontrastı arka plandan etkilenmez. Tema sayfasından kapatılabilir; açık temada ve eski Windows'ta düz renk kullanılır. Not: renk anahtarı tekniği nedeniyle kartlar arasındaki ince boşluklara yapılan tıklamalar arkadaki pencereye geçer.
- **İş parçacıkları:** Uzun işlemler arka planda çalışır; arayüz güncellemeleri bir kuyruk üzerinden ana iş parçacığında yapılır (Tkinter thread-safe değildir).

---

## 10. Lisans

- mrd cleaner: **GPL-3.0** ([LICENSE](LICENSE))
- Win11Debloat: **MIT**, © Raphire ([vendor/Win11Debloat/LICENSE](vendor/Win11Debloat/LICENSE)). MIT, GPL-3.0 ile uyumludur; telif ve lisans bildirimi korunmuştur.
