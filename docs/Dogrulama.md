# STEP/DIR kaydından komut hareketine

MotionLab, FPGA çıkışında analizörün gördüğü etkin STEP kenarlarını sayar. Sürücünün kenarları kabul edip etmediği, motorun yük altında adım kaçırıp kaçırmadığı veya milin gerçek konumu bu sinyallerden belirlenemez. Bunları sınamak için bağımsız geri besleme gerekir.

<a id="kayit"></a>
## DE10-Lite ile ilk ölçüm

1. Tasarımdaki gerçek pin atamalarını ve analizörün izin verdiği giriş gerilimini kontrol edin. Tek uçlu dijital ölçümde FPGA ve analizör için ortak GND kullanın. X_STEP, X_DIR, Y_STEP ve Y_DIR sinyallerini aynı kayıtta ayrı dijital kanallara bağlayın. Sürücü tarafında farklı gerilim veya diferansiyel bağlantı varsa uygun ölçüm girişini donanım belgelerinden doğrulayın.
2. Analizörün dijital eşiğini ve örnekleme hızını seçin. Her darbenin hem yüksek hem düşük kısmı ve yön değişiminden sonraki ilk kenar ayrı görülebilmeli. Örneğin en kısa seviye 1 µs sürüyorsa 10 MHz yaklaşık 10 örnek verir. Bu yalnızca başlangıç örneğidir. Gerçek sınırı FPGA tasarımınız ve sürücünün veri sayfası belirler.
3. İlk hareketten önce ve son hareketten sonra bir miktar bekleme kaydedin. Bir darbe grubunu yakınlaştırıp etkin kenarı, DIR seviyesini ve yüksek/düşük süreleri inceleyin. Kaydın sıkıştırılmamış aslını da saklayın.
4. Tek bir ortak zaman sütunu ve her satırda seçili kanalların tamamını içeren dijital CSV üretin. Saleae Logic 2 için **Export Raw Data → CSV** ile oluşturulan `digital.csv` dosyasındaki [Time [s] ve kanal adları](https://github.com/saleae/logic2-automation/blob/master/python/tests/assets/cap1/all/digital.csv) örnek alınabilir. `Channel 0` gibi genel adları elle eşleyin.
5. PulseView için CSV dışa aktarımında `header` ve `time` açık, `label=channel`, `dedup` kapalı olsun. Kurulu sürümde seçenek adları değişebilir. İncelenen [libsigrok CSV kodunda](https://github.com/sigrokproject/libsigrok/blob/0bc2487778e660f4d3116729b6f4aee2b1996bb0/src/output/csv.c#L462-L486) yinelenen satırlar atlandığında zaman sayacının artırıldığı satır da atlanıyor. Böyle bir CSV'de bekleme kısalabilir. Zaman birimini ve son zaman eksi ilk zaman değerini analizör ekranıyla kontrol edin. [Birim seçimi](https://github.com/sigrokproject/libsigrok/blob/0bc2487778e660f4d3116729b6f4aee2b1996bb0/src/output/csv.c#L213-L245) örnekleme hızına bağlıdır. Örneğin 12 MHz için zaman nanosaniye cinsindedir.
6. Değişim kaydı kullanıyorsanız özgün zaman damgalarını veya özgün örnek numaralarını koruyun. Satır numarasından süre hesaplamak yalnızca kesintisiz, her örneği içeren tablolarda geçerlidir. Örnek numarası için analizörün kayıt hızını girin. FPGA saat frekansı farklı olabilir.
7. İlk doğrulama için bilinen sayıda eşit aralıklı darbe üretin. Örneğin 400 darbe/mm ayarında, 2 kHz ile gönderilen 800 ileri darbe 2 mm net hareket ve 5 mm/s aralık hızı verir. Ardından 800 ters darbe başlangıca döndürür. Kayıt özeti, ham kenar sayısı ve dışa aktarılan CSV'yi birlikte kontrol edin.

Bir kanalda kaçan kenarlar CSV'den güvenilir biçimde geri kazanılamaz. Örnekleme periyodu 100 ns ve aynı işaretli iki kenarın arası 5 µs ise tek örneklik aralık belirsizliği süre için %2 düzeyindedir. Hızda da yaklaşık aynı oranda belirsizlik beklenir. İvme ve jerk ardışık farkları kullandığı için zaman kuantalamasından daha çok etkilenir.

<a id="hesap"></a>
## Hesap ve zamanlama

Bir eksenin i numaralı geçerli kenarı için tᵢ kayıt başlangıcından itibaren geçen saniye, dᵢ seçilen pozitif DIR seviyesinde +1, diğer seviyede −1 ve S o eksenin darbe/mm değeridir. Aşağıdaki indisler yalnızca aynı eksenin etkin kenarlarını sayar.

| Çıktı | Formül | İlk sonuç |
|---|---|---|
| Konum, mm | pᵢ = p₀ + (d₁ + … + dᵢ) / S | İlk etkin kenar |
| İşaretli hız, mm/s | vᵢ = dᵢ / (S × (tᵢ − tᵢ₋₁)) | İkinci kenar |
| İvme, mm/s² | aᵢ = 2 × (vᵢ − vᵢ₋₁) / (tᵢ − tᵢ₋₂) | Üçüncü kenar |
| Jerk, mm/s³ | jᵢ = 3 × (aᵢ − aᵢ₋₁) / (tᵢ − tᵢ₋₃) | Dördüncü kenar |

Hız iki konum arasındaki işaretli ortalamadır. Yeni adımın yönü ters ise aralığın işareti de değişir. Dururken konum sabit kalır. Yeni kenar gelene kadar yeni hız yazılmaz. Duruş sonrası ilk aralık beklemeyi de kapsar. İvme ve jerk, sırasıyla ikinci ve üçüncü mertebeden bölünmüş farkların 2! ve 3! ile çarpımıdır. Düzensiz zamanlarda da ikinci ve üçüncü dereceli polinomların ilgili en yüksek türevlerini doğru verirler. Bu değerler son kenar geldiğinde hesaplanabilir. O anda ölçülen anlık motor ivmesi gibi yorumlanmamalıdır.

**Eşzamanlılık.** Eşit zaman damgaları birlikte işlenir. Aynı anda X ve Y adım attığında iki eksenin de son konumu aynı kareye gelir. Aynı eksende etkin STEP ile DIR değişimi çakışırsa veya aynı sinyal bir zaman damgasında birden fazla kez değişirse uygulama hata verir. Sürücünün kurulum ve tutma sürelerinin sağlandığını ayrıca kontrol edin.

**CSV.** İlk satır başlangıç seviyesidir. İlk zaman damgası çıkarılır ve `time_s` göreli saniye olarak yazılır. Her veri satırı, sırası ve özgün değerleri korunur. Başlangıçtaki cihaz yorumları ve boş satırlar çıktıya taşınmaz. Aynı adlı bir sütun zaten aynı değerlere sahipse bir kez yazılır. Farklı veya devre dışı kalmış sonuç sütunları `original_` ön ekiyle korunur. Boş türev hücresi o satırda yeni bir sonucun bulunmadığını anlatır.

**Görüntü.** Tarayıcıda Canvas ve Three.js ile gösterilen nokta ve Manim videosu, imleç zamanında veya daha önce gerçekleşen son komut konumunu kullanır. Ara konum uydurulmaz. XYZ görünümünde eş uzunluklu izometrik eksenler vardır. İz kayıt zamanıyla solar. Grafik, her eksenin en son hesaplanmış noktasına kadar çizilir. Bir aralık bitişik aralıkların en büyüğünün sekiz katından uzunsa yalnızca grafikte bağlantı kesilir. Ham değerler korunur. 60 FPS videoda saniyede 60 konum gösterilir. Aynı kareye düşen çok sayıda adım CSV'de ayrı ayrı bulunur. Son konumun görünmesi için kapanış karesi eklenir.

## Açık kaynak incelemesi

| Kaynak | Kodun yaptığı işlem | MotionLab açısından sonucu |
|---|---|---|
| [libsigrokdecode stepper_motor](https://github.com/sigrokproject/libsigrokdecode/blob/71f451443029322d57376214c330b518efd84f88/decoders/stepper_motor/pd.py#L73-L95) | Yükselen kenarda DIR okur. Hız büyüklüğünü örnekleme hızı / örnek farkı / ölçek ile hesaplar. Önceki konumu aralığa yazar. | Aynı periyot ve sayım ilkeleri bağımsız Python koduna uygulandı. İşaretli hız son kenara yazılır. Çözücünün 738 aralığıyla karşılaştırma yapıldı. |
| [DSL Stepper Analyzer](https://github.com/fool-cat/dsl-stepper-analyzer/blob/659a5e18bf3e649ea5ed0e2b9c6c78d21405661b/dsl_stepper_speed.py#L212-L305) | İki kenar arasındaki hızın zamanını aralığın ortasına koyar. Varsayılan olarak ikinci kenardan bir örnek önce DIR okur. Ardışık farklarla ivme ve jerk hesaplar. [HTML grafik ve CSV üretir](https://github.com/fool-cat/dsl-stepper-analyzer/blob/659a5e18bf3e649ea5ed0e2b9c6c78d21405661b/dsl_stepper_speed.py#L1553-L1556). | Tek eksenin hız incelemesi için zaten kullanışlıdır. Burada her eksenin bağımsız zamanları, seçilebilir ölçeği, eşzamanlı uzaysal iz ve video aynı CSV akışında birleşir. Düzensiz aralıkta jerk formülleri farklı sonuç verebilir. |
| [GRBL Output Analyzer](https://github.com/stawel/grbl_output_analyzer/blob/4c457b655db1b2740fb8ef8bcc667ed900710a55/display_plot.py#L39-L87) | İkili girişten X ve Y darbelerini bulur, zamana göre sıralar, yüksek ve düşük örnek sürelerinden mm/dk üretir. Yön değişiminde hızı sıfır kabul eder. | Ortak zaman sırası kullanıldı. Çıktı mm/s ve yön değişiminde de tanımlı aralık ortalamasıdır. |

PulseView, sigrok çözücüsünü çalıştıran arayüzlerden biridir. Çözücü [GPL-2.0 veya sonrası](https://github.com/sigrokproject/libsigrokdecode/blob/71f451443029322d57376214c330b518efd84f88/decoders/stepper_motor/pd.py#L1-L20) koşullarına ve sigrok çalışma ortamına bağlıdır. DSL Stepper Analyzer [MIT](https://github.com/fool-cat/dsl-stepper-analyzer/blob/659a5e18bf3e649ea5ed0e2b9c6c78d21405661b/LICENSE) lisanslıdır. Bu üç projenin analiz kodu kopyalanmadı. MotionLab'ın [hesaplama kodu](../motion/analysis.py) bağımsızdır. Hazır bileşenlerin lisansları [ana kılavuzda](../README.md) listelenir.

## Test sonuçları

13 Aralık 2026 tarihinde Linux x64, Python 3.12.14, Chromium 156 ve Manim Community 0.22.1 ile 56 test geçti.

| Denetim | Sonuç |
|---|---|
| [Gerçek kayıt](../tests/fixtures/README.md) | Smoothieware X kesitinde 739 yükselen kenar bulundu. 738 hız büyüklüğü ve 738 konum etiketi iki ondalıkla sigrok referansının SHA-256 özetiyle eşleşti. |
| [Tam XY kaydı](sigrok.png) | 100 milyon örnekten 128.006 veri satırı saklandı. 12 MHz ve 80 darbe/mm ile toplam 64.000 adım sayıldı. Yol (0, 0) → (200, 200) → (190, 0) → (0, 0) mm oldu. |
| [Analitik sınamalar](../tests/test_profiles.py) | X ekseni 24 mm'de 1 saniye bekleyip geri döndü. XY ve XYZ yolları 801'er anda yarım darbe sınırı içinde kaldı. Farklı darbe genişliklerinde sabit 2 mm/s, trapez profilde +2, 0, −2 mm/s² ve x = t³ için 6 mm/s³ doğrulandı. |
| [Arayüz](../tests/test_browser.py) | Beş uçtan uca tarayıcı testi geçti. Ham yükleme, indirme, tekrar açma, oynatma, hız değişimi, seyrek kayıt, gerçek XY sinyali ve 720p/30 FPS MP4 indirme sınandı. |
| [1080p/60 FPS H.264 video](../examples/infinity.mp4) | 8 saniyelik XY kaydının son kare dahil 481 karesi okundu. Tüm zaman damgaları eşleşti. İmleç merkezinin CSV'den beklenen ekrandaki konuma uzaklığı en çok 0,3098 piksel oldu. Bu, görüntü doğruluğudur. Mekanik hassasiyeti ölçmez. |

Kontrolleri proje ana dizininden çalıştırın. Chromium zaten kuruluysa ilk komut gerekmeyebilir.

```sh
uv run --frozen python -m playwright install chromium
uv run --frozen python -m pytest -q
uv run --frozen python scripts/verify_video.py
```

**Sınırlar.** Gerçek referans kayıtları Smoothieware kaynaklıdır. Projenin kendi DE10-Lite kaydı ve henüz seçilmemiş analizörün CSV biçimi bu aşamada sınanamadı. Windows x64 için 49 çalışma zamanı paketi Linux üzerinde Windows hedefiyle kuruldu, ardından çevrimdışı bağımlılık kontrolü geçti. Windows masaüstünde BAT dosyalarının açılışı ve MP4 üretimi sınanmadı. Büyük kayıtlarda işlem süresi ve bellek ihtiyacı artar. Video süresi kayıt uzunluğu, oynatma hızı ve kare sayısına bağlıdır.
