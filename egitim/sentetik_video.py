"""Sınama videosu üretir (yalnızca OpenCV; ücretli üretim yok): eski bir torna tezgâhı, üç lambalı ışık kulesi, dönen
ayna, görüntü gürültüsü, ışık titremesi ve operatör yerine basit bir insan biçimi.

  python egitim/sentetik_video.py [çıktı klasörü]

Yazdıkları (varsayılan çıktı: ornekler/):
  videolar/atolye.mp4        960×540, 15 kare/sn, 230 sn
  ayar/atolye.json           kamera ayarı: lamba, hareket ve operatör bölgeleri (0-1 koordinat)
  ../egitim/cikti/sentetik/atolye-gercek.json   zaman çizelgesi ve beklenen durumlar (gerçek değer)

Zaman çizelgesi (beklenen durum, debounce'suz):
    0- 40  yeşil lamba, ayna dönüyor, operatör var      → CALISIYOR (yeşil ışık)
   40- 60  lamba yok, ayna duruyor, operatör var         → BEKLIYOR  (operatör var)
   60- 75  kırmızı lamba, operatör yok                   → ARIZA
   75- 95  hepsi sönük, hareket yok, operatör yok         → DURUYOR
   95-115  sarı lamba yanıp sönüyor (1 Hz), operatör yok  → BEKLIYOR  (sarı ışık)
  115-145  lamba yok, ayna 6 sn dönüp 2 sn duruyor        → CALISIYOR (hareket; çevrim sayacı için atımlar)
  145-210  hepsi sönük, hareket yok, operatör yok; 145-165 arası güçlü ışık titremesi
           karanlık 145'te başlar; ayardaki kapali_sn = 30 → 145-175 DURUYOR, 175-210 KAPALI
  210-230  yeşil lamba, ayna dönüyor, operatör var      → CALISIYOR
Gerçek çevrimler: aynanın her dönüp durması (0-40 sürekli dönüş de bir atımdır); 210'da başlayan atım video bitince
kapanmaz. Bütün video boyunca hafif titreme (±%2) ve piksel gürültüsü vardır.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import cv2
import numpy as np

KOK = Path(__file__).resolve().parent.parent
W, H, FPS, SURE = 960, 540, 15, 230
BASLANGIC = "2026-12-01T08:00:00"

# (başlangıç, bitiş, beklenen durum, neden, yeşil, sarı, kırmızı, ayna, operatör, titreme)
# lamba: 0 sönük, 1 yanık, "yanip" 1 Hz yanıp sönme · ayna: 0 duruyor, 1 dönüyor, "atim" 6 sn dönüp 2 sn duruyor
CIZELGE = [
    (0, 40, "CALISIYOR", "yesil_isik", 1, 0, 0, 1, 1, 0),
    (40, 60, "BEKLIYOR", "operator_var", 0, 0, 0, 0, 1, 0),
    (60, 75, "ARIZA", "kirmizi_isik", 0, 0, 1, 0, 0, 0),
    (75, 95, "DURUYOR", "operator_yok", 0, 0, 0, 0, 0, 0),
    (95, 115, "BEKLIYOR", "sari_isik", 0, "yanip", 0, 0, 0, 0),
    (115, 145, "CALISIYOR", "hareket", 0, 0, 0, "atim", 0, 0),
    (145, 165, "DURUYOR", "operator_yok", 0, 0, 0, 0, 0, 1),
    (165, 175, "DURUYOR", "operator_yok", 0, 0, 0, 0, 0, 0),
    (175, 210, "KAPALI", "isiklar_sonuk", 0, 0, 0, 0, 0, 0),
    (210, 230, "CALISIYOR", "yesil_isik", 1, 0, 0, 1, 1, 0),
]
KAPALI_SN = 30

# yerleşim (piksel)
AYNA = (300, 300, 72)                 # merkez x, y, yarıçap
LAMBALAR = {"kirmizi": (820, 120), "sari": (820, 170), "yesil": (820, 220)}  # merkezler; yarıçap 20
LAMBA_R = 20
SONUK = {"kirmizi": (38, 40, 70), "sari": (40, 70, 78), "yesil": (40, 70, 42)}       # BGR
YANIK = {"kirmizi": (40, 40, 245), "sari": (30, 210, 250), "yesil": (60, 235, 70)}
OPERATOR_BOLGESI = (500, 200, 720, 500)  # x1, y1, x2, y2


def satir(t: float):
    for s in CIZELGE:
        if s[0] <= t < s[1]:
            return s
    return CIZELGE[-1]


def lamba_yanik(deger, t: float) -> bool:
    if deger == "yanip":
        return (t % 1.0) < 0.5
    return bool(deger)


def ayna_donuyor(deger, t: float, bas: float) -> bool:
    if deger == "atim":
        return ((t - bas) % 8.0) < 6.0
    return bool(deger)


def zemin(rng: np.random.Generator) -> np.ndarray:
    """Atölye arka planı: duvar, zemin, tezgâh gövdesi, ışık kulesinin direği."""
    fr = np.zeros((H, W, 3), np.uint8)
    fr[:] = (52, 56, 60)
    fr[380:] = (38, 40, 42)
    doku = rng.normal(0, 6, (H, W, 1)).astype(np.float32)
    fr = np.clip(fr.astype(np.float32) + cv2.GaussianBlur(doku, (0, 0), 3)[:, :, None], 0, 255).astype(np.uint8)
    cv2.rectangle(fr, (150, 220), (470, 400), (70, 84, 92), -1)      # tezgâh gövdesi
    cv2.rectangle(fr, (150, 220), (470, 232), (90, 104, 112), -1)
    cv2.rectangle(fr, (180, 400), (230, 470), (55, 60, 64), -1)      # ayaklar
    cv2.rectangle(fr, (400, 400), (450, 470), (55, 60, 64), -1)
    cv2.rectangle(fr, (812, 240), (828, 420), (70, 70, 70), -1)      # ışık kulesi direği
    cv2.rectangle(fr, (796, 92), (844, 246), (30, 30, 30), -1)       # kule gövdesi
    for x in range(0, W, 120):                                       # duvar panelleri
        cv2.line(fr, (x, 0), (x, 380), (46, 50, 54), 2)
    return fr


def ayna_ciz(fr: np.ndarray, aci: float) -> None:
    x, y, r = AYNA
    cv2.circle(fr, (x, y), r, (120, 126, 130), -1, cv2.LINE_AA)
    cv2.circle(fr, (x, y), r, (60, 64, 66), 3, cv2.LINE_AA)
    for k in range(3):  # üç çene
        a = aci + k * 2 * math.pi / 3
        x2, y2 = int(x + 0.85 * r * math.cos(a)), int(y + 0.85 * r * math.sin(a))
        cv2.line(fr, (x, y), (x2, y2), (40, 44, 46), 12, cv2.LINE_AA)
        cv2.circle(fr, (x2, y2), 9, (200, 205, 210), -1, cv2.LINE_AA)
    cv2.circle(fr, (x, y), 14, (30, 32, 34), -1, cv2.LINE_AA)
    # dönerken görünen işaret (boya lekesi)
    cv2.circle(fr, (int(x + 0.5 * r * math.cos(aci + 1)), int(y + 0.5 * r * math.sin(aci + 1))), 8, (40, 160, 230), -1, cv2.LINE_AA)


def lambalar_ciz(fr: np.ndarray, durum: dict) -> None:
    isik = np.zeros_like(fr, np.float32)
    for ad, (x, y) in LAMBALAR.items():
        yanik = durum[ad]
        cv2.circle(fr, (x, y), LAMBA_R, YANIK[ad] if yanik else SONUK[ad], -1, cv2.LINE_AA)
        if yanik:
            cv2.circle(fr, (x - 6, y - 6), 6, (235, 245, 250), -1, cv2.LINE_AA)  # parlama
            cv2.circle(isik, (x, y), LAMBA_R + 6, YANIK[ad], -1, cv2.LINE_AA)
    if isik.any():
        fr[:] = np.clip(fr.astype(np.float32) + 0.35 * cv2.GaussianBlur(isik, (0, 0), 8), 0, 255).astype(np.uint8)


def operator_ciz(fr: np.ndarray, t: float) -> list[float]:
    """Basit insan biçimi (baş, gövde, kollar, bacaklar); hafifçe sallanır. Dönüş: kutusu [x1, y1, x2, y2]."""
    cx = int(610 + 12 * math.sin(t * 0.7))
    ust = 250
    cv2.ellipse(fr, (cx, ust + 22), (18, 22), 0, 0, 360, (120, 150, 190), -1, cv2.LINE_AA)        # baş
    cv2.rectangle(fr, (cx - 30, ust + 46), (cx + 30, ust + 150), (150, 90, 40), -1)               # tulum
    cv2.line(fr, (cx - 30, ust + 56), (cx - 52, ust + 130), (150, 90, 40), 14, cv2.LINE_AA)       # kollar
    cv2.line(fr, (cx + 30, ust + 56), (cx + 50, ust + 128), (150, 90, 40), 14, cv2.LINE_AA)
    cv2.rectangle(fr, (cx - 26, ust + 150), (cx - 6, ust + 232), (90, 60, 30), -1)                # bacaklar
    cv2.rectangle(fr, (cx + 6, ust + 150), (cx + 26, ust + 232), (90, 60, 30), -1)
    cv2.rectangle(fr, (cx - 30, ust + 228), (cx - 2, ust + 240), (25, 25, 25), -1)                # ayakkabılar
    cv2.rectangle(fr, (cx + 2, ust + 228), (cx + 30, ust + 240), (25, 25, 25), -1)
    return [cx - 56.0, float(ust), cx + 56.0, float(ust + 240)]


def poli(x1, y1, x2, y2) -> list[list[float]]:
    return [[round(x1 / W, 4), round(y1 / H, 4)], [round(x2 / W, 4), round(y1 / H, 4)], [round(x2 / W, 4), round(y2 / H, 4)],
            [round(x1 / W, 4), round(y2 / H, 4)]]


def kamera_ayari() -> dict:
    lambalar = []
    for i, (ad, (x, y)) in enumerate(LAMBALAR.items()):
        r = LAMBA_R - 2
        lambalar.append({"id": f"l{i + 1}", "ad": {"kirmizi": "Kırmızı", "sari": "Sarı", "yesil": "Yeşil"}[ad], "rol": ad,
                         "poly": poli(x - r, y - r, x + r, y + r)})
    x, y, r = AYNA
    return {
        "ad": "Torna 1 (sentetik)",
        "kamera": {"tur": "dosya", "yol": "videolar/atolye.mp4", "baslangic": BASLANGIC},
        "lambalar": lambalar,
        "hareket": [{"id": "h1", "ad": "Ayna", "poly": poli(x - r, y - r, x + r, y + r), "esik": None}],
        "operator": {"poly": poli(*OPERATOR_BOLGESI)},
        "durus": {"debounce_sn": 5, "kapali_sn": KAPALI_SN, "cevrim": True, "cevrim_en_az_sn": 2},
    }


def uret(cikti: Path) -> dict:
    rng = np.random.default_rng(7)
    taban = zemin(rng)
    (cikti / "videolar").mkdir(parents=True, exist_ok=True)
    (cikti / "ayar").mkdir(parents=True, exist_ok=True)
    yol = cikti / "videolar" / "atolye.mp4"
    yaz = cv2.VideoWriter(str(yol), cv2.VideoWriter_fourcc(*"mp4v"), FPS, (W, H))
    aci = 0.0
    kisiler, cevrimler = [], []
    gurultuler = [rng.normal(0, 3.0, (H, W, 3)).astype(np.float32) for _ in range(24)]  # hız için hazır gürültü
    onceki_donuyor, atim_bas = False, None
    for n in range(SURE * FPS):
        t = n / FPS
        s = satir(t)
        bas, _, _, _, yesil, sari, kirmizi, ayna, op, titreme = s
        donuyor = ayna_donuyor(ayna, t, bas)
        if donuyor:
            aci += 2 * math.pi * 1.0 / FPS  # saniyede bir tur
        if donuyor and not onceki_donuyor:
            atim_bas = t
        if not donuyor and onceki_donuyor and atim_bas is not None:  # her hareket atımı (sürekli dönüşün bitişi de)
            cevrimler.append({"bas": round(atim_bas, 2), "bit": round(t, 2)})
        onceki_donuyor = donuyor
        fr = taban.copy()
        ayna_ciz(fr, aci)
        lambalar_ciz(fr, {"yesil": lamba_yanik(yesil, t), "sari": lamba_yanik(sari, t), "kirmizi": lamba_yanik(kirmizi, t)})
        kutu = operator_ciz(fr, t) if op else None
        if kutu and n % FPS == 0:
            kisiler.append({"t": t, "b": kutu})
        k = 1.0 + 0.02 * math.sin(2 * math.pi * 3.3 * t) + rng.normal(0, 0.005)
        if titreme:
            k += 0.12 * math.sin(2 * math.pi * 7.0 * t) + rng.normal(0, 0.03)
        gurultu = gurultuler[int(rng.integers(len(gurultuler)))]
        fr = np.clip(fr.astype(np.float32) * k + gurultu, 0, 255).astype(np.uint8)
        yaz.write(fr)
    yaz.release()
    ayar = kamera_ayari()
    (cikti / "ayar" / "atolye.json").write_text(json.dumps(ayar, ensure_ascii=False, indent=1), encoding="utf-8")
    gercek = {
        "video": "videolar/atolye.mp4", "fps": FPS, "sure": SURE, "baslangic": BASLANGIC, "kapali_sn": KAPALI_SN,
        "cizelge": [{"bas": s[0], "bit": s[1], "durum": s[2], "neden": s[3], "operator": bool(s[8])} for s in CIZELGE],
        "cevrimler": cevrimler,
        "operator_kutulari": kisiler,
    }
    return gercek


def main() -> None:
    cikti = Path(sys.argv[1]) if len(sys.argv) > 1 else KOK / "ornekler"
    gercek = uret(cikti)
    gyol = KOK / "egitim" / "cikti" / "sentetik" / "atolye-gercek.json"
    gyol.parent.mkdir(parents=True, exist_ok=True)
    gyol.write_text(json.dumps(gercek, ensure_ascii=False, indent=1), encoding="utf-8")
    # örnek kamera ayarı kalibre edilmiş gelsin (panelde ve Studio'da hazır çalışsın): dene_durum'un kalibrasyonuyla
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import dene_durum

    dene_durum.VIDEO = cikti / "videolar" / "atolye.mp4"
    ayar_yol = cikti / "ayar" / "atolye.json"
    ayar = dene_durum.kalibre(json.loads(ayar_yol.read_text(encoding="utf-8")), float(FPS))
    ayar_yol.write_text(json.dumps(ayar, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"video: {cikti / 'videolar' / 'atolye.mp4'}\nayar: {cikti / 'ayar' / 'atolye.json'}\ngerçek değer: {gyol}")


if __name__ == "__main__":
    main()
