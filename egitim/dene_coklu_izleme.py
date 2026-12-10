"""Çoklu canlı izlemeyi (kamera başına ayrı koşu), açılışta kendiliğinden başlatmayı ve kapanışı sahte Studio ile sınar.

  python egitim/dene_coklu_izleme.py

AugeLab Studio çalıştırılmaz: studio.sahne_kur / yeni_kosu / kamera_adresi / calistir / durdur sahte işlevlerle değiştirilir
(dene_is_akisi.py'deki gibi); model hiç açılmaz. Veri klasörü geçicidir (YANGIN_KAMERA_VERI). Denetlenenler:
  - iki kamera aynı anda izlenir; her biri kendi işi, kendi koşusu, kendi durdurma ve hata yolu
  - en çok EN_COK_CANLI kamera (Türkçe ileti); aynı kamera iki kez başlamaz; video dosyası canlı izlenmez
  - tek seferlik işler (bağlantı denemesi, video analizi) izlemeyi engellemez, izleme de onları; kendi aralarında birer birer
  - bir kameranın hatası öbürünü etkilemez; hatalı kamera istenenlerde kalır ve aralıkla yeniden denenir
  - kullanıcının durdurduğu kamera listeden çıkar ve şifresi bellekten silinir; izlenen kamera silinemez
  - açılışta liste okunur ve kameralar kendiliğinden başlar (çalışma saati yok); şifre gereken kamera "şifre bekleniyor" kalır,
    kullanıcı şifreyi verince başlar; ortam değişkeninde şifre varsa kendiliğinden başlar; şifre hiçbir dosyaya yazılmaz
  - kapanış bütün izlemeleri ve tek seferlik işi birlikte durdurur, listeyi silmez; kapanışta yeni izleme ya da istek
    kaydedilmez; kapanış bayrağı izleme kilidi tutulurken kurulmaz (kilit sırası)
  - kuyruk: "ana_giris" kamerasının kayıtları "giris" kamerasının kuyruğunu dolu göstermez
  - /api/durum izlemeleri ve son kritik olayları (birden çok kamera) listeler
"""
import json
import os
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
kok = Path(__file__).resolve().parent.parent
VERI = Path(tempfile.mkdtemp(prefix="yangin_coklu_izleme_"))
os.environ["YANGIN_KAMERA_VERI"] = str(VERI)
os.environ.pop("KAMERA_SIFRE", None)
os.environ.pop("YANGIN_EN_COK_CANLI", None)
sys.path.insert(0, str(kok))

import yollar  # noqa: E402

yollar.hazirla()
import depo  # noqa: E402
import kamera  # noqa: E402
import kuyruk  # noqa: E402
import studio  # noqa: E402
import uygulama  # noqa: E402

depo.vt()
sys.stdout, sys.stderr = uygulama.YON_OUT, uygulama.YON_ERR  # main() gibi: her işin print çıktısı kendi kaydına düşer
sonuc: list[tuple[str, bool]] = []


def denetle(ad: str, kosul, ayrinti="") -> None:
    sonuc.append((ad, bool(kosul)))
    print(("  geçti  " if kosul else "  KALDI  ") + ad + ("" if kosul else f"  ({ayrinti})"), flush=True)


def bekle(kosul, sn=10.0) -> bool:
    son = time.time() + sn
    while time.time() < son:
        if kosul():
            return True
        time.sleep(0.05)
    return False


# --- sahte Studio
CALISAN: set[str] = set()
DURDURULAN: list[str] = []
SIFRE_GELEN: dict[str, str | None] = {}
KOSULAR: dict[str, str] = {}


async def sahne_kur(kod, ayar):
    return {"kod": kod}


async def yeni_kosu(bilgi, kod):
    bilgi["kosu"] = f"k-{kod}-{time.time_ns()}"
    KOSULAR[kod] = bilgi["kosu"]
    return bilgi["kosu"]


async def kamera_adresi(bilgi, adres):
    bilgi["adres"] = adres


async def calistir(bilgi, sure_ms=None):
    CALISAN.add(bilgi["kod"])
    return {}


async def durdur(bilgi):
    CALISAN.discard(bilgi["kod"])
    DURDURULAN.append(bilgi["kod"])


def kaynak(ayar, sifre):
    if sifre is None and kamera.sifre_gerekli(ayar):  # gerçeği gibi: şifre yoksa ortam değişkeni, o da yoksa hata (konsola sorulmaz)
        sifre = os.environ.get("KAMERA_SIFRE")
        if sifre is None:
            raise SystemExit("Kamera şifresi girilmedi.")
    SIFRE_GELEN[ayar["kod"]] = sifre
    return "rtsp://ornek", "rtsp://ornek"


studio.sahne_kur, studio.yeni_kosu, studio.kamera_adresi, studio.calistir, studio.durdur = sahne_kur, yeni_kosu, kamera_adresi, calistir, durdur
studio.kosu_sorunu = lambda bilgi: None
studio.durdur_hepsi = lambda *a, **k: None
kamera.kaynak = kaynak
GERCEK_BOSALSIN = kuyruk.bosalsin
kuyruk.bosalsin = lambda kod, en_cok=None, sakin=1.5: True
uygulama._model_engeli = lambda: None
uygulama._model_indirme_engeli = lambda: None
# Studio'ya giden bütün yollar baştan kapalı: sınama hiçbir koşulda gerçek kurulum, lisans kaydı ya da deneme başlatamaz
import studio_kurulum  # noqa: E402

LISANS_KAYDI: list[str] = []
studio.dene = lambda *a, **k: {"hazir": True, "sure_sn": 0.0}
studio.baslat = lambda *a, **k: (_ for _ in ()).throw(AssertionError("gerçek Studio başlatılmamalı"))
studio_kurulum.kur = lambda is_: {}
studio_kurulum.lisans_kaydet = lambda kod: LISANS_KAYDI.append(kod)
studio_kurulum.model_indirmeyi_baslat = lambda *a, **k: (False, "sınama")

uygulama.kameralari_olustur([{"kod": kod, "ad": f"Kamera {kod}", "kamera": {"tur": "rtsp", "adres": adres}} for kod, adres in (
    ("c1", "rtsp://10.0.0.1/a"), ("c2", "rtsp://10.0.0.2/a"), ("c3", "rtsp://10.0.0.3/a"), ("c4", "rtsp://admin:{sifre}@10.0.0.4/a"))])
uygulama.kameralari_olustur([{"kod": "v1", "ad": "Video", "kamera": {"tur": "dosya", "yol": "x.mp4"}}])

sunucu = uygulama.Sunucu(("127.0.0.1", 0), uygulama.Istek)  # rastgele boş port: kullanıcının açık paneline dokunulmaz
threading.Thread(target=sunucu.serve_forever, daemon=True).start()
TABAN = f"http://127.0.0.1:{sunucu.server_address[1]}"


def post(yol, govde):
    r = urllib.request.Request(TABAN + yol, data=json.dumps(govde).encode(), headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(r, timeout=30) as y:
            return y.status, json.loads(y.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def get(yol):
    with urllib.request.urlopen(TABAN + yol, timeout=30) as y:
        return json.loads(y.read())


def durum(kod):
    i = uygulama.IZLEMELER.get(kod)
    return i.durum if i else None


def hepsi_dursun():
    for i in list(uygulama.IZLEMELER.values()):
        i.dur.set()
    bekle(lambda: all(i.durum != "calisiyor" for i in uygulama.IZLEMELER.values()))


def liste():
    return json.loads((VERI / "izleme.json").read_text(encoding="utf-8"))


print("Birden çok kamera aynı anda")
uygulama.EN_COK_CANLI = 2
st1, y1 = post("/api/is/izle", {"kod": "c1"})
st2, y2 = post("/api/is/izle", {"kod": "c2"})
denetle("iki kamera aynı anda izleniyor", st1 == 200 and st2 == 200 and bekle(lambda: CALISAN == {"c1", "c2"}), (st1, y1, st2, y2, CALISAN))
denetle("her kameranın kendi işi ve koşusu var", uygulama.IZLEMELER["c1"] is not uygulama.IZLEMELER["c2"]
        and uygulama.IZLEMELER["c1"].no != uygulama.IZLEMELER["c2"].no and KOSULAR["c1"] != KOSULAR["c2"]
        and durum("c1") == durum("c2") == "calisiyor")
denetle("izleme tek seferlik iş yuvasını (AKTIF) kullanmaz", uygulama.AKTIF is None)
st, y = post("/api/is/izle", {"kod": "c3"})
denetle("sınır: aynı anda en çok 2 kamera (Türkçe ileti)", st == 409 and "en çok 2 kamera" in y["hata"], y)
st, y = post("/api/is/izle", {"kod": "c1"})
denetle("aynı kamera iki kez başlatılmaz", st == 409 and "zaten izleniyor" in y["hata"], y)
st, y = post("/api/is/izle", {"kod": "v1"})
denetle("video dosyası canlı izlenmez", st == 400 and "Videoyu analiz et" in y["hata"], y)
denetle("istenenler veri klasöründe, yalnızca kodlar", liste() == {"kameralar": ["c1", "c2"]}, liste())
d = get("/api/durum")
denetle("/api/durum kamera başına izlemeyi listeler", d["izlemeler"]["c1"]["hal"] == "izleniyor" and d["izlemeler"]["c2"]["istenen"]
        and d["en_cok_canli"] == 2 and "c3" not in d["izlemeler"], d.get("izlemeler"))

print("Tek seferlik işler ve izleme birbirini engellemez")
dur_is = threading.Event()
ok1, m1 = uygulama.is_baslat("video", "Video analizi", lambda is_: dur_is.wait(10) and {})
ok2, m2 = uygulama.is_baslat("test", "Bağlantı denemesi", lambda is_: {})
denetle("izlemeler sürerken tek seferlik iş başlar; ikincisi sırasını bekler (Türkçe)", ok1 and not ok2 and "çalışıyor" in m2, (m1, m2))
uygulama.EN_COK_CANLI = 3
st, y = post("/api/is/izle", {"kod": "c3"})
denetle("tek seferlik iş sürerken yeni kamera izlenmeye başlar", st == 200 and bekle(lambda: "c3" in CALISAN), (st, y))
dur_is.set()
bekle(lambda: uygulama.AKTIF.durum != "calisiyor")
st, y = post("/api/is/durdur", {})
denetle("tek seferlik işi durdurmak izlemelere dokunmaz", st == 200 and CALISAN == {"c1", "c2", "c3"}, CALISAN)
st, y = post("/api/izleme/durdur", {"kod": "c3"})
bekle(lambda: durum("c3") != "calisiyor")
uygulama.EN_COK_CANLI = 2

print("Bir kameranın hatası")
asil_kh = kuyruk.kosu_hatasi
kuyruk.kosu_hatasi = lambda kod, kosu="": "model açılamadı" if kod == "c2" else asil_kh(kod, kosu)
denetle("c2 hatayla bitti", bekle(lambda: durum("c2") == "hata"), durum("c2"))
kuyruk.kosu_hatasi = asil_kh
denetle("c1 hatadan etkilenmedi", durum("c1") == "calisiyor" and "c1" in CALISAN)
denetle("hata kendi kaydında (Türkçe)", any("çalışmıyor" in s for s in uygulama.IZLEMELER["c2"].satirlar), uygulama.IZLEMELER["c2"].satirlar[-3:])
denetle("hatalı kamera hâlâ istenen, panelde 'hata'", "c2" in uygulama.istenen_izlemeler() and uygulama.izleme_durumlari()["c2"]["hal"] == "hata")
denetle("yeniden deneme aralığı (1 dk) dolmadan yeniden başlatılmaz", uygulama.izleme_planla() == [] and durum("c2") == "hata")
uygulama.IZLEMELER["c2"].bitis -= 61  # bir dakika geçmiş gibi
denetle("aralık dolunca hatalı kamera yeniden denenir", uygulama.izleme_planla() == ["c2"] and bekle(lambda: durum("c2") == "calisiyor"))
st, y = post("/api/ayar/sil", {"kod": "c1"})
denetle("izlenen kamera silinemez", st == 409 and "izleniyor" in y["hata"], y)

print("Kullanıcının durdurması")
st, y = post("/api/izleme/durdur", {"kod": "c1"})
denetle("c1 durdu, sahnesi kapatıldı", st == 200 and bekle(lambda: durum("c1") == "durduruldu") and "c1" in DURDURULAN and "c1" not in CALISAN,
        (durum("c1"), CALISAN))
denetle("durdurulan kamera listeden çıktı, öbürü kaldı", uygulama.istenen_izlemeler() == ["c2"], uygulama.istenen_izlemeler())
denetle("durdurulan kamera kendiliğinden yeniden başlamaz", uygulama.izleme_planla() == [] and durum("c1") == "durduruldu")

print("Şifreli kamera")
st, y = post("/api/is/izle", {"kod": "c4", "sifre": "gizli-sifre-42"})
denetle("şifreli kamera başladı (şifre bellekte)", st == 200 and bekle(lambda: "c4" in CALISAN and SIFRE_GELEN.get("c4") == "gizli-sifre-42"), (st, y))
hepsi_dursun()  # hata gibi: istenenlerde kalır, yeniden denenir (kullanıcı durdurmadı)
SIFRE_GELEN.clear()
denetle("yeniden denemede şifre bellekten verilir", "c4" in uygulama.izleme_planla()
        and bekle(lambda: "c4" in CALISAN and SIFRE_GELEN.get("c4") == "gizli-sifre-42"), SIFRE_GELEN)
denetle("şifre hiçbir dosyaya yazılmadı (veritabanı dahil)",
        not any(b"gizli-sifre-42" in p.read_bytes() for p in VERI.rglob("*") if p.is_file()))

print("Program yeniden açıldı (bellek boş, liste dosyada)")
hepsi_dursun()
uygulama.IZLEMELER.clear()
uygulama._SIFRELER.clear()
uygulama._IZLEME_DURUMU.clear()
CALISAN.clear()
SIFRE_GELEN.clear()
denetle("liste dosyada duruyor", sorted(liste()["kameralar"]) == ["c2", "c4"], liste())
dur = threading.Event()
threading.Thread(target=uygulama.izleme_dongusu, args=(dur, 0.1, 0.2), daemon=True).start()
denetle("açılışta liste okundu, şifresiz kamera kendiliğinden başladı (çalışma saati yok)", bekle(lambda: durum("c2") == "calisiyor", 5), durum("c2"))
time.sleep(0.5)
iz = uygulama.izleme_durumlari()
denetle("şifre gereken kamera başlamadı, 'şifre bekleniyor'", durum("c4") is None and iz["c4"]["hal"] == "sifre"
        and "Şifre bekleniyor" in (iz["c4"]["bekleme"] or ""), iz.get("c4"))
denetle("/api/durum'da şifre bekleyen kamera", get("/api/durum")["izlemeler"]["c4"]["hal"] == "sifre")
st, y = post("/api/is/izle", {"kod": "c4"})
denetle("şifre verilmeden başlatma reddedilir, iş açılmaz (konsolda şifre sorulmaz)", st == 409 and "Şifre bekleniyor" in y["hata"] and durum("c4") is None, (st, y))
st, y = post("/api/is/izle", {"kod": "c4", "sifre": "yeni-sifre-7"})
denetle("kullanıcı şifreyi girince şifreli kamera başladı", st == 200 and bekle(lambda: "c4" in CALISAN and SIFRE_GELEN.get("c4") == "yeni-sifre-7"), (st, y))
dur.set()
hepsi_dursun()
uygulama.IZLEMELER.clear()
uygulama._SIFRELER.clear()
uygulama._IZLEME_DURUMU.clear()
os.environ["KAMERA_SIFRE"] = "ortamdaki"
basladi = uygulama.izleme_planla()
denetle("ortam değişkeninde şifre varsa şifreli kamera da kendiliğinden başlar", sorted(basladi) == ["c2", "c4"]
        and bekle(lambda: "c4" in CALISAN and SIFRE_GELEN.get("c4") == "ortamdaki"), (basladi, SIFRE_GELEN))
os.environ.pop("KAMERA_SIFRE")
hepsi_dursun()

print("Planlayıcı ile kullanıcının durdurması yarışırsa")
uygulama.izleme_istenmez("c2")
denetle("listeden çıkarılmış kamera planlayıcıyla başlatılamaz", uygulama.izleme_baslat("c2", istek=False)[0] is False and durum("c2") != "calisiyor")

print("Kuyruk: kod başına kayıt")
kuyruk.KLASOR.mkdir(parents=True, exist_ok=True)
(kuyruk.KLASOR / "00000000000000000001_ana_giris_00001.json").write_text("{}", encoding="utf-8")
denetle("başka kameranın ('ana_giris') kaydı 'giris' kuyruğunu dolu göstermez", GERCEK_BOSALSIN("giris", en_cok=1.0, sakin=0.2) is True)
denetle("kendi kaydı varken kuyruk boş sayılmaz", GERCEK_BOSALSIN("ana_giris", en_cok=0.4, sakin=0.2) is False)
(kuyruk.KLASOR / "00000000000000000001_ana_giris_00001.json").unlink()
for n, (kod_, kosu_, kayit) in enumerate((("c1", "k1", {"tur": "hata", "metin": "model açılamadı"}), ("c2", "k2", {"tur": "bitti"}),
                                          ("c2", "k2", {"tur": "nabiz"})), 1):
    (kuyruk.KLASOR / f"{n:020d}_{kod_}_{n:05d}.json").write_text(json.dumps({**kayit, "kamera": kod_, "kosu": kosu_}), encoding="utf-8")
kuyruk.al()
denetle("son kayıt, bitiş ve hata kamera başına tutulur", kuyruk.kosu_hatasi("c1", "k1") == "model açılamadı" and kuyruk.kosu_hatasi("c2", "k2") is None
        and kuyruk.kosu_bitti("c2", "k2") and not kuyruk.kosu_bitti("c1", "k1") and {"c1", "c2"} <= set(kuyruk.SON_KAYIT))

print("Birden çok kameradan kritik olay")
for kod_, ad_ in (("c1", "Kamera c1"), ("c2", "Kamera c2")):
    depo.ekle("olay", {"kimlik": f"k-{kod_}", "zaman": "2026-11-17T10:00:00", "kamera": kod_, "kamera_ad": ad_, "kural": "alev",
                       "kural_ad": "Alev", "kategori": "alev", "duzey": "kritik", "onem": 5, "olasilik": 4, "puan": 20, "ciddi": 1,
                       "sure_sn": 2, "x": 0.5, "y": 0.5, "aciklama": "", "ornek": 0, "suruyor": 1})
d = get("/api/durum")
denetle("durumda iki kameranın kritik olayı da var, en yenisi önce", [o["kamera"] for o in d["kritikler"][:2]] == ["c2", "c1"]
        and d["son_kritik"] == d["kritikler"][0]["id"], d.get("kritikler"))

uygulama.EN_COK_CANLI = 8
uygulama.kameralari_olustur([{"kod": "s1", "ad": "Kamera s1", "kamera": {"tur": "rtsp", "adres": "rtsp://10.0.0.11/a"}}])

print("Artan bekleme ve ilgilenmeniz gereken hata")
denetle("bekleme 1, 2, 5 dk; tavan 5 dk", [uygulama._yeniden_deneme_sn({"hata_sayisi": n}) for n in range(6)] == [0, 60, 120, 300, 300, 300])
denetle("ilgilenme gerektiren hatalar ayrılır (lisans, kurulum, şifre, kimlik, ayar)",
        all(uygulama._mudahale_gerekir(m) for m in (
            "AugeLab Studio bu bilgisayarda etkinleştirilmemiş: lisans kodu girilmemiş.",
            "AugeLab Studio sahneyi çalıştıramadı (License is not active). Studio lisansınızı kurulum sihirbazından kontrol edin",
            "AugeLab Studio kurulu değil. Kurulum sihirbazıyla kurun.",
            "Kamera şifresi girilmedi.", "RTSP 401 Unauthorized", "Ayar bulunamadı: s1", uygulama.CANLI_METNI)))
denetle("geçici hatalar ilgilenme gerektirmez (çöküş, model kaydı, kuyruk)",
        not any(uygulama._mudahale_gerekir(m) for m in (
            "AugeLab Studio sahneyi çalıştıramadı (süreç sonuç bildirmeden kapandı, çıkış kodu -1). Studio lisansınızı kurulum "
            "sihirbazından kontrol edin; ayrıntı: x.log", uygulama.KUYRUK_BOSALMADI)))
# motorun kuyruktan bildirdiği tespit hataları: açık listeyle (motorun kendi metinleri)
sys.path.insert(0, str(kok / "motor"))
from yangin_motor.community_model import _MESAJ as MOTOR_MESAJ  # noqa: E402

denetle("motor: model açılamadı ve lisans hataları ilgilenme gerektirir",
        all(uygulama.motor_hatasi_mudahale(n) for n in (
            "model yüklenemedi: FileNotFoundError: yok.onnx", "lisans: Studio lisansı etkin değil", MOTOR_MESAJ[1], MOTOR_MESAJ[2],
            MOTOR_MESAJ[4], "Model bileşeni açılamadı. Yangın Kamera kurulumunu yeniden indirin.")))
GECICI_MOTOR = ("tespit çalışmadı: RuntimeError", "tespitler okunamadı", "kamera ayarı okunamadı (s1)", "bilinmiyor", MOTOR_MESAJ[3],
                "hiç görülmemiş yeni bir neden")
denetle("motor: geçersiz ya da okunamayan tespit çıktısı, tek kare hatası, bilinmeyen neden geçicidir",
        not any(uygulama.motor_hatasi_mudahale(n) for n in GECICI_MOTOR))
denetle("ekrandaki genel 'lisansınızı kontrol edin' önerisi geçici motor hatasını ilgilenme gerektiren yapmaz",
        not any(uygulama._mudahale_gerekir(uygulama._tespit_hatasi(n)) for n in GECICI_MOTOR[:4]))
uygulama.kameralari_olustur([{"kod": "m1", "ad": "Kamera m1", "kamera": {"tur": "rtsp", "adres": "rtsp://10.0.0.12/a"}}])
MOTOR_NEDENI = {"m1": "tespitler okunamadı"}
asil_kh2 = kuyruk.kosu_hatasi
kuyruk.kosu_hatasi = lambda kod, kosu="": MOTOR_NEDENI.get(kod) if kod in MOTOR_NEDENI else asil_kh2(kod, kosu)
st, y = post("/api/is/izle", {"kod": "m1"})
bekle(lambda: durum("m1") == "hata")
iz = uygulama.izleme_durumlari()["m1"]
denetle("kuyruktan gelen okunamayan tespit çıktısı: kamera kalıcı kapanmaz, artan beklemeye girer",
        st == 200 and iz["hal"] == "hata" and iz["hata_sayisi"] == 1 and uygulama.IZLEMELER["m1"].mudahale is False, iz)
uygulama.IZLEMELER["m1"].bitis -= 61
denetle("geçici motor hatasından sonra kendiliğinden yeniden denenir", uygulama.izleme_planla() == ["m1"])
bekle(lambda: durum("m1") == "hata" and uygulama.izleme_durumlari()["m1"]["hata_sayisi"] == 2)
MOTOR_NEDENI["m1"] = "model yüklenemedi: OSError: dosya yok"
uygulama.IZLEMELER["m1"].bitis -= 121
uygulama.izleme_planla()
bekle(lambda: durum("m1") == "hata" and uygulama.IZLEMELER["m1"].mudahale is True)
iz = uygulama.izleme_durumlari()["m1"]
uygulama.IZLEMELER["m1"].bitis -= 3600
denetle("kuyruktan gelen 'model yüklenemedi': ilgilenmeniz gerekiyor, kendiliğinden denenmez",
        iz["hal"] == "mudahale" and uygulama.izleme_planla() == [], iz)
kuyruk.kosu_hatasi = asil_kh2
uygulama.izleme_istenmez("m1")
HATA_VER: dict[str, str] = {}
asil_sorun = studio.kosu_sorunu
studio.kosu_sorunu = lambda bilgi: HATA_VER.get(bilgi["kod"])
HATA_VER["s1"] = "AugeLab Studio sahneyi çalıştıramadı (süreç sonuç bildirmeden kapandı, çıkış kodu -1)."
st, y = post("/api/is/izle", {"kod": "s1"})
denetle("s1 hatayla bitti, art arda 1. hata", st == 200 and bekle(lambda: durum("s1") == "hata")
        and uygulama.izleme_durumlari()["s1"]["hata_sayisi"] == 1, durum("s1"))
iz = uygulama.izleme_durumlari()["s1"]
denetle("panel bekleme süresini gösterir", iz["hal"] == "hata" and "1. kez" in iz["bekleme"] and "1 dk" in iz["bekleme"], iz.get("bekleme"))
s1 = uygulama.IZLEMELER["s1"]
s1.bitis -= 61
denetle("1 dk sonra yeniden denendi", uygulama.izleme_planla() == ["s1"] and bekle(lambda: durum("s1") == "hata" and uygulama.IZLEMELER["s1"] is not s1))
denetle("art arda 2. hata: bekleme 2 dk", uygulama.izleme_durumlari()["s1"]["hata_sayisi"] == 2)
s1 = uygulama.IZLEMELER["s1"]
s1.bitis -= 61
denetle("2. hatadan 1 dk sonra henüz denenmez", uygulama.izleme_planla() == [] and uygulama.IZLEMELER["s1"] is s1)
s1.bitis -= 60
denetle("2 dk dolunca denenir", uygulama.izleme_planla() == ["s1"] and bekle(lambda: durum("s1") == "hata" and uygulama.IZLEMELER["s1"] is not s1))
denetle("art arda 3. hata", uygulama.izleme_durumlari()["s1"]["hata_sayisi"] == 3)
s1 = uygulama.IZLEMELER["s1"]
s1.bitis -= 299
denetle("3. hatadan sonra 5 dk dolmadan denenmez (tavan)", uygulama.izleme_planla() == [])
s1.bitis -= 2
uygulama.izleme_planla()
bekle(lambda: durum("s1") == "hata" and uygulama.IZLEMELER["s1"] is not s1)
s1 = uygulama.IZLEMELER["s1"]
s1.bas -= 700  # uzun süre çalışıp düşmüş gibi
denetle("uzun süre çalışıp düşen izlemede sayaç baştan başlar", uygulama.izleme_durumlari()["s1"]["hata_sayisi"] == 1)
# kullanıcının ilgilenmesi gereken hata: Studio lisansı etkin değil
HATA_VER["s1"] = "AugeLab Studio bu bilgisayarda etkinleştirilmemiş: lisans kodu girilmemiş. Kurulum sihirbazını açıp lisans kodunu girin."
s1.bitis -= 61
uygulama.izleme_planla()
bekle(lambda: durum("s1") == "hata" and uygulama.IZLEMELER["s1"] is not s1)
s1 = uygulama.IZLEMELER["s1"]
iz = get("/api/durum")["izlemeler"]["s1"]
denetle("lisans hatası: 'ilgilenmeniz gerekiyor', panelde nedeni", iz["hal"] == "mudahale" and "İlgilenmeniz gerekiyor" in iz["bekleme"]
        and "etkinleştirilmemiş" in iz["bekleme"], iz)
s1.bitis -= 3600
denetle("ilgilenme gerektiren hatada kendiliğinden denenmez (saatler geçse de)", uygulama.izleme_planla() == [] and uygulama.IZLEMELER["s1"] is s1)
denetle("ilgilenme gerektiren kamera istenenlerde kalır", "s1" in uygulama.istenen_izlemeler())
HATA_VER.pop("s1")
st, y = post("/api/is/izle", {"kod": "s1"})
denetle("kullanıcı Başlat'a basınca sayaç sıfırlanır ve izleme başlar", st == 200 and bekle(lambda: "s1" in CALISAN)
        and uygulama.izleme_durumlari()["s1"]["hal"] == "izleniyor" and uygulama.izleme_durumlari()["s1"]["hata_sayisi"] == 0, (st, y))
studio.kosu_sorunu = asil_sorun

print("Studio işleri canlı izleme sürerken")
ok, m = uygulama.is_baslat("studio-kurulum", "AugeLab Studio kurulumu", lambda is_: {})
denetle("Studio kurulumu canlı izleme varken başlamaz (anlaşılır ileti)", not ok and "canlı izleniyor" in m and "durdurun" in m, m)
st, y = post("/api/studio/dene", {})
denetle("Studio lisans kontrolü (deneme) canlı izleme varken başlamaz", st == 409 and "canlı izleniyor" in y["hata"], y)
st, y = post("/api/studio/lisans", {"kod": "sinama-kodu"})
denetle("lisans kodu canlı izleme varken kaydedilmez", st == 409 and "canlı izleniyor" in y["hata"] and not LISANS_KAYDI, (st, y, LISANS_KAYDI))
denetle("izleme bu reddedişlerden etkilenmedi", durum("s1") == "calisiyor" and "s1" in CALISAN)
post("/api/izleme/durdur", {"kod": "s1"})
bekle(lambda: durum("s1") != "calisiyor")
with uygulama._IZLEME_KILIDI:
    uygulama._izleme_listesini_yaz("s1", True)  # program açılınca kendiliğinden başlayacak kamera gibi
studio_suruyor = threading.Event()
ok, m = uygulama.is_baslat("studio-kurulum", "AugeLab Studio kurulumu", lambda is_: (studio_suruyor.wait(10), {})[1])
st, y = post("/api/is/izle", {"kod": "s1"})
denetle("Studio kurulumu sürerken yeni izleme başlamaz", ok and st == 409 and "kurulumu" in y["hata"] and durum("s1") != "calisiyor", (ok, m, st, y))
denetle("Studio işi sürerken planlayıcı başlatmaz, nedeni panelde",
        uygulama.izleme_planla() == [] and "kurulumu" in (uygulama.izleme_durumlari()["s1"]["bekleme"] or ""))
studio_suruyor.set()
bekle(lambda: uygulama.AKTIF.durum != "calisiyor")
print("Lisans kaydı ve doğrulaması tek ayrılmış yuvada")
kayit_icinde, kayit_birak = threading.Event(), threading.Event()
lisans_sirasinda: dict = {}


def yavas_lisans(kod):  # lisans kaydı sürerken öbür bakım işleri ve izleme denenir
    LISANS_KAYDI.append(kod)
    kayit_icinde.set()
    kayit_birak.wait(10)


studio_kurulum.lisans_kaydet = yavas_lisans
dene_suruyor = threading.Event()
studio.dene = lambda *a, **k: (dene_suruyor.wait(10), {"hazir": True, "sure_sn": 0.0})[1]
lisans_yaniti: list = []
t = threading.Thread(target=lambda: lisans_yaniti.append(post("/api/studio/lisans", {"kod": "sinama-kodu"})), daemon=True)
t.start()
kayit_icinde.wait(5)
yuva = uygulama.AKTIF
lisans_sirasinda["kurulum"] = uygulama.is_baslat("studio-kurulum", "AugeLab Studio kurulumu", lambda is_: {})
lisans_sirasinda["dene"] = post("/api/studio/dene", {})
lisans_sirasinda["lisans"] = post("/api/studio/lisans", {"kod": "ikinci"})
lisans_sirasinda["video"] = uygulama.is_baslat("video", "Video analizi", lambda is_: {})
lisans_sirasinda["izle"] = uygulama.izleme_baslat("c1")
denetle("lisans kaydı sürerken Studio kurulumu, Studio testi, ikinci lisans kaydı, başka iş ve izleme başlamaz",
        lisans_sirasinda["kurulum"][0] is False and lisans_sirasinda["dene"][0] == 409 and lisans_sirasinda["lisans"][0] == 409
        and lisans_sirasinda["video"][0] is False and lisans_sirasinda["izle"][0] is False and LISANS_KAYDI == ["sinama-kodu"]
        and durum("c1") != "calisiyor", lisans_sirasinda)
kayit_birak.set()
t.join(10)
denetle("kayıt bitince doğrulama aynı yuvada, arada boşluk olmadan başladı (409 yok)",
        lisans_yaniti and lisans_yaniti[0][0] == 200 and uygulama.AKTIF is yuva and yuva.tur == "studio-dene" and yuva.durum == "calisiyor",
        (lisans_yaniti, yuva.durum))
denetle("doğrulama sürerken de başka bakım işi ve izleme başlamaz",
        uygulama.is_baslat("studio-kurulum", "AugeLab Studio kurulumu", lambda is_: {})[0] is False
        and uygulama.izleme_baslat("c1")[0] is False)
dene_suruyor.set()
bekle(lambda: yuva.durum != "calisiyor")
denetle("doğrulama bitince yuva boşaldı, izleme yine başlatılabilir", yuva.durum == "bitti" and post("/api/is/izle", {"kod": "s1"})[0] == 200
        and bekle(lambda: "s1" in CALISAN), yuva.durum)
post("/api/izleme/durdur", {"kod": "s1"})
bekle(lambda: durum("s1") != "calisiyor")
studio.dene = lambda *a, **k: {"hazir": True, "sure_sn": 0.0}


def yuva_bos():
    ok_, _ = uygulama.is_baslat("test", "yuva denemesi", lambda is_: {})
    bekle(lambda: uygulama.AKTIF.durum != "calisiyor")
    return ok_


studio_kurulum.lisans_kaydet = lambda kod: (_ for _ in ()).throw(SystemExit("Lisans kodu geçersiz."))
st, y = post("/api/studio/lisans", {"kod": "yanlis"})
denetle("lisans kaydı reddedilince (SystemExit) 400 döner, yuva boşalır", st == 400 and "geçersiz" in y["hata"] and yuva_bos(), (st, y))
studio_kurulum.lisans_kaydet = lambda kod: (_ for _ in ()).throw(RuntimeError("beklenmeyen"))
st, y = post("/api/studio/lisans", {"kod": "x"})
denetle("lisans kaydında beklenmeyen hata: 500, yuva boşalır", st == 500 and "kaydedilemedi" in y["hata"] and yuva_bos(), (st, y))
studio_kurulum.lisans_kaydet = lambda kod: LISANS_KAYDI.append(kod)
asil_kaydet = studio.kaydet
studio.kaydet = lambda **d: (_ for _ in ()).throw(PermissionError("durum dosyası yazılamadı"))
st, y = post("/api/studio/lisans", {"kod": "x"})
studio.kaydet = asil_kaydet
denetle("lisans kaydından sonra durum dosyası yazılamazsa: anlaşılır ileti, yuva boşalır, izleme başlatılabilir",
        st == 500 and "kaydedildi" in y["hata"] and "yazılamadı" in y["hata"] and uygulama.AKTIF.durum == "hata" and yuva_bos()
        and uygulama.izleme_baslat("s1")[0] is True and bekle(lambda: "s1" in CALISAN), (st, y))
post("/api/izleme/durdur", {"kod": "s1"})
bekle(lambda: durum("s1") != "calisiyor")

print("Örnek ve video analizi izlenen kodu kullanmaz")
uygulama.kameralari_olustur([{"kod": kod_, "ad": f"Örnek {kod_}", "kamera": k_} for kod_, k_ in (
    ("o1", {"tur": "rtsp", "adres": "rtsp://10.0.0.21/a"}), ("o2", {"tur": "dosya", "yol": "o2.mp4"}),
    ("o3", {"tur": "rtsp", "adres": "rtsp://10.0.0.23/a"}))])
post("/api/is/izle", {"kod": "o1"})
post("/api/is/izle", {"kod": "o3"})
bekle(lambda: {"o1", "o3"} <= CALISAN)
a3 = json.loads(uygulama.ayar_yolu("o3").read_text(encoding="utf-8"))
a3["kamera"] = {"tur": "dosya", "yol": "o3.mp4"}  # izlenirken video dosyasına çevrildi
uygulama.ayar_yolu("o3").write_text(json.dumps(a3), encoding="utf-8")
TEMIZLENEN, COZULEN = [], []
asil_kodlar, asil_temizle, asil_analiz = yollar.ornek_kodlar, uygulama._ornegi_temizle, uygulama.studioda_analiz
uygulama.yollar.ornek_kodlar = lambda: ["o1", "o2", "o3"]
uygulama._ornegi_temizle = lambda kod: TEMIZLENEN.append(kod)
uygulama.studioda_analiz = lambda is_, kod, en_cok_sn=1800.0: COZULEN.append(kod)
ok, m = uygulama.is_baslat("ornek", "Örnek analiz", uygulama.is_ornek)
bekle(lambda: uygulama.AKTIF.durum != "calisiyor")
denetle("örnek analiz canlı kaynaklı ve izlenen kodları atlar; yalnız dosya kaynaklı örnek temizlenip çözümlenir",
        ok and TEMIZLENEN == ["o2"] and COZULEN == ["o2"] and uygulama.AKTIF.durum == "bitti", (TEMIZLENEN, COZULEN, uygulama.AKTIF.durum))
denetle("izlemeler örnek analizden etkilenmedi", {"o1", "o3"} <= CALISAN and durum("o1") == durum("o3") == "calisiyor")
ok, m = uygulama.is_baslat("video", "Video analizi", uygulama.is_video, "o3")
bekle(lambda: uygulama.AKTIF.durum != "calisiyor")
denetle("video analizi izlenen kodu reddeder", ok and uygulama.AKTIF.durum == "hata" and "canlı izleniyor" in (uygulama.AKTIF.hata_metni or "")
        and COZULEN == ["o2"] and "o3" in CALISAN, uygulama.AKTIF.hata_metni)
video_suruyor = threading.Event()
uygulama.studioda_analiz = lambda is_, kod, en_cok_sn=1800.0: (COZULEN.append(kod), video_suruyor.wait(10))
ok, m = uygulama.is_baslat("video", "Video analizi", uygulama.is_video, "o2")
bekle(lambda: uygulama.AKTIF.kod == "o2")
a2 = json.loads(uygulama.ayar_yolu("o2").read_text(encoding="utf-8"))
a2["kamera"] = {"tur": "rtsp", "adres": "rtsp://10.0.0.22/a"}  # çözümlenirken canlı kaynağa çevrildi
uygulama.ayar_yolu("o2").write_text(json.dumps(a2), encoding="utf-8")
st, y = post("/api/is/izle", {"kod": "o2"})
denetle("aynı kodda video analizi sürerken izleme başlamaz", st == 409 and "analizi sürüyor" in y["hata"] and durum("o2") is None, (st, y))
video_suruyor.set()
bekle(lambda: uygulama.AKTIF.durum != "calisiyor")
uygulama.yollar.ornek_kodlar, uygulama._ornegi_temizle, uygulama.studioda_analiz = asil_kodlar, asil_temizle, asil_analiz
for kod_ in ("o1", "o3"):
    post("/api/izleme/durdur", {"kod": kod_})
for kod_ in ("o2", "s1"):
    uygulama.izleme_istenmez(kod_)
bekle(lambda: not ({"o1", "o3"} & CALISAN))

print("Planlayıcı eski listeyle gelirse")
post("/api/is/izle", {"kod": "c3"})
bekle(lambda: "c3" in CALISAN)
post("/api/izleme/durdur", {"kod": "c3"})
bekle(lambda: durum("c3") == "durduruldu")
asil_istenen = uygulama.istenen_izlemeler
uygulama.istenen_izlemeler = lambda: ["c3"]  # planlayıcı listeyi kullanıcı durdurmadan hemen önce okumuş gibi
basladi = uygulama.izleme_planla()
uygulama.istenen_izlemeler = asil_istenen
denetle("eski listeyle gelen planlayıcı, kilit altındaki güncel listeye bakar ve başlatmaz",
        basladi == [] and durum("c3") == "durduruldu" and "c3" not in CALISAN and "c3" not in uygulama._izleme_listesi(), basladi)

print("Kapanış")
uygulama.EN_COK_CANLI = 8
uygulama.izleme_istenmez("c4")
for kod_ in ("c1", "c2"):
    post("/api/is/izle", {"kod": kod_})
bekle(lambda: CALISAN >= {"c1", "c2"})
onceki_liste = sorted(uygulama.istenen_izlemeler())
uygulama.is_baslat("video", "Video analizi", lambda is_: (is_.dur.wait(10), {})[1])
tek = uygulama.AKTIF
# kapanış bayrağı izleme kilidi tutulurken kurulmaz: kilit bırakılana kadar bekler (kilit sırası IS_KILIDI -> _IZLEME_KILIDI)
uygulama._IZLEME_KILIDI.acquire()
t = threading.Thread(target=uygulama.kapanis_temizligi, args=(10,), daemon=True)
t0 = time.monotonic()
t.start()
time.sleep(0.3)
bayrak_erken = uygulama.KAPANIYOR.is_set()
uygulama._IZLEME_KILIDI.release()
t.join(15)
denetle("kapanış bayrağı izleme kilidi tutulurken kurulmaz", not bayrak_erken and uygulama.KAPANIYOR.is_set())
denetle("kapanış bütün izlemeleri ve tek seferlik işi birlikte durdurdu",
        durum("c1") == durum("c2") == "durduruldu" and tek.durum == "durduruldu" and not CALISAN and time.monotonic() - t0 < 8,
        (durum("c1"), durum("c2"), tek.durum, CALISAN))
denetle("kapanışta izlenmesi istenen liste silinmez", sorted(uygulama.istenen_izlemeler()) == onceki_liste == ["c1", "c2"], onceki_liste)
st, y = post("/api/is/izle", {"kod": "c3"})
denetle("kapanışta yeni izleme isteği reddedilir ve kaydedilmez", st == 409 and "kapanıyor" in y["hata"]
        and sorted(uygulama.istenen_izlemeler()) == ["c1", "c2"], (st, y))
denetle("kapanışta planlayıcı hiçbir şey başlatmaz", uygulama.izleme_planla() == [] and not CALISAN)
ok, m = uygulama.is_baslat("test", "kapanıştan sonra", lambda is_: {})
denetle("kapanışta tek seferlik iş de başlamaz", not ok and "kapanıyor" in m)
iz = uygulama.izleme_durumlari()
denetle("panelde kapanışta istenen kameralar 'açılışta başlar'", "açılışta" in (iz["c1"]["bekleme"] or ""), iz.get("c1"))

sunucu.shutdown()
kalan = [ad for ad, ok in sonuc if not ok]
print(f"\n{len(sonuc) - len(kalan)}/{len(sonuc)} denetim geçti" + (f" · kalanlar: {kalan}" if kalan else ""))
sys.exit(1 if kalan else 0)
