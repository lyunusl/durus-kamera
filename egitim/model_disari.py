"""Geliştirici aracı: COCO YOLO11 kişi dedektörünü (Ultralytics, AGPL-3.0) motorun kullandığı ONNX dosyasına çevirir.

  python egitim/model_disari.py <yolo11n.pt | yolo11s.pt> [motor/modeller/durus-kisi.onnx]

Ultralytics ve torch gerekir; projenin ortamına kurulmaz (ağır): ayrı bir ortamda çalıştırın. Ultralytics eksik bir
paketi kendiliğinden kurmaya kalkmasın diye YOLO_AUTOINSTALL=false verilir. Dışa aktarma .pt dosyasının yanına yazar:
başka bir projenin klasöründeki ağırlığı vermeden önce geçici bir klasöre kopyalayın.

Ayarlar: opset 17 (AugeLab Studio'nun onnxruntime 1.31'i açar), dinamik girdi boyutu (motor kareyi oranını koruyarak
uzun kenarı 640 olacak, kısa kenarı 32'nin katı olacak biçimde verir), sadeleştirme yok (onnxslim gerekmez).
Çıktı: [1, 84, N] (cx, cy, w, h ve 80 COCO sınıf puanı). Motor yalnızca 0 numaralı sınıfı (kişi) kullanır.
"""
import os
import shutil
import sys
from pathlib import Path

os.environ.setdefault("YOLO_AUTOINSTALL", "false")
os.environ.setdefault("YOLO_OFFLINE", "true")

kaynak = Path(sys.argv[1]).resolve()
hedef = Path(sys.argv[2] if len(sys.argv) > 2 else Path(__file__).resolve().parent.parent / "motor" / "modeller" / "durus-kisi.onnx").resolve()

from ultralytics import YOLO  # noqa: E402

cikti = Path(YOLO(str(kaynak)).export(format="onnx", opset=17, dynamic=True, simplify=False, imgsz=640))
hedef.parent.mkdir(parents=True, exist_ok=True)
shutil.copyfile(cikti, hedef)
print(f"yazıldı: {hedef} ({hedef.stat().st_size / 1e6:.1f} MB)")
