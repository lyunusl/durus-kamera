"""Kişi tespiti (COCO YOLO11, ONNX): yalnızca numpy, OpenCV ve onnxruntime kullanır.

AugeLab Studio'nun içinde (Duruş Algılama bloğu) ve Studio dışındaki sınamalarda aynı kod çalışır.

Model: girdi float32 [1, 3, Y, G] (RGB, 0-1; Y ve G 32'nin katı, dinamik), çıktı [1, 84, N] = cx, cy, w, h (girdi
pikseli) ve 80 COCO sınıf puanı. Yalnızca 0 numaralı sınıf (kişi) alınır. Kare oranı korunarak küçültülür; uzun kenarı
GIRDI, kısa kenarı 32'nin katına yuvarlanır ve gri dolguyla tamamlanır. NMS IoU 0,5.

Kişiler iki iş için kullanılır: operatör bölgesinde biri var mı ve kaydedilen karelerde kişileri bulanıklaştırmak.
"""
from __future__ import annotations

import math
import os

import cv2
import numpy as np

from . import katalog

GIRDI = 640
NMS_IOU = 0.5
EN_AZ_KENAR = 6.0
DOLGU = 114
KISI = 0


def saglayicilar() -> list[str]:
    """Varsa ekran kartı (DirectML ya da CUDA), yoksa işlemci."""
    import onnxruntime as ort

    var = ort.get_available_providers()
    return [p for p in ("DmlExecutionProvider", "CUDAExecutionProvider") if p in var] + ["CPUExecutionProvider"]


def on_isle(bgr: np.ndarray, imgsz: int = GIRDI) -> tuple[np.ndarray, float, float, float]:
    """Kare → (model girdisi, ölçek, sol dolgu, üst dolgu)."""
    H, W = bgr.shape[:2]
    r = imgsz / max(H, W)
    nw, nh = max(1, round(W * r)), max(1, round(H * r))
    pw, ph = int(math.ceil(nw / 32) * 32), int(math.ceil(nh / 32) * 32)
    kucuk = cv2.resize(bgr, (nw, nh), interpolation=cv2.INTER_LINEAR) if (nw, nh) != (W, H) else bgr
    sol, ust = (pw - nw) // 2, (ph - nh) // 2
    tuval = np.full((ph, pw, 3), DOLGU, np.uint8)
    tuval[ust:ust + nh, sol:sol + nw] = kucuk
    girdi = np.ascontiguousarray(tuval[:, :, ::-1].transpose(2, 0, 1)[None], dtype=np.float32) / 255.0
    return girdi, r, float(sol), float(ust)


def son_isle(y: np.ndarray, W: int, H: int, r: float, sol: float, ust: float, esik: float = katalog.KISI_ESIK) -> list[dict]:
    """Model çıktısı [84, N] → [{"s": "kisi", "b": [x1, y1, x2, y2], "p": güven}] (kare pikseli), güveni yüksek olan önce."""
    if y.ndim == 3:
        y = y[0]
    p = y[4 + KISI]
    sec = p >= esik
    if not sec.any():
        return []
    kutu, p = y[:4, sec].T, p[sec]
    x1 = np.clip((kutu[:, 0] - kutu[:, 2] / 2 - sol) / r, 0, W)
    y1 = np.clip((kutu[:, 1] - kutu[:, 3] / 2 - ust) / r, 0, H)
    x2 = np.clip((kutu[:, 0] + kutu[:, 2] / 2 - sol) / r, 0, W)
    y2 = np.clip((kutu[:, 1] + kutu[:, 3] / 2 - ust) / r, 0, H)
    buyuk = ((x2 - x1) >= EN_AZ_KENAR) & ((y2 - y1) >= EN_AZ_KENAR)
    m = np.where(buyuk)[0]
    if not len(m):
        return []
    xywh = np.stack((x1[m], y1[m], x2[m] - x1[m], y2[m] - y1[m]), 1)
    kalan = cv2.dnn.NMSBoxes(xywh.tolist(), p[m].tolist(), float(esik), NMS_IOU)
    out = []
    for j in np.array(kalan).reshape(-1):
        k = m[j]
        out.append({"s": "kisi", "b": [round(float(x1[k]), 1), round(float(y1[k]), 1), round(float(x2[k]), 1), round(float(y2[k]), 1)],
                    "p": round(float(p[k]), 3)})
    out.sort(key=lambda d: -d["p"])
    return out


class Algilayici:
    """Kişi modelini yükler ve kareleri çalıştırır."""

    def __init__(self, yol: str, veri: str | None = None):
        """`yol`: modelin düz adı (…/durus-kisi.onnx); korumalı pakette yanındaki paket girdisi açılır."""
        import onnxruntime as ort

        from .model_oturumu import oturum_ac

        if not katalog.model_var(yol):
            raise RuntimeError(f"model dosyası yok: {os.path.basename(yol)}")
        self.ad = os.path.basename(yol)
        secenek = ort.SessionOptions()
        secenek.log_severity_level = 3
        secenek.add_session_config_entry("session.intra_op.allow_spinning", "0")  # boştayken işlemciyi meşgul etmesin
        self.oturum = oturum_ac(yol, veri, secenek, saglayicilar(), cpu_yedek=True)
        self.saglayici = self.oturum.get_providers()[0]
        self.girdi = self.oturum.get_inputs()[0].name

    def calistir(self, bgr: np.ndarray, esik: float = katalog.KISI_ESIK) -> list[dict]:
        H, W = bgr.shape[:2]
        girdi, r, sol, ust = on_isle(bgr)
        y = self.oturum.run(None, {self.girdi: girdi})[0]
        return son_isle(y, W, H, r, sol, ust, esik)

    def ozet(self) -> str:
        return f"{self.ad} ({self.saglayici.replace('ExecutionProvider', '')})"
