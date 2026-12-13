# FPGA Hareket Analizi

Lojik analizörden alınan STEP/DIR kayıtlarını CSV olarak açın. X, XY veya XYZ hareketini tarayıcıda izleyin, hız, ivme ve jerk grafiklerini inceleyin. Sonuçları CSV veya Manim ile MP4 olarak kaydedin.

Uygulama her darbenin uygulandığını varsayar. Gerçek motor konumunu doğrulamak için ayrıca ölçüm gerekir.

![XY hareketinin ve eksen hızlarının klasik arayüzde görünümü](docs/klasik.png)

## Windows’ta çalıştırma

1. **Code → Download ZIP** ile projeyi indirin ve arşivi bir klasöre çıkarın.
2. **Baslat.bat** dosyasına çift tıklayın. İlk kurulum internet gerektirir. Sonraki açılışlarda uygulama çevrimdışı çalışır.
3. Kendi kaydınızı **STEP/DIR kaydı → CSV seç** ile açın. Kanalları, zaman birimini ve darbe/mm değerlerini kontrol edip **Hesapla ve aşağı aktar** ve ardından **Animasyona gönder** düğmelerine basın.

[Sentetik örnekler](Ornekler/sentetik) · [Gerçek lojik analizör kayıtları](Ornekler/gercek) · [Örnek ayarları](Kullanim.txt) · [Kılavuz](KILAVUZ.md) · [Doğrulama sonuçları](docs/Dogrulama.md)
