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
- Korumalı model paketinin bileşeninde kullanılan Rust kitaplıklarının bildirimleri kurulumla gelen `RUST-NOTICES.txt` dosyasındadır.

## Karşılık gelen kaynak (sürüm 0.1.0)

Aşağıdakiler [v0.1.0 sürümünün](https://github.com/lyunusl/durus-kamera/releases/tag/v0.1.0) indirmeleri arasında, kurulum dosyasının yanında durur:

- **Kişi modeli.** `durus-kisi.onnx.isgm`, aşağıdaki düz ONNX dosyasının değiştirilmeden şifrelenmiş hâlidir.
  - Kaynak ağırlık: Ultralytics'in yayımladığı `yolo11s.pt` (SHA-256 `85a76fe86dd8afe384648546b56a7a78580c7cb7b404fc595f97969322d502d5`). Sürümde `yolo11s.pt` olarak durur.
  - Ultralytics 8.4.208 kaynak kodu: sürümde `ultralytics-8.4.208.tar.gz`.
  - Dışa aktarma: `python egitim/model_disari.py yolo11s.pt motor/modeller/durus-kisi.onnx` (Ultralytics 8.4.208, opset 17, dinamik girdi, imgsz 640, simplify kapalı).
  - Elde edilen düz ONNX'in SHA-256 değeri: `7bb1d40ff71ef2b3ae1ae70f7baac0321b4e8910ea959439c3efb349ec773ab9`. Ultralytics dışa aktarmaya tarih yazar; bu yüzden yeniden üretilen dosyanın özeti bu değerden farklı olabilir.
- **FFmpeg 9.0.2** (Gyan Essentials derlemesi, GPLv3). Kaynak kod sürümde `ffmpeg-9.0.2.tar.xz` olarak durur (ffmpeg.org'un yayımladığı arşiv). Derleme ayarları (`ffmpeg -buildconf` çıktısı) `ffmpeg-9.0.2-derleme.txt` dosyasındadır.
