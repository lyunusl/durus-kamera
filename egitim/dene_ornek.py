"""Örnek videoyu (sentetik atölye) motorun kendi bloklarından geçirir: Duruş Video → Duruş Algılama → Duruş Durum (Studio
olmadan, Studio'nun çağıracağı sırayla), sonra kuyruğu panelin koduyla içeri alır ve raporu hesaplar.
  python egitim/dene_ornek.py
Gerekenler: ornekler/videolar/atolye.mp4 (python egitim/sentetik_video.py üretir) ve egitim/cikti/sentetik/atolye-gercek.json.
Model dosyası varsa (motor/modeller/durus-kisi.onnx) kişi tespiti de çalışır; yoksa operatör "bilinmiyor" sayılır.
Veri klasörü geçicidir. Denetlenenler: segmentler veritabanına düşer, zaman çizelgesi gerçek değere uyar, açık parça kalmaz,
her parçanın başlangıç karesi yazılır, rapor ve Excel üretilir.
"""
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
kok = Path(__file__).resolve().parent.parent
veri = Path(tempfile.mkdtemp(prefix="durus_ornek_"))
os.environ["DURUS_KAMERA_VERI"] = str(veri)
sys.path.insert(0, str(kok))
sys.path.insert(0, str(kok / "motor"))
sys.path.insert(0, str(kok / "motor" / "deps"))

import depo  # noqa: E402
import kuyruk  # noqa: E402
import rapor  # noqa: E402
import yollar  # noqa: E402
from durus_motor import blok, katalog  # noqa: E402

GERCEK = kok / "egitim" / "cikti" / "sentetik" / "atolye-gercek.json"
if "atolye" not in yollar.ornek_kodlar() or not GERCEK.is_file():
    raise SystemExit("Örnek video yok: önce python egitim/sentetik_video.py")
model_var = (kok / "motor" / "modeller" / katalog.MODEL_DOSYASI).is_file()
yollar.hazirla()
blok.veri_klasoru = lambda: str(veri)  # motor, panelin veri klasörünü Studio'da ayar.json'dan okur
sonuc: list[tuple[str, bool]] = []


def denetle(ad, kosul):
    sonuc.append((ad, bool(kosul)))
    print(("  geçti  " if kosul else "  KALDI  ") + ad, flush=True)


vid, algi, dur = {}, {}, {}
kamera = "atolye#sinama"
kare = 0
degisim = 0
algila_hatasi = set()
t0 = time.perf_counter()
while True:
    fr, zaman, bitti, vdurum = blok.video(vid, kamera)
    tespit, adurum = blok.algila(algi, fr, kamera, zaman)
    if adurum.startswith("hata"):
        algila_hatasi.add(adurum[:80])
    cizili, kod, sure, baslayan, metin, yeni = blok.durum(dur, fr, tespit, kamera, zaman, bitti)
    if bitti:
        break
    assert not metin.startswith("hata"), metin
    degisim += bool(yeni)
    kare += 1
sure_sn = time.perf_counter() - t0
print(f"{kare} kare, {sure_sn:.1f} sn ({kare / sure_sn:.0f} kare/sn), model {'var' if model_var else 'yok'}"
      + (f", algılama: {sorted(algila_hatasi)}" if algila_hatasi else ""))
denetle("bütün kareler işlendi", kare == 3450)
denetle("model varken algılama hatası yok" if model_var else "model yokken algılama hatası durumu bozmaz", not model_var or not algila_hatasi)

print("Panel: kuyruğun içeri alınması")
yeni = kuyruk.al()
parcalar = depo.sor("SELECT * FROM parca ORDER BY bas, id")
denetle("kuyruk boşaldı; her durum değişimi bir parça", not list(kuyruk.KLASOR.glob("*.json")) and len(yeni) == len(parcalar) >= 8)
denetle("akış bitince açık parça kalmadı", all(p["bit"] for p in parcalar) and kuyruk.kosu_bitti("atolye", "sinama"))
denetle("her parçanın başlangıç karesi yazıldı", all(p["kare"] and (yollar.CIKTI / p["kare"]).is_file() for p in parcalar))
denetle("örnek işareti", all(p["ornek"] == 1 for p in parcalar))
gercek = json.loads(GERCEK.read_text(encoding="utf-8"))
bas = dt.datetime.fromisoformat(gercek["baslangic"])
tutan = toplam = 0
t = 0.0
while t < gercek["sure"] - 0.1:
    an = (bas + dt.timedelta(seconds=t)).isoformat(timespec="seconds")
    beklenen = next(s["durum"] for s in gercek["cizelge"] if s["bas"] <= t < s["bit"])
    olan = next((p["durum"] for p in parcalar if p["bas"] <= an < (p["bit"] or "9")), None)
    tutan += olan == beklenen
    toplam += 1
    t += 1.0
uyum = tutan / toplam
print("  " + ", ".join(f"{p['bas'][11:]} {p['durum']}" for p in parcalar))
# operatör bölgesi model olmadan (ya da model çizilmiş insanı tanımazsa) BEKLİYOR yerine DURUYOR olabilir: 20 sn
denetle(f"zaman çizelgesi gerçek değere uyar: %{100 * uyum:.1f} (en az %85)", uyum >= 0.85)
denetle("çevrimler kaydedildi (deneysel)", depo.sor("SELECT COUNT(*) AS n FROM cevrim")[0]["n"] >= 4)
denetle("30 sn'lik ölçümler kaydedildi", depo.sor("SELECT COUNT(*) AS n FROM olcum")[0]["n"] >= 7)
denetle("son işaretli kare var", (yollar.CIKTI / "atolye" / "son_kare.jpg").is_file())
q = {"bas": bas.date().isoformat(), "bit": bas.date().isoformat()}
r = rapor.rapor(q)
m = r["makineler"][0]
denetle(f"rapor: kullanılabilirlik %{100 * (m['kullanilabilirlik'] or 0):.1f}, {m['durus_sayisi']} duruş (≥ 2 dk yok: hepsi kısa)",
        m["kullanilabilirlik"] is not None and 0.3 < m["kullanilabilirlik"] < 0.6 and m["durus_sayisi"] == 0)
ayar_yol = yollar.AYAR / "atolye.json"
ayar = json.loads(ayar_yol.read_text(encoding="utf-8"))
ayar.setdefault("durus", {})["durus_en_az_sn"] = 20
ayar_yol.write_text(json.dumps(ayar, ensure_ascii=False), encoding="utf-8")
d = rapor.duruslar({**q, "kamera": "atolye"})
denetle(f"duruş eşiği 20 sn'ye inince {len(d['duruslar'])} duruş listelenir (bekleme, duruş, ışıklar sönük)",
        sorted(x["durum"] for x in d["duruslar"]) == ["BEKLIYOR", "DURUYOR", "KAPALI"])
excel = rapor.excel(q)
denetle("Excel raporu yazılır", excel.is_file() and excel.stat().st_size > 3000)
depo.kapat()
shutil.rmtree(veri, ignore_errors=True)

kalan = [ad for ad, ok in sonuc if not ok]
print(f"\n{len(sonuc) - len(kalan)}/{len(sonuc)} denetim geçti" + (f" · kalanlar: {kalan}" if kalan else ""))
sys.exit(1 if kalan else 0)
