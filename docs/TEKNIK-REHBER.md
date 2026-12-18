# VIGIL 1.0 nasıl çalışıyor?

Bir yapılandırma dosyasının değiştiğini ve aynı klasördeki on dosyanın birkaç saniyede yeniden adlandırıldığını düşün. İlk olayda tek bir dosyanın içeriği önemli. İkinci olayda dosyaların hangi sırayla ve ne kadar hızlı değiştiği önemli. VIGIL bunları ayrı izler.

## İlk deneme

Terminalde projenin ana klasörünü aç. İlk komut boş bir deneme klasöründe beş örnek dosya üretir. İkinci komut paneli başlatır.

```sh
python3 vigil.py init --sample
python3 vigil.py run
```

Tarayıcı açılmazsa terminalde görünen yerel adresi aç. Çıkış için **Control+C** kullan. İkinci açılışta yalnızca `python3 vigil.py run` çalıştır. Kullanılan port doluysa `python3 vigil.py run --port 0` boş bir port seçer.

Panelde **Behavior alerts → Run demo** bölümüne gir. Önce **10 saves of one file** seç. Aynı yol tekrar tekrar görüldüğü için davranış alarmı çıkmaz. **10 different files** örneğinde onuncu yol 2,25 saniyede gelir ve MEDIUM eşiği aşılır. **10 writes then renames** seçeneğinde aynı alarm CRITICAL seviyesine yükselir. Bu denemeler bellekte çalışır. Gerçek olay geçmişini değiştirmez.

## Tek dosyayı takip et

1. `monitored/config.json` içindeki 1 değerini 2 yapıp kaydet. Tarama ve ekran yenilemesi için birkaç saniye bekle.
2. **Event log** bölümünde `config.json` ara. `MODIFIED` son taramaya göre içerik değişti demektir. Bu kaydın puanı 10 + 10 = 20.
3. `ALERT` ilk güvenilir kopyadan hesaplanan SHA-256 ile güncel özetin farklı olduğunu gösterir. Puanı 60 + 10 = 70. Dosyanın bir kez düzenlenmesi iki ayrı gözlem üretir.
4. İçeriği ilk hâline getirip kaydet. İlk dosyada satır sonu yoktu. Editör satır sonu eklerse içerik ekranda aynı görünse bile özet farklı çıkar. `VERIFIED` görürsen kaydedilen baytlar başlangıçtaki değerle eşleşmiştir.
5. `python3 vigil.py check` komutu kayıt eklemeden mevcut durumu gösterir. Daha önceki olaylar geçmişte kalır.

`monitored/` klasörünün ilk hâline güvenmek sana bağlı. İlk kayıt sırasında zaten değiştirilmiş bir dosyayı VIGIL kendiliğinden ayırt edemez. Program dosyayı geri yüklemez ve değişikliği yapan kişiyi belirlemez.

## Kodun içinde izle

| Dosya | Okunacak bölüm | Ne öğrenirsin? |
| --- | --- | --- |
| `vigil.py` | `main` | Başlatma, tek seferlik kontrol ve panel komutları |
| `src/integrity.py` | `read_file`, `scan`, `changes` | SHA-256, klasör taraması ve iki tarama arasındaki fark |
| `src/risk.py` | `calculate_risk` | Olay puanına dosya uzantısının etkisi |
| `src/monitor.py` | `tick` | Bir taramanın olaylara ve davranış kurallarına dönüşmesi |
| `src/behavior.py` | `Window.add`, `expire` | Zaman penceresi ve tek alarmın yükseltilmesi |
| `src/storage.py` | `record` | SQLite içinde yeni kayıt oluşturma ve mevcut kaydı güncelleme |
| `src/dashboard.py` | `Dashboard.do_GET` | Panelin yerel HTTP üzerinden veri okuması |

**Neden parçalar hâlinde okuyoruz?** `read_file` her turda en çok 65.536 bayt okur. Her parçayı aynı SHA-256 hesabına ekler. Böylece büyük dosyanın tamamını belleğe almak gerekmez. Yolları, özetleri ve son olayları tuttuğumuz için uygulamanın toplam belleği klasör büyüdükçe artabilir.

**Bir dosyayı iki kez yazarsam ne olur?** Dosya yolu sözlükte anahtardır. Aynı yol ikinci defa geldiğinde zaman bilgisi yenilenir. Süresi dolan eski kayıt çıkarılırken yeni zaman korunur. Dosya sayısı artmaz.

**Zaman neden önemli?** Sistem 10 saniyelik kayan bir pencere kullanır. Örneğin 12. saniyede 2. saniyeden sonra gelen kayıtlar sayılır. Tam 2. saniyedeki kayıt pencerenin dışında kalır. İkişer saniye arayla 18 saniyeye yayılan on farklı dosya değişikliği tek pencerede en fazla beş yol oluşturur.

**Alarm neden çoğalmıyor?** Bir kural eşiği ilk geçtiğinde alarm üretir. Sayı tekrar eşiğin altına inince yeni bir alarm üretmeye hazır olur. On dosyanın hem değiştiği hem de sonrasında uzantılarının değiştiği gözlenirse kaynak yol kümeleri karşılaştırılır. Tam eşleşmede aynı olay anahtarı korunur. SQLite ikinci bir satır açmadan önceliği ve kanıtları günceller. İlk açılış zamanı korunur.

**Bir olayı nasıl değerlendirirsin?** Önce dosya yollarını ve saatleri incele. O sırada bir güncelleme, toplu biçimlendirme ya da kişisel bir düzenleme olup olmadığını kontrol et. Bir yazılım güncellemesi de bu kuralları tetikleyebilir. Yüksek puan, inceleme sırasını belirler.

## Test ve sınırlar

```sh
python3 -m unittest discover -v
```

Özellikle `tests/test_cli.py` içindeki `test_live_escalation_on_disk` testini oku. Program ayrı bir süreçte çalışır. Test geçici klasördeki on dosyayı değiştirir, API'de ilk alarmı bekler, dosya uzantılarını değiştirir ve iki aşamada aynı alarm numarasını okuduğunu doğrular.

Bu sürümde her taramadan sonra yarım saniye beklenir. İki tarama arasında yapılan ve geri alınan bir değişiklik gözden kaçabilir. Çok büyük klasörlerde dosyaların yeniden okunması zaman alır. Otomatik yenileme düğmesi panelin veri okumasını duraklatır. Arka plandaki tarama devam eder.

Önceki sürümün Watchdog ile işletim sisteminden bildirim alan özel modülleri bu bağımsız sürümde yerini düzenli taramaya bıraktı. Eski veritabanlarını yeni klasöre taşıma. Kendi belgelerini, veritabanını ve başlangıç kayıtlarını herkese açık depoya ekleme.
