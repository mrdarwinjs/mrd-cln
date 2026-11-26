# 📝 mrd cleaner - Yapılacaklar

### ✅ Tamamlandı (v0.9.1)
- [x] Gerçek temizlik motoru (sahte "sleep" yerine), sistem dosyası koruma katmanı
- [x] Win11Debloat entegrasyonu (birebir kopya + Türkçe arayüz)
- [x] PC hızlandırma önerileri ve otomatik hızlandırma (çakışan program denetimiyle)
- [x] Zamanlanmış görev (Görev Zamanlayıcı, oturum açılışı)
- [x] Log yönetimi (`%LOCALAPPDATA%\mrd-cln\logs`)
- [x] Temizlik sonunda silinen toplam boyut raporu
- [x] winget zaman aşımı mekanizması
- [x] Onarım sekmesi (SFC / DISM / geri yükleme noktası)
- [x] Tema seçiminin kaydedilmesi
- [x] Güvenlik test paketi + son test olarak sistem bütünlük denetimi

### 🟡 Sıradakiler
- [ ] Güç planını önceki haline döndüren "Geri al" düğmesi (`previous_power_scheme` zaten kaydediliyor)
- [ ] Debloat sekmesinde zaten uygulanmış ayarları işaretleme (`regcheck.is_applied`)
- [ ] Tarayıcı önbellekleri (tarayıcı kapalıyken)
- [ ] Başlangıç uygulamalarını uygulama içinden yönetme
- [ ] Çok dil desteği (Win11Debloat'un 13 dil dosyası hazır)

### 🔴 Yüksek öncelik
- [ ] Auto-updater (GitHub sürümleri)
- [ ] Win11Debloat upstream güncellemesini otomatik denetleyen araç
- [ ] Win11Debloat'un kendi Pester testlerini CI'da çalıştırma
