"""Makine durum makinesi: lamba, hareket ve operatör bilgisinden durumu bulur, kısa titremeleri süzer ve durum
parçalarını (segment) kaydeder. Ayrıca deneysel çevrim sayacı.

Akış her analizde:  Girdi → ham_durum() → DurumMakinesi.adim() (debounce) → segment başladı / bitti
"""
from __future__ import annotations

import datetime as dt
import secrets
from dataclasses import dataclass, field

from . import katalog


@dataclass
class Girdi:
    """Bir andaki gözlem. None: o bilgi yok (ör. hareket bölgesi çizilmemiş, operatör bölgesi yok)."""
    kamera_var: bool = True
    vardiyada: bool = True
    lambalar: dict = field(default_factory=dict)   # {durum adı: yanık mı} (aynı durumu gösteren lambalardan biri yeterli)
    lamba_tanimli: bool = False                     # en az bir lamba çizilmiş mi
    hareket: bool | None = None
    operator: bool | None = None
    karanlik_sn: float = 0.0                        # bütün lambalar sönük ve hareket yok: kaç saniyedir


def ham_durum(g: Girdi, kapali_sn: float = katalog.VARSAYILAN["kapali_sn"]) -> tuple[str, str]:
    """Bir andaki gözlemden (debounce'suz) durum ve neden ipucu. Öncelik (ilk tutan kazanır):

      1. kamera görüntüsü yok                          → BILINMIYOR  (kamera_yok)
      2. vardiya dışı                                  → KAPALI      (vardiya_disi)
      3. kırmızı lamba (ya da ARIZA'ya eşlenen lamba)  → ARIZA       (kirmizi_isik)
      4. yeşil lamba (ya da ÇALIŞIYOR'a eşlenen)       → CALISIYOR   (yesil_isik)
      5. sarı lamba (ya da BEKLİYOR'a eşlenen)         → BEKLIYOR    (sari_isik)
      6. KAPALI'ya eşlenen özel lamba                  → KAPALI      (ozel_isik)
      7. hareket var                                   → CALISIYOR   (hareket)
      8. operatör yerinde (hareket yok)                → BEKLIYOR    (operator_var)
      9. en az bir lamba çizilmiş, hepsi sönük, hareket yok ve bu `kapali_sn` saniyedir sürüyor
                                                       → KAPALI      (isiklar_sonuk)
     10. geri kalan                                    → DURUYOR     (operator_yok: operatör bölgesi var ve boş;
                                                                      hareket_yok: operatör bilinmiyor)

    Lambalar harekete üstündür: makinenin kendi ışığı açık bir bildirimdir; hareket ise kameradan çıkarımdır. Kırmızı
    yeşile üstündür (ikisi birden yanıyorsa makine arıza bildiriyordur). Mavi ve beyaz lamba, ayarda eşlendiği durumun
    sırasına girer.
    """
    if not g.kamera_var:
        return "BILINMIYOR", "kamera_yok"
    if not g.vardiyada:
        return "KAPALI", "vardiya_disi"
    lm = g.lambalar or {}
    if lm.get("ARIZA"):
        return "ARIZA", "kirmizi_isik"
    if lm.get("CALISIYOR"):
        return "CALISIYOR", "yesil_isik"
    if lm.get("BEKLIYOR"):
        return "BEKLIYOR", "sari_isik"
    if lm.get("KAPALI"):
        return "KAPALI", "ozel_isik"
    if g.hareket:
        return "CALISIYOR", "hareket"
    if g.operator:
        return "BEKLIYOR", "operator_var"
    if g.lamba_tanimli and g.karanlik_sn >= kapali_sn:
        return "KAPALI", "isiklar_sonuk"
    return "DURUYOR", "operator_yok" if g.operator is False else "hareket_yok"


def _iso(an: dt.datetime) -> str:
    return an.isoformat(timespec="seconds")


class DurumMakinesi:
    """Ham durumları süzer: yeni durum en az `debounce_sn` sürmeden geçilmez. Geçişte yeni parçanın başlangıcı, yeni
    durumun ilk görüldüğü andır (geriye dönük): parça sınırları debounce kadar gecikmez.

    İlk gözlem doğrudan geçerli durum olur. `adim` dönüşü: {"durum", "neden", "baslayan": [parça], "biten": [parça]}.
    Parça: {"kimlik", "durum", "neden", "bas", "bit" (açıksa None), "sure"} (zamanlar ISO, sure saniye).
    """

    def __init__(self, bas_zaman: dt.datetime, debounce_sn: float = katalog.VARSAYILAN["debounce_sn"]):
        self.bas_zaman = bas_zaman
        self.debounce_sn = float(debounce_sn)
        self.durum: str | None = None
        self.neden = ""
        self.parca: dict | None = None
        self.parca_t = 0.0
        self.aday: str | None = None
        self.aday_neden = ""
        self.aday_t = 0.0

    def an(self, t: float) -> dt.datetime:
        return self.bas_zaman + dt.timedelta(seconds=t)

    def _ac(self, durum: str, neden: str, t: float) -> dict:
        self.durum, self.neden, self.parca_t = durum, neden, t
        self.parca = {"kimlik": secrets.token_hex(6), "durum": durum, "neden": neden, "ipucu": katalog.IPUCLARI.get(neden, neden),
                      "bas": _iso(self.an(t)), "bit": None, "sure": 0.0}
        return dict(self.parca)

    def _kapat(self, t: float) -> dict | None:
        if self.parca is None:
            return None
        p = {**self.parca, "bit": _iso(self.an(t)), "sure": round(max(0.0, t - self.parca_t), 1)}
        self.parca = None
        return p

    def adim(self, t: float, durum: str, neden: str) -> dict:
        out = {"baslayan": [], "biten": []}
        if self.durum is None:
            out["baslayan"].append(self._ac(durum, neden, t))
        elif durum == self.durum:
            self.aday = None
            if neden != self.neden and self.parca is not None and neden:
                self.neden = neden  # aynı durumda neden değişti (ör. sarı ışık → operatör var): parça sürer, ipucu güncellenir
                self.parca["neden"], self.parca["ipucu"] = neden, katalog.IPUCLARI.get(neden, neden)
        else:
            if durum != self.aday:
                self.aday, self.aday_neden, self.aday_t = durum, neden, t
            if t - self.aday_t >= self.debounce_sn - 1e-6:
                biten = self._kapat(self.aday_t)
                if biten:
                    out["biten"].append(biten)
                out["baslayan"].append(self._ac(self.aday, self.aday_neden, self.aday_t))
                self.aday = None
        out["durum"], out["neden"] = self.durum, self.neden
        return out

    def suren(self, t: float) -> dict | None:
        if self.parca is None:
            return None
        return {**self.parca, "sure": round(max(0.0, t - self.parca_t), 1)}

    def kapat(self, t: float) -> list[dict]:
        p = self._kapat(t)
        return [p] if p else []


class CevrimSayaci:
    """Deneysel: hareketin açık-kapalı atımlarını sayar. Hareket en az `en_az_sn` sürüp en az `ara_sn` durunca bir çevrim.
    Sürekli dönen makinede (hareket hiç kesilmiyor) çevrim sayılmaz."""

    def __init__(self, en_az_sn: float = 2.0, ara_sn: float = 1.0):
        self.en_az_sn, self.ara_sn = float(en_az_sn), float(ara_sn)
        self.acik_t: float | None = None
        self.kapali_t: float | None = None
        self.sayi = 0

    def adim(self, t: float, hareket: bool | None) -> dict | None:
        """Bir çevrim tamamlandıysa {"sure": atımın süresi} döner."""
        if hareket:
            if self.acik_t is None:
                self.acik_t = t
            self.kapali_t = None
            return None
        if self.acik_t is None:
            return None
        if self.kapali_t is None:
            self.kapali_t = t
        if t - self.kapali_t >= self.ara_sn:
            sure = self.kapali_t - self.acik_t
            self.acik_t = self.kapali_t = None
            if sure >= self.en_az_sn:
                self.sayi += 1
                return {"sure": round(sure, 1)}
        return None
