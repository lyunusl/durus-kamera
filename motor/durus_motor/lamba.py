"""Işık kulesi lambaları: lambanın yanıp yanmadığını parlaklık (HSV V) ve doygunluktan (HSV S) anlar.

Her lamba karede bir çokgendir. Ölçüm: çokgendeki piksellerin parlaklığının üst çeyreği (75. yüzdelik; lambanın yanan
kısmı çokgeni tam doldurmasa da yakalanır) ve en parlak piksellerin ortalama doygunluğu.

Eşik, lamba kalibrasyonunda kaydedilen "sönük" (ve varsa "yanık") düzeylerden gelir:
  iki düzey de varsa   eşik = ikisinin ortası
  yalnızca sönük varsa eşik = sönük + V_PAYI (doygunlukta + S_PAYI)
  hiç yoksa            V_VARSAYILAN (kalibrasyonsuz; panel "kalibre edilmedi" uyarısı gösterir)
Lamba yanık sayılır: parlaklık eşiğin üstünde ve (renkli lambada) doygunluk da eşiğin üstünde. Beyaz lambada doygunluk
artmaz; yalnızca parlaklığa bakılır.

Yanıp sönme: lamba son `tutma_sn` saniye içinde yandıysa yanık sayılır (TUTMA_SN = 1,5 sn). Son 4 saniyede en az iki
sönme-yanma geçişi varsa "yanıp sönüyor" bilgisi de verilir.
"""
from __future__ import annotations

from collections import deque

import cv2
import numpy as np

V_PAYI = 45.0
S_PAYI = 30.0
V_VARSAYILAN = 200.0
S_EN_AZ_FARK = 20.0   # yanık-sönük doygunluk farkı bundan küçükse doygunluğa bakılmaz (ör. soluk renkli kapak)
TUTMA_SN = 1.5
YANIP_SONME_SN = 4.0


def maske(poly, W: int, H: int) -> np.ndarray | None:
    """0-1 koordinatlı çokgen → kare boyutunda maske (yoksa None)."""
    if not poly or len(poly) < 3:
        return None
    p = (np.asarray(poly, np.float32) * np.array([W, H], np.float32)).astype(np.int32)
    m = np.zeros((H, W), np.uint8)
    cv2.fillPoly(m, [p], 255)
    return m if m.any() else None


def olc(hsv: np.ndarray, m: np.ndarray) -> dict:
    """Maskedeki lambanın düzeyi: {"v": parlaklık (0-255), "s": en parlak piksellerin doygunluğu (0-255)}."""
    v = hsv[:, :, 2][m > 0].astype(np.float32)
    s = hsv[:, :, 1][m > 0].astype(np.float32)
    if not len(v):
        return {"v": 0.0, "s": 0.0}
    p75 = float(np.percentile(v, 75))
    ust = v >= p75
    return {"v": round(p75, 1), "s": round(float(s[ust].mean()) if ust.any() else 0.0, 1)}


def esikler(kal: dict | None, renkli: bool = True) -> tuple[float, float | None]:
    """Kalibrasyondan (parlaklık eşiği, doygunluk eşiği | None)."""
    kal = kal or {}
    kapali, acik = kal.get("kapali"), kal.get("acik")
    if kapali and acik and float(acik["v"]) > float(kapali["v"]) + 5:
        ev = (float(kapali["v"]) + float(acik["v"])) / 2
        es = None
        if renkli and float(acik["s"]) - float(kapali["s"]) >= S_EN_AZ_FARK:
            es = (float(kapali["s"]) + float(acik["s"])) / 2
        return ev, es
    if kapali:
        ev = min(250.0, float(kapali["v"]) + V_PAYI)
        es = min(250.0, float(kapali["s"]) + S_PAYI) if renkli else None
        return ev, es
    return V_VARSAYILAN, None


class Lamba:
    """Bir lambanın durumu. `guncelle` her analizde çağrılır (t: saniye, akışın zamanı)."""

    def __init__(self, tanim: dict, W: int, H: int, renkli: bool = True, tutma_sn: float = TUTMA_SN):
        self.tanim = tanim
        self.id, self.ad, self.rol = tanim.get("id") or "", tanim.get("ad") or "", tanim.get("rol") or ""
        self.maske = maske(tanim.get("poly"), W, H)
        self.renkli = renkli
        self.tutma_sn = float(tutma_sn)
        self.ev, self.es = esikler(tanim.get("kal"), renkli)
        self.kalibre = bool((tanim.get("kal") or {}).get("kapali") or (tanim.get("kal") or {}).get("acik"))
        self.son_yanik: float | None = None
        self.ham = False
        self.gecisler: deque = deque()
        self.son_olcum = {"v": 0.0, "s": 0.0}

    def ham_yanik(self, olcum: dict) -> bool:
        if olcum["v"] < self.ev:
            return False
        return self.es is None or olcum["s"] >= self.es

    def guncelle(self, hsv: np.ndarray, t: float) -> bool:
        """Ölçer ve (yanıp sönmeyi tutarak) lambanın yanık olup olmadığını döndürür."""
        if self.maske is None:
            return False
        self.son_olcum = olc(hsv, self.maske)
        return self.isle(self.ham_yanik(self.son_olcum), t)

    def isle(self, ham: bool, t: float) -> bool:
        """Ham ölçümü (yanık mı) zamana göre tutar. Sınamalarda doğrudan çağrılır."""
        if ham != self.ham:
            self.gecisler.append(t)
        self.ham = ham
        while self.gecisler and t - self.gecisler[0] > YANIP_SONME_SN:
            self.gecisler.popleft()
        if ham:
            self.son_yanik = t
        return self.yanik(t)

    def yanik(self, t: float) -> bool:
        return self.son_yanik is not None and 0 <= t - self.son_yanik <= self.tutma_sn

    def yanip_sonuyor(self) -> bool:
        return len(self.gecisler) >= 3


def kalibrasyon_ornekleri(kareler: list[np.ndarray], lambalar: list[dict]) -> dict[str, list[dict]]:
    """Kalibrasyon için birkaç saniyelik karelerde her lambanın ölçümleri: {lamba id: [{"v", "s"}, ...]}."""
    out: dict[str, list[dict]] = {}
    if not kareler:
        return out
    H, W = kareler[0].shape[:2]
    maskeler = {lm.get("id"): maske(lm.get("poly"), W, H) for lm in lambalar}
    for fr in kareler:
        hsv = cv2.cvtColor(fr, cv2.COLOR_BGR2HSV)
        for lid, m in maskeler.items():
            if m is not None:
                out.setdefault(lid, []).append(olc(hsv, m))
    return out


def kalibre_et(ornekler: list[dict], yanik: bool) -> dict | None:
    """Kalibrasyon düzeyi. Sönük lambada ortanca; yanık lambada (yanıp sönüyor olabilir) en parlak çeyreğin ortancası."""
    if not ornekler:
        return None
    v = np.array([o["v"] for o in ornekler], np.float32)
    s = np.array([o["s"] for o in ornekler], np.float32)
    if yanik:
        sec = v >= np.percentile(v, 75)
        v, s = v[sec], s[sec]
    return {"v": round(float(np.median(v)), 1), "s": round(float(np.median(s)), 1)}
