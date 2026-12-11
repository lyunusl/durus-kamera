"""Tanıtım klipleri (K1 arıza, K2 operatör yok) üzerinde motorun ölçümü. Studio gerekmez.

  python egitim/olc_klip.py [--debounce SN] [--klip k1|k2] [--cikti KLASOR]

Her klip için motorun kendi sınıflarıyla (egitim/dene_durum.py ile aynı yol):
  1. Lamba kalibrasyonu (kalibrasyon.lambalar'ın yaptığı gibi): lambaların bilinen durumda olduğu birkaç saniyelik
     karelerde, o anda yanan lambalar "yanık", öbürleri "sönük" (lamba.kalibrasyon_ornekleri + lamba.kalibre_et).
  2. Hareket kalibrasyonu ("boştayken kalibre et"): ayna dururken hareket.kalibrasyon_puanlari + hareket.esik_hesapla.
  3. Bütün klip izle.Izleyici'den geçer. Kişi tespiti algila.Algilayici ile (motor/modeller/durus-kisi.onnx), Duruş
     Algılama bloğu gibi saniyede bir kare (blok.ANALIZ_ARALIGI).
  4. Çizim uygulamanın kendi çizimiyle (kayit.ciz; kişiler kayit.gizle_kisiler ile bulanık, kisi_gizle varsayılan açık).
Çıktılar (KLASOR, varsayılan ../durus-kamera-klipler/olcum):
  <klip>-isaretli[-dbN].mp4   işaretli video (uygulamanın çizimi)
  <klip>-olcum[-dbN].json     ayar + kalibrasyon, durum parçaları, 0,2 sn'lik gözlem çizelgesi, özet
Bölgeler klibin kareleri incelenerek elle çizildi (0-1 koordinat). Kalibrasyon aynı klibin karelerinden yapılır; panelde
kullanıcının yapacağı da budur (kamerayı takınca lambaları bilinen durumda kalibre etmek).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
import time
from pathlib import Path

import cv2

sys.stdout.reconfigure(encoding="utf-8")
KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOK / "motor"))
sys.path.insert(0, str(KOK / "motor" / "deps"))

from durus_motor import hareket, katalog, lamba  # noqa: E402
from durus_motor.algila import Algilayici  # noqa: E402
from durus_motor.blok import ANALIZ_ARALIGI  # noqa: E402
from durus_motor.izle import Izleyici  # noqa: E402
from durus_motor.kayit import ciz, gizle_kisiler  # noqa: E402

KLIPLER = KOK.parent / "durus-kamera-klipler"


def kutu(x1, y1, x2, y2):
    return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]


# Bölgeler: klibin 1., 4,5., 7. ve 11. saniye kareleri ızgarayla incelenerek (kamera hafifçe kayıyor; kutular bu payı içerir).
AYARLAR = {
    "k1": {
        "video": KLIPLER / "k1-ariza.mp4",
        "ayar": {
            "ad": "TORNA-1",
            "lambalar": [
                {"id": "l1", "ad": "Kırmızı", "rol": "kirmizi", "poly": kutu(0.655, 0.035, 0.745, 0.165)},
                {"id": "l2", "ad": "Sarı", "rol": "sari", "poly": kutu(0.655, 0.195, 0.745, 0.285)},
                {"id": "l3", "ad": "Yeşil", "rol": "yesil", "poly": kutu(0.645, 0.300, 0.735, 0.395)},
            ],
            "hareket": [{"id": "h1", "ad": "Ayna", "poly": kutu(0.505, 0.470, 0.605, 0.640), "esik": None}],
            "operator": {"poly": kutu(0.33, 0.20, 0.56, 0.75)},
            "durus": {"debounce_sn": 5, "kapali_sn": 600},
        },
        "baslangic": "2026-12-10T08:47:13",
        # (bas, bit, o anda yanan lambalar): yeşil yanarken, sonra kırmızı yanarken
        "lamba_kal": [(0.5, 4.5, ["l3"]), (7.5, 11.5, ["l1"])],
        "bos": (7.5, 11.5),  # ayna duruyor
        "gorunen": "0-~5,5 sn yeşil lamba, ayna dönüyor; ~6 sn'den sonra kırmızı lamba, ayna duruyor; operatör hep yerinde",
    },
    "k2": {
        "video": KLIPLER / "k2-operator-yok.mp4",
        "ayar": {
            "ad": "TORNA-3",
            "lambalar": [
                {"id": "l1", "ad": "Kırmızı", "rol": "kirmizi", "poly": kutu(0.150, 0.080, 0.240, 0.180)},
                {"id": "l2", "ad": "Sarı", "rol": "sari", "poly": kutu(0.180, 0.170, 0.270, 0.265)},
                {"id": "l3", "ad": "Yeşil", "rol": "yesil", "poly": kutu(0.200, 0.270, 0.285, 0.360)},
            ],
            "hareket": [{"id": "h1", "ad": "Ayna", "poly": kutu(0.385, 0.490, 0.500, 0.720), "esik": None}],
            "operator": {"poly": kutu(0.42, 0.00, 0.88, 0.50)},
            "durus": {"debounce_sn": 5, "kapali_sn": 600},
        },
        "baslangic": "2026-12-10T14:22:40",
        # yeşil yanarken (ilk saniye), sonra sarı yanıp sönerken (yanık düzey en parlak çeyrekten)
        "lamba_kal": [(0.1, 1.2, ["l3"]), (4.0, 11.5, ["l2"])],
        "bos": (4.0, 11.5),
        "gorunen": "0-~1,5 sn yeşil lamba, ayna dönüyor; sonra sarı lamba ~2 Hz yanıp sönüyor, ayna duruyor; operatör ~6-7 sn'de çıkıyor",
    },
}


def kareler(video: Path, bas: float, bit: float) -> list[tuple[float, object]]:
    cap = cv2.VideoCapture(str(video))
    fps = cap.get(cv2.CAP_PROP_FPS)
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(round(bas * fps)))
    n = int(round(bas * fps))
    out = []
    while n < bit * fps:
        ok, fr = cap.read()
        if not ok:
            break
        out.append((n / fps, fr))
        n += 1
    cap.release()
    return out


def kalibre(k: dict) -> dict:
    """kalibrasyon.lambalar ve kalibrasyon.hareket_bolgeleri ile aynı hesap (panel modülleri kamera açtığı için doğrudan
    motorun işlevleri çağrılır)."""
    ayar = json.loads(json.dumps(k["ayar"]))
    for bas, bit, yanan in k["lamba_kal"]:
        kl = kareler(k["video"], bas, bit)
        ornek = lamba.kalibrasyon_ornekleri([f for _, f in kl], ayar["lambalar"])
        for lm in ayar["lambalar"]:
            yanik = lm["id"] in yanan
            if yanik and "acik" in (lm.get("kal") or {}):
                continue
            duzey = lamba.kalibre_et(ornek.get(lm["id"]) or [], yanik)
            kal = dict(lm.get("kal") or {})
            # aynı lambanın sönük düzeyi iki pencerede ölçülürse yüksek olanı (öbür lambanın parıltısı dahil) tutulur
            if not yanik and "kapali" in kal and float(kal["kapali"]["v"]) >= float(duzey["v"]):
                continue
            kal["acik" if yanik else "kapali"] = duzey
            lm["kal"] = kal
    bos = hareket.kalibrasyon_puanlari(kareler(k["video"], *k["bos"]), ayar["hareket"])
    for hb in ayar["hareket"]:
        hb["kal"] = hareket.esik_hesapla(bos[hb["id"]])
    return ayar


def olc(ad: str, debounce: float, cikti: Path, algilayici: Algilayici) -> dict:
    k = AYARLAR[ad]
    t0 = time.perf_counter()
    ayar = kalibre(k)
    ayar["durus"]["debounce_sn"] = debounce
    cap = cv2.VideoCapture(str(k["video"]))
    fps = cap.get(cv2.CAP_PROP_FPS)
    W, H = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    bas_zaman = dt.datetime.fromisoformat(k["baslangic"])
    iz = Izleyici(ayar, W, H, bas_zaman, None)
    ek = "" if debounce == katalog.VARSAYILAN["debounce_sn"] else f"-db{debounce:g}"
    ham_yol = cikti / f"{ad}-isaretli{ek}.avi"
    yazici = cv2.VideoWriter(str(ham_yol), cv2.VideoWriter_fourcc(*"MJPG"), fps, (W, H))
    parcalar: list[dict] = []
    cizelge: list[dict] = []
    tespitler: list[dict] = []
    kisiler, son_analiz = [], None
    n = 0
    while True:
        ok, fr = cap.read()
        if not ok:
            break
        t = n / fps
        n += 1
        if son_analiz is None or t - son_analiz >= ANALIZ_ARALIGI - 1e-3:
            son_analiz = t
            bulunan = algilayici.calistir(fr)
            kisiler = [d["b"] for d in bulunan]
            tespitler.append({"t": round(t, 3), "kisiler": bulunan})
        r = iz.adim(t, fr, kisiler)
        for p in r["biten"]:
            parcalar = [q for q in parcalar if q["kimlik"] != p["kimlik"]] + [p]
        parcalar += r["baslayan"]
        if r["baslayan"] or r["biten"] or not cizelge or t - cizelge[-1]["t"] >= 0.2 - 1e-6:
            g = r["gozlem"]
            cizelge.append({"t": round(t, 3), "durum": r["durum"], "neden": r["neden"], "ham": r.get("ham"),
                            "lambalar": {lm.ad: g["lambalar"].get(lm.id) for lm, _ in iz.lambalar},
                            "lamba_olcum": {lm.ad: lm.son_olcum for lm, _ in iz.lambalar},
                            "hareket": g.get("hareket"), "hareket_puan": {b["ad"]: b["puan"] for b in iz.hareket.ozet()},
                            "operator": g.get("operator"), "kisi": len(kisiler)})
        cizili = fr.copy()
        if iz.p["kisi_gizle"] and kisiler:
            gizle_kisiler(cizili, kisiler)
        ciz(cizili, ayar, r["gozlem"], r["durum"], f"{ayar['ad']} · {iz.an(t).strftime('%d.%m.%Y %H:%M:%S')}")
        yazici.write(cizili)
    cap.release()
    yazici.release()
    t_son = n / fps
    for p in iz.kapat(t_son):
        parcalar = [q for q in parcalar if q["kimlik"] != p["kimlik"]] + [p]
    parcalar.sort(key=lambda p: p["bas"])
    for p in parcalar:
        p["bas_sn"] = round((dt.datetime.fromisoformat(p["bas"]) - bas_zaman).total_seconds(), 1)
        p["bit_sn"] = round((dt.datetime.fromisoformat(p["bit"]) - bas_zaman).total_seconds(), 1) if p["bit"] else None
    # gösterilen (debounce'lu) durumun değiştiği anlar ve ham durumun ilk değiştiği anlar
    gosterilen, ham = [], []
    for c in cizelge:
        if not gosterilen or gosterilen[-1]["durum"] != c["durum"]:
            gosterilen.append({"t": c["t"], "durum": c["durum"], "neden": c["neden"]})
        if not ham or ham[-1]["ham"] != c["ham"]:
            ham.append({"t": c["t"], "ham": c["ham"]})
    operator = []
    for c in cizelge:
        if not operator or operator[-1]["operator"] != c["operator"]:
            operator.append({"t": c["t"], "operator": c["operator"]})
    mp4 = cikti / f"{ad}-isaretli{ek}.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(ham_yol), "-map_metadata", "-1", "-c:v", "libx264", "-crf", "16",
                    "-preset", "slow", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(mp4)], check=True)
    ham_yol.unlink()
    sonuc = {
        "klip": k["video"].name, "kare": n, "fps": fps, "sure_sn": round(t_son, 3), "boyut": [W, H],
        "debounce_sn": debounce, "debounce_varsayilan_sn": katalog.VARSAYILAN["debounce_sn"],
        "gorunen": k["gorunen"],
        "kalibrasyon_pencereleri": {"lamba": k["lamba_kal"], "hareket_bos": k["bos"]},
        "ayar": ayar,
        "parcalar": [{"durum": p["durum"], "neden": p["neden"], "ipucu": p["ipucu"], "bas": p["bas"], "bit": p["bit"],
                      "bas_sn": p["bas_sn"], "bit_sn": p["bit_sn"], "sure": p["sure"]} for p in parcalar],
        "gosterilen_durum": gosterilen, "ham_durum": ham, "operator_gozlemi": operator,
        "kisi_modeli": algilayici.ozet(), "kisi_tespitleri": tespitler,
        "cizelge": cizelge,
        "isleme_sn": round(time.perf_counter() - t0, 2),
        "video": mp4.name,
    }
    (cikti / f"{ad}-olcum{ek}.json").write_text(json.dumps(sonuc, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n== {ad} ({k['video'].name}), debounce {debounce:g} sn · {n} kare · {sonuc['isleme_sn']} sn")
    print("  görünen:", k["gorunen"])
    for lm in ayar["lambalar"]:
        print(f"  kalibrasyon {lm['ad']}: {lm.get('kal')}")
    print(f"  kalibrasyon ayna: {ayar['hareket'][0]['kal']}")
    print("  parçalar:", " | ".join(f"{p['bas_sn']}-{p['bit_sn']} sn {p['durum']} ({p['ipucu']})" for p in sonuc["parcalar"]))
    print("  ekranda gösterilen:", " → ".join(f"{g['t']:.1f} {g['durum']}" for g in gosterilen))
    print("  ham durum:", " → ".join(f"{h['t']:.1f} {h['ham']}" for h in ham))
    print("  operatör gözlemi:", " → ".join(f"{o['t']:.1f} {o['operator']}" for o in operator))
    print("  kişi sayısı (saniyede bir):", [len(d["kisiler"]) for d in tespitler])
    return sonuc


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--debounce", type=float, default=katalog.VARSAYILAN["debounce_sn"])
    ap.add_argument("--klip", choices=sorted(AYARLAR), action="append")
    ap.add_argument("--cikti", default=str(KLIPLER / "olcum"))
    a = ap.parse_args()
    cikti = Path(a.cikti)
    cikti.mkdir(parents=True, exist_ok=True)
    algilayici = Algilayici(str(KOK / "motor" / "modeller" / katalog.MODEL_DOSYASI))
    for ad in a.klip or sorted(AYARLAR):
        olc(ad, a.debounce, cikti, algilayici)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
