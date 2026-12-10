"""Hareket bölgeleri: makinenin dönen ya da gidip gelen parçasında hareket var mı.

Puan: iki ölçüm arasındaki kare farkının bölgedeki ortalaması. Ölçüm, akışın zamanına göre ARALIK_SN aralıkla yapılır
(kare hızı ne olursa olsun aynı aralıkla karşılaştırılır). Önce:
  - kare küçültülür (uzun kenar 320 piksel) ve hafifçe bulanıklaştırılır (gürültü),
  - her bölge kendi parlaklık ortalaması ve karşıtlığıyla (standart sapma) olağanlaştırılır: ışığın titremesi ya da
    genel parlaklık değişimi bölgeyi bütünüyle kaydırır ya da ölçekler; bu hareket sayılmaz.
Puan = olağanlaştırılmış farkın ortalaması × 10 (duran bölgede gürültüyle yaklaşık 0,5-1; dönen parçada 3-10).
Gürültüye ve tek tük titremeye karşı son `pencere_sn` saniyedeki puanların ortancası alınır.

Eşik: "boştayken kalibre et" makine dururken birkaç saniye puan toplar; eşik = en büyük(ortalama + 4 × std, 95. yüzdelik
× 1,5) + PAY. Kullanıcı eşiği elle de verebilir (ayardaki "esik"); o zaman kalibrasyon yok sayılır.
"""
from __future__ import annotations

from collections import deque

import cv2
import numpy as np

KUCUK = 320
ARALIK_SN = 0.2
PAY = 0.6
VARSAYILAN_ESIK = 2.5


def kucult(fr: np.ndarray) -> np.ndarray:
    """Kare → küçük, bulanık gri (float32)."""
    H, W = fr.shape[:2]
    r = KUCUK / max(H, W)
    g = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY) if fr.ndim == 3 else fr
    if r < 1:
        g = cv2.resize(g, (max(1, round(W * r)), max(1, round(H * r))), interpolation=cv2.INTER_AREA)
    return cv2.GaussianBlur(g, (5, 5), 0).astype(np.float32)


def bolge_maskesi(poly, g: np.ndarray) -> np.ndarray | None:
    if not poly or len(poly) < 3:
        return None
    h, w = g.shape[:2]
    m = np.zeros((h, w), np.uint8)
    cv2.fillPoly(m, [(np.asarray(poly, np.float32) * np.array([w, h], np.float32)).astype(np.int32)], 1)
    return m.astype(bool) if m.any() else None


def puan(onceki: np.ndarray, simdi: np.ndarray, m: np.ndarray) -> float:
    """Bölgenin hareket puanı: ortalaması çıkarılıp karşıtlığına bölünmüş iki görüntünün mutlak farkı (× 10)."""
    a, b = onceki[m], simdi[m]
    if not len(a):
        return 0.0
    sa, sb = max(float(a.std()), 4.0), max(float(b.std()), 4.0)  # düz bölgede gürültü büyümesin diye en az 4
    return float(np.abs((b - b.mean()) / sb - (a - a.mean()) / sa).mean() * 10.0)


def esik_hesapla(puanlar: list[float]) -> dict:
    """Boştaki puanlardan eşik."""
    p = np.asarray(puanlar or [0.0], np.float32)
    ort, std = float(p.mean()), float(p.std())
    esik = max(ort + 4 * std, float(np.percentile(p, 95)) * 1.5) + PAY
    return {"ort": round(ort, 3), "std": round(std, 3), "esik": round(esik, 3), "n": int(len(p))}


class HareketBolgesi:
    def __init__(self, tanim: dict, pencere_sn: float = 2.0):
        self.tanim = tanim
        self.id, self.ad = tanim.get("id") or "", tanim.get("ad") or ""
        el = tanim.get("esik")
        kal = (tanim.get("kal") or {}).get("esik")
        self.esik = float(el) if el not in (None, "") else float(kal) if kal is not None else VARSAYILAN_ESIK
        self.kalibre = el not in (None, "") or kal is not None
        self.pencere_sn = float(pencere_sn)
        self.puanlar: deque = deque()
        self.maske = None
        self.son = 0.0

    def ekle(self, t: float, p: float) -> None:
        self.puanlar.append((t, p))
        while self.puanlar and t - self.puanlar[0][0] > self.pencere_sn:
            self.puanlar.popleft()
        self.son = p

    def ortanca(self) -> float:
        return float(np.median([p for _, p in self.puanlar])) if self.puanlar else 0.0

    def var(self) -> bool:
        return bool(self.puanlar) and self.ortanca() >= self.esik


class Hareket:
    """Bir kameranın bütün hareket bölgeleri. `guncelle(t, kare)` her karede çağrılabilir; ölçüm ARALIK_SN'de bir yapılır.
    Dönüş: hareket var mı (bölgelerden biri yeterli) | None (bölge yok)."""

    def __init__(self, tanimlar: list[dict], pencere_sn: float = 2.0):
        self.bolgeler = [HareketBolgesi(t, pencere_sn) for t in tanimlar or [] if len(t.get("poly") or []) >= 3]
        self.onceki: np.ndarray | None = None
        self.onceki_t: float | None = None
        self.durum: bool | None = None if not self.bolgeler else False

    def guncelle(self, t: float, fr: np.ndarray) -> bool | None:
        if not self.bolgeler:
            return None
        if self.onceki_t is not None and 0 <= t - self.onceki_t < ARALIK_SN - 1e-3:
            return self.durum
        g = kucult(fr)
        if self.onceki is not None and self.onceki.shape == g.shape:
            for b in self.bolgeler:
                if b.maske is None or b.maske.shape != g.shape:
                    b.maske = bolge_maskesi(b.tanim.get("poly"), g)
                if b.maske is not None:
                    b.ekle(t, puan(self.onceki, g, b.maske))
            self.durum = any(b.var() for b in self.bolgeler)
        self.onceki, self.onceki_t = g, t
        return self.durum

    def ozet(self) -> list[dict]:
        return [{"id": b.id, "ad": b.ad, "puan": round(b.ortanca(), 2), "esik": round(b.esik, 2), "var": b.var()} for b in self.bolgeler]


def kalibrasyon_puanlari(kareler: list[tuple[float, np.ndarray]], tanimlar: list[dict]) -> dict[str, list[float]]:
    """Kalibrasyon: (zaman, kare) listesinden her bölgenin ARALIK_SN aralıklı puanları."""
    out: dict[str, list[float]] = {}
    onceki, onceki_t, maskeler = None, None, {}
    for t, fr in kareler:
        if onceki_t is not None and t - onceki_t < ARALIK_SN - 1e-3:
            continue
        g = kucult(fr)
        if onceki is not None and onceki.shape == g.shape:
            for tn in tanimlar:
                if tn.get("id") not in maskeler:
                    maskeler[tn.get("id")] = bolge_maskesi(tn.get("poly"), g)
                m = maskeler[tn.get("id")]
                if m is not None:
                    out.setdefault(tn.get("id"), []).append(puan(onceki, g, m))
        onceki, onceki_t = g, t
    return out
