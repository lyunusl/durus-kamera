"""Motor sınaması: sentetik atölye videosunu (egitim/sentetik_video.py) motorun kendi sınıflarıyla işler ve zaman
çizelgesindeki gerçek değerle karşılaştırır. Studio gerekmez.

  python egitim/dene_durum.py [--model]

Adımlar:
  1. Lamba kalibrasyonu: hepsi sönükken (75-80 sn) sönük düzey, her lamba yanarken yanık düzey (lamba.kalibre_et).
  2. Hareket kalibrasyonu: ayna dururken (45-55 sn) "boştayken kalibre et" (hareket.esik_hesapla).
  3. Bütün video izleyiciden (izle.Izleyici) geçer. Operatör: videodaki insan biçiminin kutusu (kusursuz kişi tespiti
     varsayılır; bu sınama kişi modelini değil durum mantığını ölçer). --model verilirse kişi modeli de saniyede bir
     karede çalıştırılır ve insan biçimini kaç karede bulduğu ayrıca yazılır.
Ölçütler: durum-zaman uyumu (kaydedilen parçalardan; 0,2 sn adımlarla aynı durumda geçen sürenin oranı) en az %90; her gerçek durum geçişi motorda
debounce + 1 sn içinde görülmeli. Çevrim sayısı da yazılır (deneysel, ölçüt değil).
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import time
from pathlib import Path

import cv2

KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOK / "motor"))
sys.path.insert(0, str(KOK / "motor" / "deps"))

from durus_motor import hareket, lamba  # noqa: E402
from durus_motor.izle import Izleyici  # noqa: E402

VIDEO = KOK / "ornekler" / "videolar" / "atolye.mp4"
AYAR = KOK / "ornekler" / "ayar" / "atolye.json"
GERCEK = KOK / "egitim" / "cikti" / "sentetik" / "atolye-gercek.json"
SONUC = KOK / "egitim" / "cikti" / "dene_durum.json"


def kareler(bas: float, bit: float, fps: float):
    cap = cv2.VideoCapture(str(VIDEO))
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(bas * fps))
    n = int(bas * fps)
    out = []
    while n < bit * fps:
        ok, fr = cap.read()
        if not ok:
            break
        out.append((n / fps, fr))
        n += 1
    cap.release()
    return out


def gercek_durum(cizelge, t):
    for s in cizelge:
        if s["bas"] <= t < s["bit"]:
            return s["durum"]
    return cizelge[-1]["durum"]


def kalibre(ayar: dict, fps: float) -> dict:
    sonuk = kareler(75, 80, fps)
    ornek = lamba.kalibrasyon_ornekleri([f for _, f in sonuk], ayar["lambalar"])
    yanik_ani = {"yesil": (5, 10), "kirmizi": (62, 67), "sari": (96, 101)}
    for lm in ayar["lambalar"]:
        kal = {"kapali": lamba.kalibre_et(ornek[lm["id"]], yanik=False)}
        b, s = yanik_ani[lm["rol"]]
        yo = lamba.kalibrasyon_ornekleri([f for _, f in kareler(b, s, fps)], [lm])
        kal["acik"] = lamba.kalibre_et(yo[lm["id"]], yanik=True)
        lm["kal"] = kal
    bos = hareket.kalibrasyon_puanlari(kareler(45, 55, fps), ayar["hareket"])
    for hb in ayar["hareket"]:
        hb["kal"] = hareket.esik_hesapla(bos[hb["id"]])
    return ayar


def main() -> int:
    model = "--model" in sys.argv
    if not VIDEO.is_file() or not GERCEK.is_file():
        print("Önce: python egitim/sentetik_video.py")
        return 2
    gercek = json.loads(GERCEK.read_text(encoding="utf-8"))
    ayar = json.loads(AYAR.read_text(encoding="utf-8"))
    fps = float(gercek["fps"])
    t0 = time.perf_counter()
    ayar = kalibre(ayar, fps)
    kal_sure = time.perf_counter() - t0
    algilayici = None
    if model:
        from durus_motor import katalog
        from durus_motor.algila import Algilayici

        algilayici = Algilayici(str(KOK / "motor" / "modeller" / katalog.MODEL_DOSYASI))
    cap = cv2.VideoCapture(str(VIDEO))
    W, H = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    iz = Izleyici(ayar, W, H, dt.datetime.fromisoformat(gercek["baslangic"]), None)
    kutular = {round(k["t"]): k["b"] for k in gercek["operator_kutulari"]}
    cizelge = gercek["cizelge"]
    adimlar, parcalar, cevrim = [], [], 0
    model_bulgu = {"denenen": 0, "bulunan": 0, "yanlis": 0}
    n = 0
    t1 = time.perf_counter()
    while True:
        ok, fr = cap.read()
        if not ok:
            break
        t = n / fps
        n += 1
        op_var = next(s["operator"] for s in cizelge if s["bas"] <= t < s["bit"]) if t < cizelge[-1]["bit"] else False
        kisiler = [kutular.get(int(t), kutular.get(int(t) - 1))] if op_var else []
        kisiler = [k for k in kisiler if k]
        if algilayici is not None and n % int(fps) == 1:
            bulunan = algilayici.calistir(fr)
            model_bulgu["denenen"] += 1
            if op_var and bulunan:
                model_bulgu["bulunan"] += 1
            if not op_var and bulunan:
                model_bulgu["yanlis"] += 1
        r = iz.adim(t, fr, kisiler)
        parcalar += r["baslayan"]
        if r.get("cevrim"):
            cevrim += 1
        if r["baslayan"] or r["biten"] or not adimlar or t - adimlar[-1][0] >= 0.2 - 1e-6:
            adimlar.append((t, r["durum"]))
    isleme = time.perf_counter() - t1
    cap.release()
    # durum-zaman uyumu: kaydedilen parçalardan (raporların kullandığı zaman çizelgesi; parça başı geriye dönüktür)
    bas_t = dt.datetime.fromisoformat(gercek["baslangic"])
    motor_gecis = [((dt.datetime.fromisoformat(p["bas"]) - bas_t).total_seconds(), p["durum"]) for p in parcalar]

    def motor_durum(t):
        d = None
        for mt, md in motor_gecis:
            if mt <= t + 1e-6:
                d = md
        return d

    orneklem = [i * 0.2 for i in range(int(gercek["sure"] / 0.2))]
    uyan = sum(1 for t in orneklem if motor_durum(t) == gercek_durum(cizelge, t))
    uyum = 100.0 * uyan / max(1, len(orneklem))
    # anlık uyum: o anda gösterilen durum (debounce yüzünden her geçişte birkaç saniye geride kalır; bilgi için)
    anlik = 100.0 * sum(1 for t, d in adimlar if d == gercek_durum(cizelge, t)) / max(1, len(adimlar))
    # sınırlar: gerçek durumun değiştiği her an için motordaki en yakın aynı yönlü geçiş
    sinir_payi = float(ayar["durus"]["debounce_sn"]) + 1.0
    sinirlar = []
    for a, b in zip(cizelge, cizelge[1:]):
        if a["durum"] == b["durum"]:
            continue
        aday = [abs(mt - b["bas"]) for mt, md in motor_gecis if md == b["durum"]]
        fark = min(aday) if aday else None
        sinirlar.append({"an": b["bas"], "durum": b["durum"], "fark_sn": None if fark is None else round(fark, 2),
                         "ok": fark is not None and fark <= sinir_payi})
    gecen = all(s["ok"] for s in sinirlar) and uyum >= 90.0
    sonuc = {
        "uyum_yuzde": round(uyum, 2), "anlik_uyum_yuzde": round(anlik, 2), "adim": len(orneklem), "sinir_payi_sn": sinir_payi, "sinirlar": sinirlar,
        "parca_sayisi": len(parcalar), "parcalar": [(p["bas"][11:], p["durum"], p["ipucu"]) for p in parcalar],
        "cevrim": {"bulunan": cevrim, "gercek": len(gercek["cevrimler"])},
        "kalibrasyon": {"lambalar": {lm["ad"]: lm["kal"] for lm in ayar["lambalar"]}, "hareket": ayar["hareket"][0]["kal"]},
        "sure_sn": {"kalibrasyon": round(kal_sure, 2), "isleme": round(isleme, 2), "video": gercek["sure"], "kare": n},
        "gecti": gecen,
    }
    if algilayici is not None:
        sonuc["kisi_modeli"] = {**model_bulgu, "ozet": algilayici.ozet()}
    SONUC.parent.mkdir(parents=True, exist_ok=True)
    SONUC.write_text(json.dumps(sonuc, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"durum-zaman uyumu (kayıtlı parçalar): %{uyum:.2f} ({uyan}/{len(orneklem)} adım) · anlık gösterilen durum: %{anlik:.2f}")
    for s in sinirlar:
        print(f"  {s['an']:>4} sn -> {s['durum']:<10} fark {s['fark_sn']} sn {'tamam' if s['ok'] else 'GEÇMEDİ'}")
    print("parçalar:", ", ".join(f"{b} {d}" for b, d, _ in sonuc["parcalar"]))
    print(f"çevrim: {cevrim} bulundu / {len(gercek['cevrimler'])} gerçek (deneysel)")
    print(f"işleme: {n} kare {isleme:.1f} sn ({n / max(isleme, 1e-6):.0f} kare/sn); video {gercek['sure']} sn")
    if algilayici is not None:
        print(f"kişi modeli: operatörlü {model_bulgu['bulunan']} kare bulundu, operatörsüz karelerde {model_bulgu['yanlis']} yanlış "
              f"({model_bulgu['denenen']} kare denendi; {algilayici.ozet()})")
    print("SONUÇ:", "geçti" if gecen else "GEÇMEDİ")
    return 0 if gecen else 1


if __name__ == "__main__":
    raise SystemExit(main())
