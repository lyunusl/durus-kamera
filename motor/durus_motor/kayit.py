"""Görüntüyü işaretler, durum parçalarını ve ölçümleri panelin okuyacağı kuyruk klasörüne bırakır.

Kuyruk: <veri>/kuyruk/*.json  ·  kareler: <veri>/cikti/<kamera>/
Kayıt türleri: parca (durum parçası; açılışta "bit": null, kapanışta dolu), olcum (30 sn'de bir özet), cevrim (deneysel
çevrim sayacı), nabiz (sahne çalışıyor), hata, bitti. Panel kapalıyken de çalışır; panel açılınca kuyruğu sırayla alır.

Kaydedilen her karede (Kontrol Odası karesi, parça başlangıç karesi) kişiler bulanıklaştırılır (kamera ayarında
kapatılmadıysa). Klip kaydedilmez.
"""
from __future__ import annotations

import json
import os
import time

import cv2
import numpy as np

from . import katalog

try:
    from PIL import Image, ImageDraw, ImageFont
except Exception:  # Studio'da Pillow yoksa yazılar OpenCV ile, Türkçe harfler sadeleştirilerek çizilir
    Image = None

_SADE = str.maketrans("çğıöşüÇĞİÖŞÜ–·", "cgiosuCGIOSU-.")
_FONT: dict = {}
SON_KARE_SN = 1.0   # kameranın son işaretli karesi bu aralıkla yazılır (Kontrol Odası)
LAMBA_RENK = {"yesil": (80, 200, 60), "sari": (0, 200, 250), "kirmizi": (60, 60, 230), "mavi": (230, 140, 40), "beyaz": (235, 235, 235)}
HAREKET_RENK = (0, 179, 245)   # kehribar (BGR)
OPERATOR_RENK = (220, 190, 120)


def _bgr(hex_renk: str) -> tuple[int, int, int]:
    h = hex_renk.lstrip("#")
    return int(h[4:6], 16), int(h[2:4], 16), int(h[0:2], 16)


def _font(boyut: int):
    if boyut not in _FONT:
        for ad in ("seguisb.ttf", "segoeuib.ttf", "arialbd.ttf", "arial.ttf"):
            try:
                _FONT[boyut] = ImageFont.truetype(os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts", ad), boyut)
                break
            except OSError:
                continue
        else:
            _FONT[boyut] = ImageFont.load_default()
    return _FONT[boyut]


def kuyruga_birak(veri: str, kod: str, kayit: dict, ek: str = "h") -> None:
    """Panelin okuduğu kuyruğa tek kayıt bırakır (yarım dosya okunmasın diye yer değiştirerek)."""
    klasor = os.path.join(veri, "kuyruk")
    os.makedirs(klasor, exist_ok=True)
    ad = f"{time.time_ns():020d}_{kod}_{ek}"
    gecici = os.path.join(klasor, ad + ".tmp")
    with open(gecici, "w", encoding="utf-8") as f:
        json.dump(kayit, f, ensure_ascii=False)
    os.replace(gecici, os.path.join(klasor, ad + ".json"))


def gizle_kisiler(fr: np.ndarray, kisiler: list) -> None:
    """Kişi kutularını (biraz genişletilerek) pikselleştirip bulanıklaştırır. `fr` yerinde değişir."""
    H, W = fr.shape[:2]
    for b in kisiler or []:
        x1, y1, x2, y2 = (float(v) for v in b)
        px, py = 0.08 * (x2 - x1), 0.08 * (y2 - y1)
        x1, y1 = max(0, int(x1 - px)), max(0, int(y1 - py))
        x2, y2 = min(W, int(x2 + px)), min(H, int(y2 + py))
        if x2 - x1 < 2 or y2 - y1 < 2:
            continue
        bolge = fr[y1:y2, x1:x2]
        kucuk = cv2.resize(bolge, (max(1, (x2 - x1) // 16), max(1, (y2 - y1) // 16)), interpolation=cv2.INTER_AREA)
        fr[y1:y2, x1:x2] = cv2.GaussianBlur(cv2.resize(kucuk, (x2 - x1, y2 - y1), interpolation=cv2.INTER_NEAREST), (0, 0), 3)


def _poly(poly, W: int, H: int) -> np.ndarray:
    return (np.asarray(poly, np.float32) * np.array([W, H], np.float32)).astype(np.int32)


def ciz(fr: np.ndarray, ayar: dict, gozlem: dict, durum: str, alt: str) -> np.ndarray:
    """Lambaları (yanıksa dolu çerçeve), hareket ve operatör bölgelerini ve üstte durum şeridini çizer. `fr` yerinde
    değişir. gozlem: {"lambalar": {id: yanık}, "hareket": {id: var}, "operator": bool | None}."""
    H, W = fr.shape[:2]
    etiketler = []
    for lm in ayar.get("lambalar") or []:
        if len(lm.get("poly") or []) < 3:
            continue
        renk = LAMBA_RENK.get(lm.get("rol"), (200, 200, 200))
        p = _poly(lm["poly"], W, H)
        yanik = (gozlem.get("lambalar") or {}).get(lm.get("id"))
        cv2.polylines(fr, [p], True, renk, 4 if yanik else 1, cv2.LINE_AA)
    for hb in ayar.get("hareket") or []:
        if len(hb.get("poly") or []) < 3:
            continue
        var = (gozlem.get("hareket") or {}).get(hb.get("id"))
        p = _poly(hb["poly"], W, H)
        cv2.polylines(fr, [p], True, HAREKET_RENK, 3 if var else 1, cv2.LINE_AA)
    op = ayar.get("operator") or {}
    if len(op.get("poly") or []) >= 3:
        cv2.polylines(fr, [_poly(op["poly"], W, H)], True, OPERATOR_RENK, 3 if gozlem.get("operator") else 1, cv2.LINE_AA)
    d = katalog.DURUMLAR.get(durum or "BILINMIYOR", katalog.DURUMLAR["BILINMIYOR"])
    cv2.rectangle(fr, (0, 0), (W, 8), _bgr(d["renk"]), -1)
    etiketler.append((12, 16, d["ad"].upper(), _bgr(d["renk"]), (16, 16, 16), 22))
    etiketler.append((12, H - 34, alt, (20, 17, 14), (225, 232, 240), 15))
    return _yazilar(fr, etiketler)


def _yazilar(fr: np.ndarray, etiketler: list) -> np.ndarray:
    if Image is None:
        for x, y, metin, zemin, yazi, boyut in etiketler:
            m = metin.translate(_SADE)
            (w, h), _ = cv2.getTextSize(m, cv2.FONT_HERSHEY_SIMPLEX, boyut / 30, 1)
            cv2.rectangle(fr, (x, y), (x + w + 12, y + h + 12), zemin, -1)
            cv2.putText(fr, m, (x + 6, y + h + 5), cv2.FONT_HERSHEY_SIMPLEX, boyut / 30, yazi, 1, cv2.LINE_AA)
        return fr
    im = Image.fromarray(cv2.cvtColor(fr, cv2.COLOR_BGR2RGB))
    cz = ImageDraw.Draw(im)
    for x, y, metin, zemin, yazi, boyut in etiketler:
        if not metin:
            continue
        f = _font(boyut)
        l, t, r, b = cz.textbbox((0, 0), metin, font=f)
        w, h = r - l, b - t
        x = min(max(4, x), max(4, im.size[0] - w - 18))
        cz.rounded_rectangle([x, y, x + w + 14, y + h + 10], radius=4, fill=zemin[::-1])
        cz.text((x + 7, y + 4 - t), metin, font=f, fill=yazi[::-1])
    fr[:] = cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR)
    return fr


class Kayitci:
    """Bir kameranın kuyruk ve kare yazıcısı."""

    def __init__(self, veri: str, kod: str, kamera_ad: str):
        self.kod, self.kamera_ad = kod, kamera_ad
        self.kosu = ""  # çalıştırmanın numarası (blok yazar): panel kayıtları koşuya göre ayırır
        self.cikti = os.path.join(veri, "cikti", kod)
        self.kuyruk = os.path.join(veri, "kuyruk")
        os.makedirs(self.cikti, exist_ok=True)
        os.makedirs(self.kuyruk, exist_ok=True)
        self.sayac = 0
        self.son_kare_ani = 0.0

    def _birak(self, kayit: dict) -> None:
        self.sayac += 1
        if self.kosu:
            kayit = {**kayit, "kosu": self.kosu}
        ad = f"{time.time_ns():020d}_{self.kod}_{self.sayac:05d}"
        gecici = os.path.join(self.kuyruk, ad + ".tmp")
        with open(gecici, "w", encoding="utf-8") as f:
            json.dump(kayit, f, ensure_ascii=False)
        os.replace(gecici, os.path.join(self.kuyruk, ad + ".json"))

    def son_kare(self, cizili: np.ndarray, zorla: bool = False) -> None:
        """Kameranın son işaretli karesi (Kontrol Odası karosu)."""
        simdi = time.monotonic()
        if not zorla and simdi - self.son_kare_ani < SON_KARE_SN:
            return
        self.son_kare_ani = simdi
        ok, jpg = cv2.imencode(".jpg", cizili, [cv2.IMWRITE_JPEG_QUALITY, 78])
        if not ok:
            return
        gecici = os.path.join(self.cikti, "son_kare.tmp")
        try:
            with open(gecici, "wb") as f:
                f.write(jpg.tobytes())
            os.replace(gecici, os.path.join(self.cikti, "son_kare.jpg"))
        except OSError:  # panel dosyayı o anda okuyor olabilir: bir sonraki karede yeniden denenir
            pass

    def parca(self, p: dict, cizili: np.ndarray | None = None) -> None:
        """Durum parçası. Açılışta (bit None) işaretli kare de kaydedilir."""
        kare = None
        if cizili is not None and p.get("bit") is None:
            taban = f"{p['bas'].replace('-', '').replace(':', '').replace('T', '_')}_{p['kimlik']}"
            if cv2.imwrite(os.path.join(self.cikti, taban + ".jpg"), cizili, [cv2.IMWRITE_JPEG_QUALITY, 80]):
                kare = f"{self.kod}/{taban}.jpg"
        kayit = {"tur": "parca", "kamera": self.kod, "kamera_ad": self.kamera_ad, **p}
        if kare:
            kayit["kare"] = kare
        self._birak(kayit)

    def cevrim(self, zaman: str, sure: float) -> None:
        self._birak({"tur": "cevrim", "kamera": self.kod, "zaman": zaman, "sure": sure})

    def olcum(self, o: dict) -> None:
        if os.path.exists(os.path.join(self.cikti, "son_kare.jpg")):
            o["son_kare"] = f"{self.kod}/son_kare.jpg"
        self._birak({"tur": "olcum", "kamera": self.kod, "kamera_ad": self.kamera_ad, **o})

    def nabiz(self, n: int, durum: str | None) -> None:
        self._birak({"tur": "nabiz", "kamera": self.kod, "kare": n, "durum": durum})

    def bitir(self, kalan: list[dict], bitti_isareti: bool = True) -> None:
        """Akış bitti: açık parçanın kapanışını ve 'bitti' işaretini bırakır."""
        for p in kalan:
            self.parca(p)
        if bitti_isareti:
            self._birak({"tur": "bitti", "kamera": self.kod})
