"""Bir kameranın izleyicisi: lambaları, hareket bölgelerini ve operatör bölgesini her ölçümde okur, durum makinesine verir.

Studio'daki Duruş Durum bloğu ve Studio dışındaki sınamalar (egitim/dene_durum.py) aynı sınıfı kullanır. Ölçüm akışın
zamanına göre ADIM_SN aralıkla yapılır; aradaki karelerde son sonuç yinelenir.
"""
from __future__ import annotations

import datetime as dt

import cv2
import numpy as np

from . import katalog, vardiya
from .durum import CevrimSayaci, DurumMakinesi, Girdi, ham_durum
from .hareket import Hareket
from .lamba import Lamba

ADIM_SN = 0.2


def operator_var(poly_px: np.ndarray | None, kisiler: list | None) -> bool | None:
    """Operatör bölgesinde kişi var mı: kişinin ayak noktası (kutunun alt ortası) ya da merkezi bölgedeyse.
    Bölge yoksa ya da kişi tespiti henüz yoksa None (bilinmiyor)."""
    if poly_px is None or kisiler is None:
        return None
    for b in kisiler:
        x1, y1, x2, y2 = (float(v) for v in b)
        for p in (((x1 + x2) / 2, y2 - 0.03 * (y2 - y1)), ((x1 + x2) / 2, (y1 + y2) / 2)):
            if cv2.pointPolygonTest(poly_px, p, False) >= 0:
                return True
    return False


class Izleyici:
    def __init__(self, ayar: dict, W: int, H: int, bas_zaman: dt.datetime, plan: dict | None = None):
        self.ayar = ayar
        self.p = katalog.ayarlar(ayar)
        self.W, self.H = W, H
        self.plan = plan
        self.lambalar: list[tuple[Lamba, str]] = []
        for lm in ayar.get("lambalar") or []:
            durum = katalog.lamba_durumu(lm)
            rol = katalog.LAMBA_ROLLERI.get(lm.get("rol") or "")
            if durum and rol and len(lm.get("poly") or []) >= 3:
                self.lambalar.append((Lamba(lm, W, H, rol["renkli"], self.p["lamba_tutma_sn"]), durum))
        self.hareket = Hareket(ayar.get("hareket") or [], self.p["hareket_pencere_sn"])
        op = (ayar.get("operator") or {}).get("poly") or []
        self.operator_poly = (np.asarray(op, np.float32) * np.array([W, H], np.float32)).astype(np.float32) if len(op) >= 3 else None
        self.makine = DurumMakinesi(bas_zaman, self.p["debounce_sn"])
        self.cevrim = CevrimSayaci(self.p["cevrim_en_az_sn"]) if self.p["cevrim"] else None
        self.karanlik_t: float | None = None
        self.son_t: float | None = None
        self.son: dict = {"durum": None, "neden": "", "baslayan": [], "biten": [], "gozlem": {}, "cevrim": None}
        self.sureler: dict[str, float] = {}
        self.cevrim_sayisi = 0

    def an(self, t: float) -> dt.datetime:
        return self.makine.an(t)

    def adim(self, t: float, fr: np.ndarray | None, kisiler: list | None = None) -> dict:
        """`fr` None: kamera görüntüsü yok. `kisiler`: kişi kutuları [[x1, y1, x2, y2], ...] ya da None (bilinmiyor)."""
        if self.son_t is not None and 0 <= t - self.son_t < ADIM_SN - 1e-3:
            return {**self.son, "baslayan": [], "biten": [], "cevrim": None}
        if self.son_t is not None and self.makine.durum is not None and t > self.son_t:
            self.sureler[self.makine.durum] = self.sureler.get(self.makine.durum, 0.0) + (t - self.son_t)
        self.son_t = t
        gozlem: dict = {"lambalar": {}, "hareket": {}, "operator": None}
        g = Girdi(kamera_var=fr is not None, vardiyada=vardiya.vardiyada(self.plan, self.an(t)), lamba_tanimli=bool(self.lambalar))
        cevrim = None
        if fr is not None:
            if self.lambalar:
                hsv = cv2.cvtColor(fr, cv2.COLOR_BGR2HSV)
                for lamba, durum in self.lambalar:
                    yanik = lamba.guncelle(hsv, t)
                    gozlem["lambalar"][lamba.id] = yanik
                    g.lambalar[durum] = g.lambalar.get(durum, False) or yanik
            g.hareket = self.hareket.guncelle(t, fr)
            gozlem["hareket"] = {b["id"]: b["var"] for b in self.hareket.ozet()}
            g.operator = operator_var(self.operator_poly, kisiler)
            gozlem["operator"] = g.operator
            if not any(g.lambalar.values()) and not g.hareket:
                if self.karanlik_t is None:
                    self.karanlik_t = t
                g.karanlik_sn = t - self.karanlik_t
            else:
                self.karanlik_t = None
            if self.cevrim is not None:
                cevrim = self.cevrim.adim(t, g.hareket)
                if cevrim:
                    self.cevrim_sayisi += 1
                    cevrim["zaman"] = self.an(t).isoformat(timespec="seconds")
        durum, neden = ham_durum(g, self.p["kapali_sn"])
        r = self.makine.adim(t, durum, neden)
        self.son = {"durum": r["durum"], "neden": r["neden"], "baslayan": r["baslayan"], "biten": r["biten"], "gozlem": gozlem,
                    "ham": durum, "cevrim": cevrim}
        return self.son

    def olcum(self, t: float) -> dict:
        """Son ölçümden beri durumların süresi ve o anki gözlem (30 sn'de bir panele)."""
        o = {"zaman": self.an(t).isoformat(timespec="seconds"), "durum": self.makine.durum, "neden": self.makine.neden,
             "sureler": {k: round(v, 1) for k, v in self.sureler.items()}, "cevrim": self.cevrim_sayisi,
             "hareket": self.hareket.ozet(),
             "lambalar": [{"id": lm.id, "ad": lm.ad, "rol": lm.rol, "v": lm.son_olcum["v"], "s": lm.son_olcum["s"],
                           "yanik": lm.yanik(t), "yanip_sonuyor": lm.yanip_sonuyor(), "kalibre": lm.kalibre} for lm, _ in self.lambalar],
             "parca": self.makine.suren(t)}
        self.sureler = {}
        self.cevrim_sayisi = 0
        return o

    def kapat(self, t: float) -> list[dict]:
        return self.makine.kapat(t)
