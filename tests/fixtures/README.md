# Gerçek STEP/DIR kayıtları

Bu verileri sigrok projesi, Smoothieware çalıştıran bir denetleyicinin lojik
analizör kayıtları olarak yayımladı. DE10-Lite projesine ait ölçümler ayrı
değerlendirilmelidir. Arşivdeki kayıtların kamu malı olduğu, depo lisans
bilgisinde belirtiliyor. [Kaynak ve kullanım koşulları](https://github.com/sigrokproject/sigrok-dumps/blob/0ad13477abc959d37fc9a5acbd23901c371c9c76/README)

## İki eksenli örnek

`examples/sigrok_xy.csv`, orijinal `smoothieware.sr` dosyasındaki 100.000.000
örneğin ilkini, seçili kanallardaki tüm değişimleri ve son örneği içerir.
128.006 veri satırındaki `sample` alanı sıfırdan başlayan orijinal örnek
numarasıdır. Kayıt dizininin açıklamasında 24 MHz yazmasına karşın iki arşivin
de `metadata` dosyasında 12 MHz belirtilir. Hesaplarda 12 MHz kullanılır.
Bu hız, sigrok'un aşağıdaki 738 aralığa ait referans sonuçlarıyla da uyumludur.
[Kayıtlar ve kanallar](https://github.com/sigrokproject/sigrok-dumps/tree/0ad13477abc959d37fc9a5acbd23901c371c9c76/stepper_motor/smoothieware)

| Eksen | STEP | DIR | Etkin kenar | Pozitif yön | Darbe/mm |
|---|---|---|---|---|---:|
| X | D5 | D6 | Yükselen | 0 | 80 |
| Y | D3 | D4 | Yükselen | 0 | 80 |

İki eksende de 16.000 ileri ve 16.000 geri adım vardır. Başlangıç (0, 0) mm
alındığında programın ara hedefleri (200, 200) ve (190, 0) mm, bitişi
(0, 0) mm olur. [Orijinal hareket programı](https://github.com/sigrokproject/sigrok-dumps/blob/0ad13477abc959d37fc9a5acbd23901c371c9c76/stepper_motor/smoothieware/test.gcode)

## Bağımsız sigrok karşılaştırması

`smoothieware_snippet.sr` dosyası için sigrok'un kendi X ekseni testi,
varsayılan 100 darbe/mm ve DIR=1 pozitif ayarlarını kullanır. Bu nedenle
739 yükselen kenar sonunda konum −7,39 mm olur. Her aralık için sigrok'un
konum etiketi ilk kenara, hız büyüklüğü iki kenar arasına aittir.
Uygulama işaretli hızı ikinci kenara yazar. Test bu eşlemeyle 738 hız ve
738 konum etiketini yeniden oluşturup iki ondalıklı sonuçların SHA-256
özetini doğrudan özgün çıktı özetiyle karşılaştırır. [Referans etiketler](https://github.com/sigrokproject/sigrok-test/blob/fc52cda196a4ee9fa536393dacd58eacde1f0754/decoder/test/stepper_motor/smoothieware_snippet_mm.output)

Proje kökünde bağımlılıklar kurulduktan sonra çevrimdışı doğrulama komutu
`python -m pytest tests/test_reference.py` şeklindedir.

Örnekleri aynı sürümlerden yeniden üretmek için internet bağlantısıyla
`python scripts/prepare_reference.py` çalıştırın. Betik iki kaydı ve sigrok
referans çıktısını indirip üç dosyanın SHA-256 özetlerini denetler. Ardından
yalnızca `examples/sigrok_xy.csv` ve `tests/fixtures/smoothieware_snippet.sr`
dosyalarını yeniden yazar.
