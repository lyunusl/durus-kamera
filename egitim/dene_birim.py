"""Birim sınamaları: durum makinesi, lamba (yanıp sönme), hareket kalibrasyonu, çevrim sayacı, vardiya planı,
kullanılabilirlik ve OEE (mola ve vardiya dışı dahil), kuyruğun içeri alınması, duruş neden etiketleme API'si (yerel HTTP),
rapor ve Excel. Studio, kamera ya da model gerekmez; veri klasörü geçicidir.
  python egitim/dene_birim.py
"""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
kok = Path(__file__).resolve().parent.parent
veri = Path(tempfile.mkdtemp(prefix="durus_birim_"))
os.environ["DURUS_KAMERA_VERI"] = str(veri)
sys.path.insert(0, str(kok))
sys.path.insert(0, str(kok / "motor"))
sys.path.insert(0, str(kok / "motor" / "deps"))

import numpy as np  # noqa: E402

import depo  # noqa: E402
import kuyruk  # noqa: E402
import rapor  # noqa: E402
import uygulama  # noqa: E402
import yollar  # noqa: E402
from durus_motor import hareket, lamba, vardiya  # noqa: E402
from durus_motor.durum import CevrimSayaci, DurumMakinesi, Girdi, ham_durum  # noqa: E402

sonuc: list[tuple[str, bool]] = []


def denetle(ad, kosul):
    sonuc.append((ad, bool(kosul)))
    print(("  geçti  " if kosul else "  KALDI  ") + ad, flush=True)


# ------------------------------------------------------------------ durum önceliği
print("Durum önceliği (ham_durum)")
D = ham_durum
denetle("görüntü yok → BİLİNMİYOR (her şeyden önce)", D(Girdi(kamera_var=False, lambalar={"ARIZA": True})) == ("BILINMIYOR", "kamera_yok"))
denetle("vardiya dışı → KAPALI (lamba ve hareketten önce)", D(Girdi(vardiyada=False, hareket=True, lambalar={"CALISIYOR": True})) == ("KAPALI", "vardiya_disi"))
denetle("kırmızı ve yeşil birlikte → ARIZA", D(Girdi(lambalar={"ARIZA": True, "CALISIYOR": True}, lamba_tanimli=True))[0] == "ARIZA")
denetle("yeşil lamba hareketsiz de ÇALIŞIYOR", D(Girdi(lambalar={"CALISIYOR": True}, lamba_tanimli=True, hareket=False)) == ("CALISIYOR", "yesil_isik"))
denetle("sarı lamba harekete üstün → BEKLİYOR", D(Girdi(lambalar={"BEKLIYOR": True}, hareket=True))[0] == "BEKLIYOR")
denetle("KAPALI'ya eşlenen özel lamba → KAPALI", D(Girdi(lambalar={"KAPALI": True}, hareket=True)) == ("KAPALI", "ozel_isik"))
denetle("lamba yok, hareket var → ÇALIŞIYOR", D(Girdi(hareket=True, operator=False)) == ("CALISIYOR", "hareket"))
denetle("hareket yok, operatör yerinde → BEKLİYOR", D(Girdi(hareket=False, operator=True)) == ("BEKLIYOR", "operator_var"))
denetle("hareket yok, operatör yok → DURUYOR (operator_yok)", D(Girdi(hareket=False, operator=False)) == ("DURUYOR", "operator_yok"))
denetle("operatör bilinmiyor → DURUYOR (hareket_yok)", D(Girdi(hareket=False, operator=None)) == ("DURUYOR", "hareket_yok"))
denetle("lambalar sönük, karanlık kapali_sn'den kısa → DURUYOR", D(Girdi(lamba_tanimli=True, hareket=False, karanlik_sn=100), 600)[0] == "DURUYOR")
denetle("lambalar sönük, karanlık kapali_sn kadar → KAPALI", D(Girdi(lamba_tanimli=True, hareket=False, karanlik_sn=600), 600) == ("KAPALI", "isiklar_sonuk"))
denetle("lamba çizilmemişse karanlık KAPALI saymaz", D(Girdi(lamba_tanimli=False, hareket=False, karanlik_sn=9999), 600)[0] == "DURUYOR")

# ------------------------------------------------------------------ debounce
print("Durum makinesi (debounce 5 sn)")
bas = dt.datetime(2026, 12, 7, 8, 0, 0)
m = DurumMakinesi(bas, 5)
r = m.adim(0, "CALISIYOR", "yesil_isik")
denetle("ilk gözlem hemen geçerli durum olur", r["durum"] == "CALISIYOR" and len(r["baslayan"]) == 1 and r["baslayan"][0]["bas"] == "2026-12-07T08:00:00")
gecis = []
for i in range(1, 300):  # 0.2 sn adım
    t = round(i * 0.2, 1)
    d = "ARIZA" if 10 <= t < 14 or 20 <= t < 40 else "CALISIYOR"
    r = m.adim(t, d, "kirmizi_isik" if d == "ARIZA" else "yesil_isik")
    if r["baslayan"] or r["biten"]:
        gecis.append((t, r["baslayan"], r["biten"]))
denetle("4 sn'lik kısa arıza geçiş yapmaz", all(g[0] >= 20 for g in gecis))
denetle("20 sn'lik arıza 5 sn sonra geçer; dönüş de 5 sn sonra", len(gecis) == 2 and abs(gecis[0][0] - 25.0) < 0.3 and abs(gecis[1][0] - 45.0) < 0.3)
ariza = gecis[0][1][0]
denetle("yeni parçanın başı geriye dönüktür (ilk görüldüğü an)", ariza["durum"] == "ARIZA" and ariza["bas"] == "2026-12-07T08:00:20" and ariza["ipucu"])
denetle("önceki parça aynı anda kapanır", gecis[0][2][0]["bit"] == "2026-12-07T08:00:20" and abs(gecis[0][2][0]["sure"] - 20.0) < 0.01)
denetle("ARIZA parçası 20 sn sürer", gecis[1][2][0]["durum"] == "ARIZA" and abs(gecis[1][2][0]["sure"] - 20.0) < 0.01)
m2 = DurumMakinesi(bas, 5)
m2.adim(0, "BEKLIYOR", "sari_isik")
m2.adim(1, "BEKLIYOR", "operator_var")
denetle("aynı durumda neden değişirse parça sürer, ipucu güncellenir", m2.suren(2)["neden"] == "operator_var" and m2.suren(2)["bas"] == "2026-12-07T08:00:00")
denetle("kapat açık parçayı bitirir", m2.kapat(10)[0]["sure"] == 10.0 and m2.suren(11) is None)

# ------------------------------------------------------------------ lamba
print("Lamba: eşik ve yanıp sönme")
denetle("iki düzey biliniyorsa eşik orta nokta", lamba.esikler({"kapali": {"v": 70, "s": 120}, "acik": {"v": 250, "s": 160}}) == (160.0, 140.0))
ev, es = lamba.esikler({"kapali": {"v": 70, "s": 150}, "acik": {"v": 250, "s": 160}})
denetle("doygunluk farkı küçükse yalnızca parlaklık", ev == 160.0 and es is None)
ev, es = lamba.esikler({"kapali": {"v": 80, "s": 100}})
denetle("yalnızca sönük düzey: sönük + pay", ev == 125.0 and es == 130.0)
denetle("beyaz (renksiz) lambada doygunluk aranmaz", lamba.esikler({"kapali": {"v": 70, "s": 10}, "acik": {"v": 250, "s": 100}}, renkli=False)[1] is None)
lm = lamba.Lamba({"id": "x", "poly": [[0.1, 0.1], [0.2, 0.1], [0.2, 0.2]]}, 100, 100, tutma_sn=1.5)
gorulen = []
for i in range(60):  # 0.4 sn yanık, 0.4 sn sönük: 6 sn yanıp söner
    t = i * 0.1
    gorulen.append(lm.isle((i // 4) % 2 == 0, t))
denetle("yanıp sönen lamba sürekli yanık sayılır", all(gorulen))
denetle("yanıp sönme fark edilir", lm.yanip_sonuyor())
sonra = [lm.isle(False, 6.0 + i * 0.1) for i in range(30)]
denetle("söndükten 1.5 sn sonra sönük", sonra[10] and not sonra[20])
yanik = lamba.kalibre_et([{"v": 70, "s": 100}] * 6 + [{"v": 250, "s": 160}] * 2, True)
denetle("yanık kalibrasyonu yanıp sönen lambada parlak çeyreği alır", yanik["v"] == 250.0)

# ------------------------------------------------------------------ hareket
print("Hareket: puan ve kalibrasyon")
rng = np.random.default_rng(3)
a = rng.normal(120, 30, (90, 160)).astype(np.float32)
b = np.roll(a, 4, axis=1)
maske = np.ones((90, 160), bool)
titreme = hareket.puan(a, np.clip(a * 1.15 + 6, 0, 255), maske)
gercek = hareket.puan(a, b, maske)
denetle(f"ışık titremesi (kazanç) düşük puan ({titreme:.2f}), gerçek hareket yüksek ({gercek:.2f})", titreme < 1.0 and gercek > 5 * max(titreme, 0.2))
bos = list(rng.normal(0.3, 0.05, 50))
k = hareket.esik_hesapla(bos)
denetle("boştaki eşik boş puanların hepsinden büyük, gerçek hareketten küçük", k["esik"] > max(bos) and k["esik"] < gercek)
hb = hareket.HareketBolgesi({"id": "h", "poly": [[0, 0], [1, 0], [1, 1]], "kal": k}, pencere_sn=2)
for i in range(10):
    hb.ekle(i * 0.2, gercek if i % 5 else 0.1)
denetle("ortanca penceresi tek düşük ölçümü yutar", hb.var())
hb2 = hareket.HareketBolgesi({"id": "h", "poly": [[0, 0], [1, 0], [1, 1]], "esik": 50}, pencere_sn=2)
for i in range(10):
    hb2.ekle(i * 0.2, gercek)
denetle("elle eşik kalibrasyonun önüne geçer", not hb2.var() or gercek >= 50)

# ------------------------------------------------------------------ çevrim
print("Çevrim sayacı (deneysel)")
c = CevrimSayaci(2, 1)
n = 0
t = 0.0
for tekrar in range(3):
    for _ in range(15):  # 3 sn hareket
        n += c.adim(t, True) is not None
        t += 0.2
    for _ in range(10):  # 2 sn dur
        n += c.adim(t, False) is not None
        t += 0.2
for _ in range(5):  # 1 sn kısa atım: sayılmaz
    n += c.adim(t, True) is not None
    t += 0.2
for _ in range(10):
    n += c.adim(t, False) is not None
    t += 0.2
denetle("3 uzun atım = 3 çevrim, kısa atım sayılmaz", n == 3 and c.sayi == 3)

# ------------------------------------------------------------------ vardiya
print("Vardiya planı")
pzt = dt.datetime(2026, 12, 7)
assert pzt.weekday() == 0
plan = {"gunler": {"0": [{"ad": "Gündüz", "bas": "08:00", "bit": "16:00", "molalar": [{"bas": "12:00", "bit": "12:30"}]},
                         {"ad": "Gece", "bas": "22:00", "bit": "06:00", "molalar": [{"bas": "02:00", "bit": "02:30"}]}]}}
gun = vardiya.araliklar(plan, pzt, pzt + dt.timedelta(days=1))
denetle("gündüz vardiyası mola ile ikiye bölünür", [(a.strftime("%H:%M"), b.strftime("%H:%M")) for a, b, _ in gun[:2]] == [("08:00", "12:00"), ("12:30", "16:00")])
denetle("planlı süre molayı içermez (7.5 sa gündüz)", vardiya.planli_sn(plan, pzt, pzt + dt.timedelta(hours=20)) == 7.5 * 3600)
denetle("gece vardiyası gece yarısını aşar (Pzt 22:00 – Salı 06:00, mola 02:00)",
        vardiya.planli_sn(plan, pzt + dt.timedelta(hours=20), pzt + dt.timedelta(hours=32)) == 7.5 * 3600)
denetle("molada: vardiyada evet, planlı değil", vardiya.vardiyada(plan, pzt + dt.timedelta(hours=26, minutes=10))
        and vardiya.molada(plan, pzt + dt.timedelta(hours=26, minutes=10)) and not vardiya.icinde(plan, pzt + dt.timedelta(hours=26, minutes=10)))
denetle("vardiya dışı (Pzt 18:00, Salı 10:00)", not vardiya.vardiyada(plan, pzt + dt.timedelta(hours=18)) and not vardiya.vardiyada(plan, pzt + dt.timedelta(hours=34)))
denetle("vardiya adı", vardiya.vardiya_adi(plan, pzt + dt.timedelta(hours=23)) == "Gece")
denetle("boş plan: her an planlı", vardiya.icinde({"gunler": {}}, pzt) and vardiya.planli_sn(None, pzt, pzt + dt.timedelta(hours=1)) == 3600)
try:
    uygulama.vardiya_plani_temizle({"gunler": {"0": [{"bas": "8:00", "bit": "16:00"}]}})
    denetle("geçersiz saat reddedilir", False)
except SystemExit:
    denetle("geçersiz saat reddedilir", True)

# ------------------------------------------------------------------ kuyruk
print("Kuyruğun içeri alınması")
yollar.hazirla()
depo.genel_yaz({**depo.genel(), "vardiya_plani": {"gunler": {"0": [{"ad": "Gündüz", "bas": "08:00", "bit": "16:00", "molalar": [{"bas": "12:00", "bit": "12:30"}]}]}}})
(yollar.AYAR / "t1.json").write_text(json.dumps({"kod": "t1", "ad": "Torna 1", "kamera": {"tur": "rtsp", "ip": "10.0.0.5"},
                                                  "durus": {"cevrim": True, "durus_en_az_sn": 120}, "uretim": {"ideal_cevrim_sn": 60}},
                                                 ensure_ascii=False), encoding="utf-8")
sira = [0]


def birak(kayit):
    sira[0] += 1
    kuyruk.KLASOR.mkdir(parents=True, exist_ok=True)
    (kuyruk.KLASOR / f"{sira[0]:020d}_t1_{sira[0]}.json").write_text(json.dumps({"kamera": "t1", "kosu": "k1", **kayit}), encoding="utf-8")


def z(saat, dk=0, sn=0):
    return (pzt + dt.timedelta(hours=saat, minutes=dk, seconds=sn)).isoformat()


PARCALAR = [  # (kimlik, durum, neden, bas, bit)
    ("p0", "KAPALI", "vardiya_disi", z(7), z(8)),
    ("p1", "CALISIYOR", "yesil_isik", z(8), z(10)),
    ("p2", "ARIZA", "kirmizi_isik", z(10), z(10, 30)),
    ("p3", "DURUYOR", "hareket_yok", z(10, 30), z(10, 31)),
    ("p4", "CALISIYOR", "hareket", z(10, 31), z(12, 10)),
    ("p5", "BEKLIYOR", "operator_var", z(12, 10), z(12, 40)),
    ("p6", "CALISIYOR", "yesil_isik", z(12, 40), z(15)),
    ("p7", "BILINMIYOR", "kamera_yok", z(15), z(16)),
]
for kim, d, nd, b, e in PARCALAR[:3]:  # önce açılış kayıtları (bit yok) ...
    birak({"tur": "parca", "kimlik": kim, "durum": d, "neden": nd, "ipucu": nd, "bas": b, "bit": None, "sure": 0, "kamera_ad": "Torna 1"})
yeni = kuyruk.al()
denetle("açılan parçalar durum değişimi olarak döner", [p["kimlik"] for p in yeni] == ["p0", "p1", "p2"])
denetle("yeni parça açılınca aynı kameranın açık parçası onun başında kapanır",
        depo.sor("SELECT bit FROM parca WHERE kimlik = 'p1'")[0]["bit"] == z(10) and depo.sor("SELECT bit FROM parca WHERE kimlik = 'p2'")[0]["bit"] is None)
for kim, d, nd, b, e in PARCALAR:  # ... sonra kapanışlar ve geri kalanlar
    sure = (dt.datetime.fromisoformat(e) - dt.datetime.fromisoformat(b)).total_seconds()
    birak({"tur": "parca", "kimlik": kim, "durum": d, "neden": nd, "ipucu": nd, "bas": b, "bit": e, "sure": sure, "kamera_ad": "Torna 1"})
for i in range(300):  # 08:00:10'dan 20 sn'de bir 300 çevrim; biri molada (sayılmaz)
    birak({"tur": "cevrim", "zaman": z(8, 0, 10 + 20 * i), "sure": 12})
birak({"tur": "cevrim", "zaman": z(12, 15), "sure": 12})
birak({"tur": "olcum", "zaman": z(15), "durum": "CALISIYOR", "sureler": {"CALISIYOR": 30}, "cevrim": 1,
       "lambalar": [{"id": "l1", "v": 200, "s": 150, "yanik": True}], "hareket": [{"id": "h1", "puan": 3.1}]})
birak({"tur": "nabiz", "durum": "CALISIYOR"})
birak({"tur": "hata", "metin": "lisans: deneme"})
birak({"tur": "bitti"})
birak({"tur": "parca"})  # bozuk kayıt: atlanır (ayrıntısı stderr'e yazılır), kuyruk takılmaz
kuyruk.al()
denetle("kuyruk boşaldı", not list(kuyruk.KLASOR.glob("*.json")))
denetle("8 parça, kapanışlar aynı satırı günceller", depo.sor("SELECT COUNT(*) AS n FROM parca")[0]["n"] == 8
        and depo.sor("SELECT COUNT(*) AS n FROM parca WHERE bit IS NULL")[0]["n"] == 0)
denetle("çevrim ve ölçüm kayıtları", depo.sor("SELECT COUNT(*) AS n FROM cevrim")[0]["n"] == 301 and depo.sor("SELECT COUNT(*) AS n FROM olcum")[0]["n"] == 1)
denetle("hata, bitti ve canlı düzeyler tutulur", kuyruk.HATALAR["t1"]["k1"] == "lisans: deneme" and "k1" in kuyruk.BITENLER["t1"]
        and kuyruk.CANLI["t1"]["lambalar"][0]["v"] == 200)

# ------------------------------------------------------------------ kullanılabilirlik ve OEE
print("Kullanılabilirlik ve OEE (vardiya 08-16, mola 12:00-12:30)")
rapor.kalite_yaz("t1", pzt.date().isoformat(), "", 300, 15)
oz = rapor.makine_ozeti("t1", pzt, pzt + dt.timedelta(days=1))
calisma = 7200 + 5340 + 8400  # 10:31-12:10 parçasının 10 dk'sı molada
izlenen = calisma + 1800 + 60 + 600  # BİLİNMİYOR ve vardiya dışı KAPALI sayılmaz; BEKLİYOR'un 20 dk'sı molada
denetle("planlı süre 7.5 sa", oz["planli_sn"] == 27000)
denetle(f"çalışma {calisma} sn, izlenen {izlenen} sn", oz["calisma_sn"] == calisma and oz["izlenen_sn"] == izlenen)
denetle(f"kullanılabilirlik {calisma / izlenen:.4f}", oz["kullanilabilirlik"] == round(calisma / izlenen, 4))
denetle("vardiya dışı KAPALI planlı süreye girmez", oz["sureler"].get("KAPALI", 0) == 0)
denetle("duruşlar: 30 dk arıza + molada uzayan bekleme; 1 dk'lık duruş listede yok",
        oz["durus_sayisi"] == 2 and oz["durus_sn"] == 1800 + 600 and {d["kimlik"] for d in oz["duruslar"]} == {"p2", "p5"})
denetle("molada sayılan çevrim dışarıda: 300", oz["cevrim"] == 300)
perf = 60 * 300 / calisma
denetle(f"performans = ideal × çevrim / çalışma = {perf:.4f}", oz["performans"] == round(perf, 4))
denetle("kalite (girilen) 285/300", oz["kalite"] == 0.95)
denetle("OEE = K × P × K", oz["oee"] == round((calisma / izlenen) * perf * 0.95, 4))
denetle("ölçülen ve girilen ayrımı", oz["kaynak"]["kullanilabilirlik"] == "olculen" and oz["kaynak"]["kalite"] == "girilen")
denetle("Pareto: etiketsiz duruşlar tek kalemde", oz["pareto"][0]["etiket"] == rapor.ETIKETSIZ and oz["pareto"][0]["n"] == 2)
kal2 = rapor.makine_ozeti("t1", pzt + dt.timedelta(days=1), pzt + dt.timedelta(days=2))
denetle("salı: veri yok, kullanılabilirlik boş, OEE boş", kal2["kullanilabilirlik"] is None and kal2["oee"] is None and kal2["planli_sn"] == 0)

# ------------------------------------------------------------------ HTTP: etiketleme, nedenler, kalite, rapor
print("Panelin uçları (yerel sunucu)")
sunucu = uygulama.Sunucu(("127.0.0.1", 0), uygulama.Istek)
port = sunucu.server_address[1]
threading.Thread(target=sunucu.serve_forever, daemon=True).start()


def istek(yol, govde=None):
    r = urllib.request.Request(f"http://127.0.0.1:{port}{yol}", data=None if govde is None else json.dumps(govde).encode("utf-8"),
                               headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=20) as y:
            veri_ = y.read()
            return y.status, (json.loads(veri_.decode("utf-8")) if "json" in y.headers.get("Content-Type", "") else veri_)
    except urllib.error.HTTPError as e:
        with e:
            return e.code, json.loads(e.read().decode("utf-8"))


gun_q = f"bas={pzt.date()}&bit={pzt.date()}"
k, y = istek(f"/api/duruslar?{gun_q}")
ids = {d["kimlik"]: d["id"] for d in y.get("duruslar", [])}
denetle("/api/duruslar iki duruşu ve neden listesini verir", k == 200 and set(ids) == {"p2", "p5"} and "Malzeme bekleme" in y["nedenler"])
k, y = istek("/api/durus/etiket", {"idler": [ids["p2"]], "etiket": "Arıza", "not": "rulman"})
k2, y2 = istek("/api/durus/etiket", {"idler": [ids["p5"]], "etiket": "Uydurma neden"})
denetle("listedeki neden etiketlenir, listede olmayan 400", k == 200 and y["n"] == 1 and k2 == 400 and "listede yok" in y2.get("hata", ""))
k, y = istek("/api/genel", {"nedenler": ["Malzeme bekleme", "Arıza", "Kalıp değişimi"]})
k2, y2 = istek("/api/durus/etiket", {"idler": [ids["p5"]], "etiket": "Kalıp değişimi"})
denetle("neden listesi düzenlenir, yeni neden kullanılabilir", k == 200 and k2 == 200 and depo.genel()["nedenler"][-1] == "Kalıp değişimi")
k, y = istek("/api/genel", {"nedenler": []})
denetle("boş neden listesi reddedilir", k == 400)
k, y = istek(f"/api/duruslar?{gun_q}&etiketsiz=1")
denetle("etiketsiz süzgeci", k == 200 and y["duruslar"] == [])
k, y = istek(f"/api/rapor?{gun_q}")
m1 = y["makineler"][0] if k == 200 else {}
denetle("rapor: Pareto etiketlere göre, en büyük önce", k == 200 and [p["etiket"] for p in y["pareto"]] == ["Arıza", "Kalıp değişimi"]
        and y["pareto"][-1]["birikim"] == 1.0)
denetle("rapor: zaman çizelgesi gün sınırında ve planlı aralıklarla", k == 200 and y["cizelgeler"]["t1"][0]["planli"][0]["bas"].endswith("08:00:00")
        and y["cizelgeler"]["t1"][0]["parcalar"][0]["durum"] == "KAPALI" and m1.get("etiketsiz") == 0)
k, y = istek("/api/kalite", {"kod": "t1", "tarih": pzt.date().isoformat(), "toplam": 300, "hatali": 30})
k2, y2 = istek("/api/kalite", {"kod": "t1", "tarih": pzt.date().isoformat(), "toplam": 10, "hatali": 30})
denetle("kalite girişi güncellenir; hatalı > toplam reddedilir", k == 200 and k2 == 400 and rapor.makine_ozeti("t1", pzt, pzt + dt.timedelta(days=1))["kalite"] == 0.9)
plan_g = {"gunler": {"0": [{"ad": "Gündüz", "bas": "08:00", "bit": "16:00", "molalar": [{"bas": "12:00", "bit": "12:30"}]}],
                     "1": [{"ad": "", "bas": "07:00", "bit": "15:00", "molalar": []}]}}
k, y = istek("/api/genel", {"vardiya_plani": plan_g})
denetle("vardiya planı kaydedilir (adsız vardiyaya ad verilir)", k == 200 and depo.genel()["vardiya_plani"]["gunler"]["1"][0]["ad"] == "Vardiya 1")
k, y = istek("/api/genel", {"vardiya_plani": {"gunler": {"0": [{"bas": "25:00", "bit": "16:00"}]}}})
denetle("geçersiz vardiya planı 400", k == 400)
k, y = istek("/api/katalog")
denetle("katalog: durumlar, lamba rolleri, günler", k == 200 and "CALISIYOR" in y["durumlar"] and "kirmizi" in y["lamba_rolleri"] and len(y["gunler"]) == 7)
k, y = istek(f"/api/rapor.xlsx?{gun_q}")
denetle("Excel indirilir", k == 200 and isinstance(y, bytes) and y[:2] == b"PK")

# ------------------------------------------------------------------ Excel
print("Excel")
from openpyxl import load_workbook  # noqa: E402

kitap = load_workbook(rapor.excel({"bas": pzt.date().isoformat(), "bit": pzt.date().isoformat()}))
denetle("sayfalar: Özet, Duruşlar, Pareto, Parçalar", kitap.sheetnames == ["Özet", "Duruşlar", "Pareto", "Parçalar"])
ozet_satir = [[h.value for h in s] for s in kitap["Özet"].iter_rows()]
makine = next(s for s in ozet_satir if s[0] == "Torna 1")
denetle("Özet: kullanılabilirlik ve OEE yüzde, ölçülen/girilen başlıkta", makine[4] == f"%{100 * calisma / izlenen:.1f}" and makine[13]
        and any("(girilen)" in str(h) for h in ozet_satir[4]))
durus_satir = [[h.value for h in s] for s in kitap["Duruşlar"].iter_rows(min_row=2)]
denetle("Duruşlar: 2 satır, etiket ve not", len(durus_satir) == 2 and {"Arıza", "Kalıp değişimi"} == {s[6] for s in durus_satir}
        and "rulman" in [s[7] for s in durus_satir])
denetle("Parçalar: 8 satır", kitap["Parçalar"].max_row == 9)

sunucu.shutdown()
depo.kapat()
shutil.rmtree(veri, ignore_errors=True)
kalan = [ad for ad, ok in sonuc if not ok]
print(f"\n{len(sonuc) - len(kalan)}/{len(sonuc)} denetim geçti" + (f" · kalanlar: {kalan}" if kalan else ""))
sys.exit(1 if kalan else 0)
