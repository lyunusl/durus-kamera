# Atıflar ve üçüncü taraf bileşenler

Duruş Kamera'nın kodu GNU AGPL-3.0 lisanslıdır. [Lisans](LICENSE)

## Değişiklik bildirimi

Duruş Kamera, AGPL-3.0 lisanslı Yangın Kamera ve Sürü Kamera projelerinin kodundan türetilmiştir. Aralık 2026'da değiştirildi: alev ve duman algılama ile kural motoru kaldırıldı; yerine ışık kulesi, hareket ve operatör bölgesinden makine durumu çıkaran motor, duruş ve neden kaydı, vardiya planı, kullanılabilirlik ve OEE raporları ile durum değişimi çıkışları yazıldı. Kamera bağlantısı, AugeLab Studio ile arayüzsüz çalışma ve kurulum kodu bu projelerden uyarlandı.

## Model

- Kişi tespiti: Ultralytics YOLO11 (COCO), © Ultralytics. Ultralytics YOLO ve ağırlıkları AGPL-3.0 ile lisanslıdır (ticari kullanım için Ultralytics'in ayrı kurumsal lisansı vardır). Model ONNX biçimine çevrilerek kullanılır (`egitim/model_disari.py`); depoda bulunmaz. Yalnızca COCO'nun "person" sınıfı kullanılır. [Ultralytics](https://github.com/ultralytics/ultralytics) · [AGPL-3.0](https://www.gnu.org/licenses/agpl-3.0.html)

## Windows paketi

- FFmpeg (Gyan Essentials, GPLv3), `imageio-ffmpeg` 0.8.1 üzerinden ayrı bir işlem olarak çalışır. [Derleme ve bağımlılık bilgileri](https://www.gyan.dev/ffmpeg/builds/) · [Lisans](https://www.gnu.org/licenses/gpl-3.0.html)
- ONNX Runtime 1.31.1 (MIT). [Kaynak](https://github.com/microsoft/onnxruntime)
- Certifi 2026.10.23 (MPL-2.0), resmî Studio kurucusu indirilirken TLS doğrulamasında kullanılır. [Kaynak paket ve lisans bilgisi](https://pypi.org/project/certifi/2026.10.23/)
- Korumalı model paketinin bileşeninde kullanılan Rust kitaplıklarının bildirimleri, paket yayımlandığında kurulumla gelen `RUST-NOTICES.txt` dosyasında olacaktır.
