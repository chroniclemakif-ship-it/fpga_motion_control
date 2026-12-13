# FPGA Hareket Analizi

MotionLab, lojik analizörün kaydettiği STEP/DIR komutlarını X, XY veya XYZ konumuna dönüştürür. Hareketi tarayıcıda inceleyebilir, hesaplanan CSV’yi indirebilir ve Manim Community ile MP4 oluşturabilirsiniz. Hesap her geçerli adımın uygulandığını varsayar. Motorun gerçek konumunu doğrulamak için ayrıca konum ölçümü gerekir.

[Örnek video](examples/infinity.mp4) · [XY](docs/klasik.png) · [XYZ](docs/helis.png) · [Ölçüm ve doğrulama notları](docs/Dogrulama.md)

![MotionLab içinde 6,850 saniyedeki XY konumu ve hız geçmişi](docs/klasik.png)

## Windows 10/11 x64

1. Projeyi yazma izniniz olan kısa bir yola çıkarın. Örneğin `C:\MotionLab`.
2. **Baslat.bat** dosyasına çift tıklayın. İlk açılışta internet gerekir. `Kurulum.bat`, PyPI’dan uv 0.13.9’u alıp SHA-256 özetini doğrular. Python 3.12.14 ve `uv.lock` ile sabitlenmiş paketleri hazırlayıp uygulamayı açar.
3. Sonraki açılışlarda aynı dosyayı çevrimdışı kullanabilirsiniz. Kurulumu yenilemek için uygulamayı kapatıp **Kurulum.bat** dosyasını çalıştırın.

Tarayıcı, bilgisayarınızdaki Python sürecine `127.0.0.1` üzerinden bağlanır. Pencere açılmazsa terminaldeki adresi tarayıcıya kopyalayın. Çalışırken terminali açık tutun. Kapatmadan önce CSV ve MP4’ü indirin. **Ctrl+C** sunucuyu sonlandırır ve oturumun geçici dosyaları temizlenir.

## İlk kayıt

Açılışta sentetik XY kaydı 6,850 saniyede duraklatılmıştır. **Başa al** ve **Oynat** ile baştan izleyin. Diğer örnekleri **Ornekler/sentetik** ve **Ornekler/gercek** klasörlerinden açın. [Kullanim.txt](Kullanim.txt) her dosyanın ayarlarını listeler.

| Kayıt | Tür | Beklenen hareket |
|---|---|---|
| [İleri ve geri](Ornekler/sentetik/line.csv) | Sentetik X | 0 → 24 mm, 1 s bekleme, 0 mm’ye dönüş |
| [Sonsuzluk eğrisi](Ornekler/sentetik/infinity.csv) | Sentetik XY | 8 saniyede kapanan sekiz şekli |
| [Helis](Ornekler/sentetik/helix.csv) | Sentetik XYZ | 12 mm yarıçap, iki tur, 32 mm yükselme |
| [sigrok ölçümü](Ornekler/gercek/sigrok_xy.csv) | Gerçek Smoothieware kaydı | (0, 0) → (200, 200) → (190, 0) → (0, 0) mm |

### Kendi CSV’niz

PulseView kullanıyorsanız CSV çıktısında zamanı ve kanal adlarını etkinleştirin. Yinelenen satırları atma seçeneğini kapatın. [Donanım bağlantısı, dışa aktarma ve zaman denetimi](docs/Dogrulama.md#kayit)

1. Tüm eksenleri aynı zaman tabanında kaydedin. Analizörden dijital kanalları, göreli zaman veya orijinal örnek numarasıyla dışa aktarın. Saleae Logic 2’de **Export Raw Data → CSV** ile oluşturulan `digital.csv` kullanılabilir. En kısa STEP yüksek ve düşük sürelerini ve DIR geçişlerini ayırt edecek örnekleme hızı seçin. [Saleae örnek dosyası](https://github.com/saleae/logic2-automation/blob/master/python/tests/assets/cap1/all/digital.csv)
2. Eksen sayısını seçin. **STEP/DIR kaydı → CSV seç...** ile dosyayı açıp **Önizle** ile ilk satırları kontrol edin. UTF-8, benzersiz başlıklar, virgül, noktalı virgül veya sekme ayırıcı ve dijital kanallarda `0` ya da `1` kullanın. Her satır tüm seçili kanalların seviyelerini içermeli.
3. Zaman birimini (s, ms, µs, ns) veya örnek numarasıyla birlikte gerçek örnekleme hızını (Hz) girin. Yalnızca değişimleri içeren kayıtlarda iki satır arası süre değişebilir. Başlangıç ve bitiş seviyelerini de ekleyerek beklemeleri koruyun.
4. Her eksende STEP ve DIR sütunlarını ve **darbe/mm** değerini seçin. Örneğin doğrudan bağlı bir motorda 200 tam adım/devir × 16 mikro adım ÷ 8 mm/devir = 400 darbe/mm. **Gelişmiş ayarlar** altında etkin kenarı, pozitif DIR seviyesini ve başlangıç konumunu sürücünüze göre ayarlayın.
5. **Hesapla ve aşağı aktar** ile sonucu alın. **CSV indir** düğmesi dosyayı indirir. **Animasyona gönder** kaydı hareket sahnesine aktarır. Boşluk tuşuyla oynatıp duraklatın. Zaman çubuğundan sarın, grafikten hız, ivme veya jerk seçin. Grafiğin görünen kısmında imleci gezdirerek eksenlerin son değer ve hesaplanma zamanlarını okuyun. Bir zamana atlamak için grafiğe tıklayın.
6. **Video oluştur** ile tüm kaydı seçilen oynatma hızında 1080p/60 FPS veya 720p/30 FPS olarak işleyin. Oynatma hızını değiştirmek hesaplanan değerleri etkilemez. Tarayıcının indirme ayarları kayıt yerini belirler.

Eksen sayısını değiştirdiğinizde ham kayıt ile ortak eksenlerin ayarları korunur. Önceki sonuç ve sahne temizlenir. Yeni ayarlarla tekrar hesaplayın.

Önceden hesaplanan dosyaları alttaki **Konum ve hız → CSV seç...** ile açın. Örneğin [hesaplanmış XY dosyasında](Ornekler/sentetik/infinity_motion.csv) zaman `time_s` sütunundadır. X için `x_position_mm` ve `x_velocity_mm_s` gerekir. `x_acceleration_mm_s2` ve `x_jerk_mm_s3` isteğe bağlıdır. Y ve Z için aynı adlar `y_` ve `z_` ile başlar.

## Hesapların yorumu

- İlk satır başlangıç seviyesini belirler. Etkin STEP kenarında DIR ayarına göre sayaç ±1 değişir. Aynı zamandaki eksenler birlikte işlenir. Aynı eksende DIR ve etkin STEP birlikte değişirse yön belirsiz olduğu için işlem durur.
- Konum (mm) için başlangıca işaretli toplam darbe sayısı / darbe/mm eklenir. Darbe gelmeyen eksen son konumunu korur.
- Hız (mm/s), aynı eksende iki etkin kenar arasındaki konum farkı / süre farkıdır. Uzun bir beklemeyi kapsayan aralıkta da bu değer o aralığın ortalamasıdır. Örneğin 100 darbe/mm ve 5 ms aralıkta hızın büyüklüğü 2 mm/s olur.
- İvme (mm/s²) son üç, jerk (mm/s³) son dört etkin kenarın zamanlarını kullanan bölünmüş farklarla tahmin edilir. Sonuçlar hesaplanabildikleri satıra yazılır. Ham türevler örnekleme hassasiyetine ve yön değişimlerine duyarlıdır. [Formüller ve sınamalar](docs/Dogrulama.md#hesap)
- Bir eksenin ilk hız, ivme ve jerk değeri sırasıyla ikinci, üçüncü ve dördüncü etkin kenarda oluşur. Boş hücreler o satırda yeni bir hesap bulunmadığını belirtir. Dışa aktarma işleminde özgün veri satırları korunur. Çakışan farklı değerler `original_` ön ekli sütuna taşınır.

## Geliştirme ve doğrulama

Proje kökünde [uv](https://github.com/astral-sh/uv) ile çalıştırın. Debian’da Manim’in yerel bileşenlerini derlemek için `build-essential pkg-config libcairo2-dev libpango1.0-dev` ve Python geliştirme başlıkları gerekir. [Manim kurulum belgesi](https://docs.manim.community/en/stable/installation.html)

```sh
uv sync --frozen --python 3.12.14
uv run --frozen python -m motion
```

Tarayıcıyı elle açmak için `uv run --frozen python -m motion --no-browser --port 8765` kullanın. Sisteminizde Chromium yoksa tarayıcı testleri için önce `uv run --frozen python -m playwright install chromium` çalıştırın. Test komutu `uv run --frozen python -m pytest -q` şeklindedir. Sentetik kayıtlarla hesaplanmış eşlerini yeniden üretmek için `uv run --frozen python -m scripts.generate_examples` kullanın.

Hesaplama, sigrok’un darbe periyodu yaklaşımını ve işaretli adım sayımını Python’da uygular. Referans testleri 738 aralığı sigrok’un yayımlanmış etiketleriyle karşılaştırır. Tam XY testi 64.000 darbe ve dört hedef konumu denetler. Örnekler arasında yer alan gerçek ölçüm sigrok’un Smoothieware kaydıdır. [Doğrulama verisi ve koşulları](tests/fixtures/README.md) · [sigrok çözücüsü](https://github.com/sigrokproject/libsigrokdecode/blob/71f451443029322d57376214c330b518efd84f88/decoders/stepper_motor/pd.py#L73-L95) · [DSL Stepper Analyzer](https://github.com/fool-cat/dsl-stepper-analyzer/blob/659a5e18bf3e649ea5ed0e2b9c6c78d21405661b/dsl_stepper_speed.py#L212-L256) · [GRBL Output Analyzer](https://github.com/stawel/grbl_output_analyzer)

Tarayıcı bileşenleri yerel olarak sunulur. Plotly.js, Python’daki Plotly paketinden yüklenir. Hazır tarayıcı dosyaları pakete dahildir. Yalnızca bu dosyaları yeniden derlemek için Node.js ile `npm --prefix scripts/ui ci` ve `npm --prefix scripts/ui run build` komutlarını çalıştırın.

- [Three.js 0.180.0](motion/static/vendor/Three-LICENSE.txt)
- [Lucide 0.544.0](motion/static/vendor/Lucide-LICENSE.txt)
- [Inter Variable 5.2.8](motion/static/vendor/Inter-LICENSE.txt)
