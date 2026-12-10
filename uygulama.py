"""Duruş Kamera: çift tıklayınca veri klasörünü kurar, yerel sunucuyu başlatır ve tarayıcıda açar.

Sunucu varsayılan olarak yalnızca 127.0.0.1'i dinler. Ayarlar'da ağ erişimi açılırsa bütün ağ arayüzlerini dinler;
ağdan gelen istekler yalnızca API anahtarıyla /api/v1/... adreslerini okuyabilir (durum parçalarının kareleri dahil).

Ekranlar tek sayfadır (web/index.html); veriler /api/... adreslerinden JSON olarak gelir.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hmac
import io
import itertools
import json
import mimetypes
import os
import re
import secrets
import shutil
import socket
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlparse

import yollar

VARSAYILAN_PORT = 8850
KOD_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
TURLER = {
    ".html": "text/html; charset=utf-8", ".json": "application/json; charset=utf-8", ".jpg": "image/jpeg",
    ".mp4": "video/mp4", ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".png": "image/png", ".ico": "image/x-icon", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
}

# ---------------------------------------------------------------- arka plan işleri


class Is:
    """Arka planda çalışan bir iş (örnek analiz, bağlantı denemesi, kalibrasyon, bir kameranın canlı izlemesi) ve ekrana yazdıkları."""

    _sayac = itertools.count(1)  # tek seferlik işler ve izlemeler ayrı kilitlerle başlar: numara kilitsiz, tekrarsız verilir

    def __init__(self, tur: str, baslik: str):
        self.no = next(Is._sayac)
        self.tur, self.baslik = tur, baslik
        self.kod: str | None = None  # işin o anda çalıştığı kamera (varsa)
        self.satirlar: list[str] = []
        self._yarim = ""
        self.durum = "calisiyor"
        self.sonuc: dict = {}
        self.hata_metni: str | None = None  # iş hatayla bittiyse nedeni (canlı izlemede yeniden deneme kararı buna bakar)
        self.mudahale: bool | None = None   # motor hatasında açık listeyle verilen karar (None: metinden karar verilir)
        self.bas, self.bitis = time.time(), None
        self.dur = threading.Event()
        self.kilit = threading.Lock()

    def ekle(self, metin: str) -> None:
        with self.kilit:
            parca = (self._yarim + metin.replace("\r\n", "\n").replace("\r", "\n")).split("\n")
            self._yarim = parca.pop()
            for s in parca:
                s = s.rstrip()
                if not s:
                    continue
                self.satirlar.append(s)
            del self.satirlar[:-400]

    def ozet(self) -> dict:
        with self.kilit:
            satirlar = self.satirlar + ([self._yarim] if self._yarim.strip() else [])
        return {"no": self.no, "tur": self.tur, "baslik": self.baslik, "kod": self.kod, "durum": self.durum, "satirlar": satirlar[-80:],
                "sonuc": self.sonuc, "sure": round((self.bitis or time.time()) - self.bas, 1), "durduruluyor": self.dur.is_set()}


class Yonlendirici(io.TextIOBase):
    """print() çıktısını, o anda hangi işin iş parçacığındaysa o işin kaydına da yazar."""

    def __init__(self, asil):
        self.asil = asil
        self.yerel = threading.local()

    @property
    def encoding(self):
        return "utf-8"

    def write(self, s):
        is_ = getattr(self.yerel, "is_", None)
        if is_ is not None:
            is_.ekle(s)
        if self.asil is not None:
            try:
                self.asil.write(s)
            except UnicodeEncodeError:
                kod = getattr(self.asil, "encoding", None) or "ascii"
                self.asil.write(s.encode(kod, "replace").decode(kod))
            except Exception:
                pass
        return len(s)

    def flush(self):
        if self.asil is not None:
            try:
                self.asil.flush()
            except Exception:
                pass

    def isatty(self):
        return False


DINLENEN = {"adres": "127.0.0.1", "port": VARSAYILAN_PORT, "ag": []}  # sunucunun dinlediği adres (başlarken dolar)
YON_OUT = Yonlendirici(sys.stdout)
YON_ERR = Yonlendirici(sys.stderr)
AKTIF: Is | None = None  # tek seferlik iş (canlı izlemeler IZLEMELER'de, kamera başına)
IS_KILIDI = threading.Lock()
# Program kapanmaya başlayınca IS_KILIDI ve _IZLEME_KILIDI birlikte tutulurken kurulur: ondan sonra yeni iş, yeni izleme ya da
# izleme isteği kabul edilmez.
KAPANIYOR = threading.Event()
KAPANIYOR_METNI = "Duruş Kamera kapanıyor; yeni iş başlatılamaz."


def is_baslat(tur: str, baslik: str, fn, *args) -> tuple[bool, str]:
    """Tek seferlik işler (bağlantı denemesi, video analizi, örnek analiz, Studio kurulumu ve denemesi): aynı anda bir tane.
    Canlı izleme bu sıraya girmez, kamera başına ayrı çalışır (izleme_baslat): izlemeler bu işleri, bu işler izlemeleri
    bekletmez."""
    is_, m = yuva_ayir(tur, baslik)
    if is_ is None:
        return False, m
    _is_calistir(is_, fn, *args)
    return True, ""


def yuva_ayir(tur: str, baslik: str, engel_turu: str | None = None) -> tuple["Is | None", str]:
    """Tek seferlik iş yuvasını (AKTIF) bu iş için ayırır: dönüş (iş, "") ya da (None, neden). Yuva ayrıldıktan sonra başka
    hiçbir tek seferlik iş (Studio kurulumu, lisans kaydı, Studio denemesi dahil) başlayamaz, Studio işi sürerken yeni izleme
    de başlamaz. Ayıran, işi _is_calistir ile çalıştırmalı ya da _isi_bitir ile bitirmelidir (her hata yolunda)."""
    global AKTIF
    with IS_KILIDI:
        if KAPANIYOR.is_set():
            return None, KAPANIYOR_METNI
        if AKTIF is not None and AKTIF.durum == "calisiyor":
            return None, f"Şu an \"{AKTIF.baslik}\" çalışıyor. Bitmesini bekleyin ya da durdurun."
        with _IZLEME_KILIDI:  # kilit sırası IS_KILIDI -> _IZLEME_KILIDI
            engel = _studio_isi_engeli(engel_turu or tur)
            if engel:
                return None, engel
            is_ = Is(tur, baslik)
            AKTIF = is_
    return is_, ""


def _isi_bitir(is_: Is, metin: str | None = None) -> None:
    """Ayrılmış ama iş parçacığında çalıştırılmayan işi hatayla bitirir: yuva boşalır."""
    if metin:
        is_.ekle(metin + "\n")
    is_.hata_metni = metin
    is_.bitis = time.time()
    is_.durum = "hata"


# Studio'nun kendisine dokunan tek seferlik işler: kurulum Studio'yu günceller, lisans kontrolü (lisans kaydından sonra da
# çalışır) Studio'yu ve motor dosyalarını yeniden hazırlar. Canlı izlenen kamera varken başlatılmazlar (izlemeler sessizce
# durdurulmaz: ölçüm kullanıcı bilmeden kesilmesin); bunlar sürerken de yeni izleme başlamaz (izleme_baslat).
STUDIO_ISLERI = {"studio-kurulum": "kurulumu", "studio-dene": "lisans kontrolü", "studio-lisans": "lisans kaydı"}


def _studio_isi_engeli(tur: str) -> str | None:
    """Studio işi canlı izleme sürerken başlatılamıyorsa nedeni. _IZLEME_KILIDI tutulurken çağrılır."""
    if tur not in STUDIO_ISLERI:
        return None
    n = sum(1 for i in IZLEMELER.values() if i.durum == "calisiyor")
    if not n:
        return None
    return (f"{n} kamera canlı izleniyor. AugeLab Studio {STUDIO_ISLERI[tur]} çalışan Studio süreçlerini etkiler; izleme "
            "sessizce durdurulmaz. Önce Ayarlar'da kameraların izlemesini durdurun, iş bitince yeniden başlatın.")


def _is_calistir(is_: Is, fn, *args) -> None:
    """İşi kendi iş parçacığında çalıştırır; print çıktısı işin kaydına düşer, sonuç ve durum işe yazılır."""

    def calis():
        YON_OUT.yerel.is_ = YON_ERR.yerel.is_ = is_
        try:
            sonuc = fn(is_, *args)
            is_.sonuc = sonuc or {}
            # "tamamlandi": iş, geç gelen bir durdurma etkili olmadan önce bitti; durdurulmuş gösterilmez
            durduruldu = is_.dur.is_set() and not is_.sonuc.get("tamamlandi")
            is_.durum = "hata" if is_.sonuc.get("hata") else ("durduruldu" if durduruldu else "bitti")
        except SystemExit as e:
            if e.code not in (None, 0):
                if not isinstance(e.code, int):
                    print(str(e.code), flush=True)
                    is_.hata_metni = str(e.code)
                is_.durum = "hata"
            else:
                is_.durum = "bitti"
        except Exception as e:  # beklenmeyen hata: ayrıntı konsola, kısa mesaj ekrana
            traceback.print_exc(file=sys.__stderr__)
            print(f"Hata: {e}", flush=True)
            is_.hata_metni = str(e)
            is_.durum = "hata"
        finally:
            YON_OUT.yerel.is_ = YON_ERR.yerel.is_ = None
            is_.bitis = time.time()

    threading.Thread(target=calis, name=f"is-{is_.no}", daemon=True).start()


def ayar_yolu(kod: str) -> Path:
    return yollar.AYAR / f"{kod}.json"


class AyarHatasi(Exception):
    """Kamera ayarı kaydedilemedi; ileti kullanıcıya gösterilir."""


_AYAR_KILIDI = threading.Lock()  # ayar dosyalarını yazan bütün işlemler: aynı anda gelen iki kayıt birbirinin arasına giremez


def _ayar_metni_yaz(dosya, ayar: dict) -> None:
    dosya.write(json.dumps(ayar, ensure_ascii=False, indent=1))


def _ayar_sil(kod: str) -> None:
    ayar_yolu(kod).unlink(missing_ok=True)


def _ayar_hazirla(ayar) -> tuple[str, dict, list[str]]:
    """Gelen ayarı denetler: (kısa kod, şifresi temizlenmiş ayar, notlar)."""
    if not isinstance(ayar, dict):
        raise AyarHatasi("Ayar okunamadı.")
    kod = str(ayar.get("kod", ""))
    if not KOD_RE.match(kod):
        raise AyarHatasi("Kısa kod yalnızca küçük harf (a-z), rakam, - ve _ içerebilir (ör. depo2).")
    if kod in yollar.ORNEK_ADLARI:
        raise AyarHatasi(f"\"{kod}\" örnek kameralara ait. Başka bir kısa kod yazın (ör. {kod}2).")
    ayar = json.loads(json.dumps(ayar))  # kopya: çağıranın verisi değişmesin
    ayar["kod"] = kod
    return kod, ayar, sifreyi_temizle(ayar)


def kameralari_olustur(ayarlar) -> dict:
    """Yeni kameraları tek işlemde oluşturur: ya hepsi yazılır ya hiçbiri (toplu kanal ekleme).

    Var olan bir kameranın üstüne yazılmaz. Denetim ve yazma tek kilit altında yapılır ve her dosya "yoksa oluştur" ile
    açılır: aynı anda gelen iki istekten yalnızca biri başarılı olur. Yazarken hata çıkarsa bu çağrının oluşturduğu
    dosyalar silinir; silinemeyen olursa adı iletide açıkça yazılır."""
    if not isinstance(ayarlar, list) or not 1 <= len(ayarlar) <= 64:
        raise AyarHatasi("Bir seferde 1 ile 64 arasında kamera eklenebilir.")
    hazir = [_ayar_hazirla(a) for a in ayarlar]
    kodlar = [kod for kod, _, _ in hazir]
    yinelenen = sorted({k for k in kodlar if kodlar.count(k) > 1})
    if yinelenen:
        raise AyarHatasi(f"Aynı kısa kod birden çok kez geçiyor: {', '.join(yinelenen)}. Hiçbiri eklenmedi.")
    with _AYAR_KILIDI:
        yollar.AYAR.mkdir(parents=True, exist_ok=True)
        varolan = [k for k in kodlar if ayar_yolu(k).exists()]
        if varolan:
            raise AyarHatasi(f"Bu kodlarla kamera zaten var: {', '.join(varolan)}. Üstlerine yazılmadı; hiçbiri eklenmedi.")
        olusan: list[str] = []
        try:
            for kod, ayar, _ in hazir:
                dosya = open(ayar_yolu(kod), "x", encoding="utf-8")  # "x": dosya varsa hata verir, var olanı ezmez
                olusan.append(kod)
                with dosya:
                    _ayar_metni_yaz(dosya, ayar)
        except OSError as e:
            kalan = []
            for kod in olusan:  # yalnızca bu çağrının oluşturdukları geri alınır
                try:
                    _ayar_sil(kod)
                except OSError:
                    kalan.append(kod)
            neden = "aynı kodla bir kamera az önce oluşturulmuş" if isinstance(e, FileExistsError) else f"dosya yazılamadı ({type(e).__name__})"
            raise AyarHatasi(f"Kameralar eklenemedi: {neden}. " + ("Hiçbiri eklenmedi." if not kalan else
                             f"Geri alınamayan kayıtlar kaldı: {', '.join(kalan)}. Bunları Ayarlar'dan silin.")) from None
    return {"kodlar": kodlar, "notlar": sorted({n for _, _, notlar in hazir for n in notlar})}


def kanal_ayarlari(taban, kanallar, profiller=None) -> list[dict]:
    """Bir kayıt cihazının kanalları için kamera ayarlarını üretir: `taban` formdaki ayardır (kod, ad, bağlantı, kurallar).

    Her kanal `<kod>-k<n>` koduyla ayrı bir kamera olur; lamba, hareket ve operatör bölgeleri boş başlar. `profiller` verilirse
    (ONVIF: cihazdan okunan profil listesi) kanalın profil ve görüntü kaynağı belirteçleri de yazılır: kamera, cihaz
    profilleri sonradan başka sırayla bildirse de aynı fiziksel kanala bağlanır. Listede profili olmayan kanal reddedilir."""
    if not isinstance(taban, dict) or not isinstance(taban.get("kamera"), dict):
        raise AyarHatasi("Ayar okunamadı.")
    kod = str(taban.get("kod", ""))
    if not KOD_RE.match(kod):
        raise AyarHatasi("Önce kısa kodu yazın (ör. nvr1): kanallar nvr1-k1, nvr1-k2… olarak eklenir.")
    if not taban["kamera"].get("ip"):
        raise AyarHatasi("Önce kayıt cihazının IP adresini yazın.")
    try:
        kanallar = [int(n) for n in kanallar]
    except (TypeError, ValueError):
        raise AyarHatasi("Kanal listesi okunamadı.") from None
    if not 1 <= len(kanallar) <= 64 or len(set(kanallar)) != len(kanallar) or min(kanallar) < 1:
        raise AyarHatasi("Kanal sayısı 1 ile 64 arasında olmalı ve her kanal bir kez geçmeli.")
    if taban["kamera"].get("tur") == "onvif" and not (isinstance(profiller, list) and profiller):
        # ONVIF'te kanal, kalıcı profil ve kaynak belirteciyle kaydedilir; liste gelmediyse belirteçsiz ayar yazılmaz
        raise AyarHatasi("ONVIF kanalları eklenmeden önce cihazın kanalları ve profilleri listelenmeli; hiçbiri eklenmedi.")
    if taban["kamera"].get("tur") != "onvif":
        profiller = None  # markaya göre RTSP: kanal adresin içindedir, belirteç yoktur
    out = []
    for n in kanallar:
        kamera = {a: v for a, v in taban["kamera"].items() if a not in ("profil", "profil_ad", "kaynak")}
        kamera["kanal"] = n
        if profiller is not None:
            aday = sorted((p for p in profiller if isinstance(p, dict) and p.get("kanal") == n and p.get("belirtec") and p.get("kaynak")),
                          key=lambda p: int(p.get("en") or 0) * int(p.get("boy") or 0))
            if not aday:
                raise AyarHatasi(f"Cihazın bildirdiği profiller arasında {n}. kanal yok; hiçbiri eklenmedi. Kanalları yeniden listeleyin.")
            p = aday[-1] if kamera.get("akis") == "ana" else aday[0]
            kamera.update(profil=str(p["belirtec"]), kaynak=str(p["kaynak"]),
                          profil_ad=f"Kanal {n} · {p.get('ad') or p['belirtec']} · {p.get('kodlama', '')} {p.get('en', 0)}×{p.get('boy', 0)}")
        out.append({**taban, "kod": f"{kod}-k{n}", "ad": f"{taban.get('ad') or kod} · Kanal {n}", "kamera": kamera, "lambalar": [], "hareket": [],
                    "operator": None})
    return out


def ayar_oku(kod: str) -> dict:
    yol = ayar_yolu(kod)
    if not yol.exists():
        raise SystemExit(f"Ayar bulunamadı: {kod}")
    return json.loads(yol.read_text(encoding="utf-8"))


def _bildir(degisimler: list[dict]) -> None:
    """Yeni durum değişimlerini tanımlı çıkışlara iletir. Ayrı iş parçacığında: yavaş ya da yeniden denenen bir çıkış
    (Telegram) kuyruğun içeri alınmasını bekletmez."""
    import baglanti

    def gonder():
        for satir in baglanti.gonder(degisimler):
            print(satir, flush=True)

    threading.Thread(target=gonder, name="cikis", daemon=True).start()


def _studio(korutin):
    import asyncio

    return asyncio.run(korutin)


def is_studio_dene(is_: Is) -> dict:
    """Studio lisansını bir kez kontrol eder: Studio arka planda kısa süre çalışır, kişi modeli açılır (korumalı paketin
    lisansı burada doğrulanır). Sonuç saklanır; sonraki açılışlarda yeniden yapılmaz."""
    import studio

    engel = _model_indirme_engeli()  # deneme modeli açar: model yokken denenirse sonuç yanlışlıkla "hazır değil" kalırdı
    if engel:
        raise SystemExit(engel)
    print("Lisans kontrol ediliyor…", flush=True)
    try:
        studio.dene()
    except studio.StudioHatasi as e:
        raise SystemExit(str(e)) from None
    finally:
        _STUDIO["an"] = 0.0
    print("Hazır: lisans doğrulandı.", flush=True)
    return {}


def _tespit_hatasi(neden: str | None) -> str:
    return (f"AugeLab Studio'daki analiz çalışmıyor ({neden}). Makine durumu ölçülemiyor; "
            "model dosyasını ve AugeLab Studio lisansınızı kontrol edin.")


KUYRUK_BOSALMADI = ("Studio'dan gelen son kayıtlar işlenemedi (kuyruk boşalmadı). Açık parçalar olduğu gibi bırakıldı; "
                    "veri klasöründeki kuyruk klasörüne bakın.")


def _sahneyi_kapat(kod: str, durdur, bekle_sn: float) -> str | None:
    """Sahneyi durdurur (`durdur()`: durdurma işini veren işlev) ve kameranın kuyruğunun boşalmasını bekler.

    Dönüş: her şey yolundaysa None; durdurma doğrulanamadıysa ya da kuyruk bekleme süresinde boşalmadıysa nedeni.
    Neden dönerse çağıran açık parçaları kapatmaz ve işi hatayla bitirir: sahne hâlâ kayıt
    bırakıyor olabilir ya da işlenmemiş kayıtlar vardır."""
    import kuyruk

    try:
        _studio(durdur())
    except Exception as e:
        return (f"AugeLab Studio sürecinin durduğu doğrulanamadı ({type(e).__name__}: {e}). Açık parçalar "
                "olduğu gibi bırakıldı. Programı kapatıp yeniden açın.")
    time.sleep(bekle_sn)  # sahnenin son kayıtları kuyruğa düşsün
    if not kuyruk.bosalsin(kod):  # bu koşunun bütün kayıtları içeri alınmalı
        return KUYRUK_BOSALMADI
    return None


def studioda_analiz(is_: Is, kod: str, en_cok_sn: float = 1800.0) -> None:
    """Kameranın video dosyasını AugeLab Studio'daki sahnede baştan sona çalıştırır; durum parçaları kuyruktan panele düşer."""
    import kuyruk
    import studio

    ayar = ayar_oku(kod)
    print("  AugeLab Studio hazırlanıyor (arayüzsüz; pencere açılmaz)", flush=True)
    bilgi = _studio(studio.sahne_kur(kod, ayar))
    kuyruk.BITENLER.pop(kod, None)
    kuyruk.HATALAR.pop(kod, None)

    async def baslat():
        kosu = await studio.yeni_kosu(bilgi, kod)
        await studio.calistir(bilgi, int(en_cok_sn * 1000))
        return kosu

    kosu = _studio(baslat())  # kuyruk kayıtları bu numarayı taşır: önceki çalıştırmadan kalan kayıt bu işe sayılmaz
    hata: BaseException | None = None
    print("  sahne AugeLab Studio'da arayüzsüz çalışıyor (ilk çalıştırmada Studio'nun ve modelin yüklenmesi biraz sürer)", flush=True)
    bas = time.time()
    try:
        while True:
            if kuyruk.kosu_hatasi(kod, kosu):  # "bitti" kaydıyla aynı anda gelse de hata önce gelir
                raise SystemExit(_tespit_hatasi(kuyruk.kosu_hatasi(kod, kosu)))
            if kuyruk.kosu_bitti(kod, kosu):
                break
            if studio.kosu_sorunu(bilgi):
                raise SystemExit(studio.kosu_sorunu(bilgi))
            if is_.dur.is_set():
                print("  durduruldu", flush=True)
                break
            if time.time() - bas > en_cok_sn:
                raise SystemExit("AugeLab Studio'daki analiz beklenen sürede bitmedi.")
            son = kuyruk.SON_KAYIT.get(kod, 0.0)
            # ilk kayıttan önce daha uzun beklenir: motor yenilendiyse Studio blokları ve modeli baştan yükler
            if time.time() - max(bas, son) > (90 if son > bas else 240):
                raise SystemExit("AugeLab Studio'dan uzun süredir kayıt gelmedi. Kurulum sihirbazındaki “Studio’yu dene” adımıyla kontrol edin.")
            time.sleep(0.5)
    except BaseException as e:  # iş hatası: sahne yine de kapatılır, hata aşağıda yeniden yükseltilir
        hata = e
    # Temizlik (açık parçaları kapatma) yalnızca sahnenin durduğu doğrulandıysa ve bu koşunun bütün
    # kuyruk kayıtları içeri alındıysa yapılır; değilse hiçbir şey değişmez ve iş hatayla biter.
    sorun = _sahneyi_kapat(kod, lambda: studio.durdur(bilgi), 1.2)
    if sorun is not None:
        print("  uyarı: " + sorun, flush=True)
    elif not kuyruk.kosu_bitti(kod, kosu) or kuyruk.kosu_hatasi(kod, kosu):  # hata ya da durdurma: süren parça kapanış kaydı bırakamadı
        _acik_parcalari_kapat(kod)
    if hata is not None:
        raise hata
    if kuyruk.kosu_hatasi(kod, kosu):  # bu koşunun hata kaydı "bitti"den sonra, son kayıtlarla işlenmiş olabilir
        raise SystemExit(_tespit_hatasi(kuyruk.kosu_hatasi(kod, kosu)))
    if sorun is not None:
        raise SystemExit(sorun)


def _acik_parcalari_kapat(kod: str) -> None:
    """Sahne durdurulduğunda süren parça kapanış kaydı bırakamaz: panelde "sürüyor" kalmasın. Bitişi, kameranın son ölçümü
    (30 sn'de bir gelir) ya da parçanın başıdır; kamera izlenmeyen süre çalışma ya da duruş sayılmaz."""
    import depo

    depo.yaz("UPDATE parca SET bit = MAX(bas, COALESCE((SELECT MAX(zaman) FROM olcum WHERE olcum.kamera = parca.kamera), bas)), "
             "sure_sn = MAX(0, (julianday(MAX(bas, COALESCE((SELECT MAX(zaman) FROM olcum WHERE olcum.kamera = parca.kamera), bas))) "
             "- julianday(bas)) * 86400) WHERE kamera = ? AND bit IS NULL", kod)


def _ornegi_temizle(kod: str) -> None:
    import depo

    depo.kamera_sil(kod, yalniz_ornek=True)
    for f in (yollar.CIKTI / kod).glob("*") if (yollar.CIKTI / kod).is_dir() else []:
        f.unlink(missing_ok=True)


def is_ornek(is_: Is) -> dict:
    import kuyruk

    kodlar = yollar.ornek_kodlar()
    if not kodlar:
        raise SystemExit("Bu sürümde örnek video yok. Bir kamera ya da video dosyası ekleyin.")
    for n, kod in enumerate(kodlar, 1):
        if is_.dur.is_set():
            print("Durduruldu.", flush=True)
            return {}
        ayar = ayar_oku(kod)
        if (ayar.get("kamera") or {}).get("tur") != "dosya":
            # örnek kodu canlı bir kaynağa çevrilmiş: kayıtları silinmez, Studio koşusu başlatılmaz
            print(f"[{n}/{len(kodlar)}] {ayar.get('ad', kod)} atlandı: bu kod artık canlı bir kameraya ait.", flush=True)
            continue
        engel = _kodu_ayir(is_, kod)
        if engel:
            print(f"[{n}/{len(kodlar)}] {ayar.get('ad', kod)} atlandı: {engel}", flush=True)
            continue
        print(f"[{n}/{len(kodlar)}] {ayar.get('ad', kod)} AugeLab Studio'da analiz ediliyor…", flush=True)
        t0 = time.time()
        _ornegi_temizle(kod)
        # örnek bugünün verisi olarak görünsün: videonun başı, analizin başladığı an sayılır
        ayar["kamera"]["baslangic"] = dt.datetime.now().replace(microsecond=0).isoformat()
        with _AYAR_KILIDI:
            ayar_yolu(kod).write_text(json.dumps(ayar, ensure_ascii=False, indent=1), encoding="utf-8")
        kuyruk.SON_KAYIT.pop(kod, None)
        studioda_analiz(is_, kod)
        print(f"[{n}/{len(kodlar)}] bitti ({time.time() - t0:.0f} sn).", flush=True)
    return {"git": "#/"}


def is_test(is_: Is, kod: str, sifre: str | None) -> dict:
    import kamera

    ayar = ayar_oku(kod)
    r = kamera.test(ayar, ayar_yolu(kod), sifre, dur=is_.dur)
    if r == 2:  # kare yazılmadan önce durduruldu: hiçbir şey kaydedilmedi
        return {}
    if r != 0:
        return {"hata": True}
    return {"kare": f"/ayar/_kare_{kamera.kod(ayar, ayar_yolu(kod))}.jpg?t={int(time.time())}", "kod": kod,
            "tamamlandi": True}  # kare kaydedildi: geç gelen bir durdurma denemeyi "durduruldu"ya çevirmez


def is_izle(is_: Is, kod: str, sifre: str | None, dakika: float) -> dict:
    """Canlı kamerayı AugeLab Studio'daki sahnede durdurulana kadar izler; durum değişimleri anında panele düşer.

    Her canlı kamera bu işi kendi iş parçacığında, kendi Studio süreciyle yürütür (izleme_baslat); `dakika` kullanılmaz."""
    import kamera
    import kuyruk
    import studio

    ayar = ayar_oku(kod)
    if (ayar.get("kamera") or {}).get("tur") not in CANLI_TURLER:
        raise SystemExit(CANLI_METNI)
    adres, goster = kamera.kaynak(ayar, sifre)
    print(f"{ayar.get('ad', kod)}: {goster}", flush=True)
    print("  AugeLab Studio hazırlanıyor (arayüzsüz; pencere açılmaz)", flush=True)
    bilgi = _studio(studio.sahne_kur(kod, ayar))
    kuyruk.SON_KAYIT.pop(kod, None)
    kuyruk.HATALAR.pop(kod, None)

    async def baslat():
        await studio.kamera_adresi(bilgi, str(adres))
        kosu = await studio.yeni_kosu(bilgi, kod)
        await studio.calistir(bilgi)
        return kosu

    async def bitir():
        try:
            await studio.durdur(bilgi)
        finally:
            await studio.kamera_adresi(bilgi, "")  # adres şifre içerebilir: bellekte bırakılmaz

    kosu = _studio(baslat())
    print("  sahne AugeLab Studio'da arayüzsüz çalışıyor; durdurulana kadar izlenir", flush=True)
    bas, uyarildi = time.time(), False
    hata: BaseException | None = None

    def motor_hatasi(neden: str) -> SystemExit:
        # yeniden deneme kararı nedenin kendisiyle, açık listeyle verilir (ekrandaki metnin genel önerisine bakılmaz)
        is_.mudahale = motor_hatasi_mudahale(neden)
        return SystemExit(_tespit_hatasi(neden))

    try:
        while not is_.dur.is_set():
            if kuyruk.kosu_hatasi(kod, kosu):
                raise motor_hatasi(kuyruk.kosu_hatasi(kod, kosu))
            if studio.kosu_sorunu(bilgi):
                raise SystemExit(studio.kosu_sorunu(bilgi))
            son = kuyruk.SON_KAYIT.get(kod, 0.0)
            if not uyarildi and time.time() - max(bas, son) > 45:
                uyarildi = True
                print("  45 saniyedir Studio'dan kayıt gelmiyor: kamera görüntü vermiyor olabilir (adres, kullanıcı, şifre, ağ).", flush=True)
            elif uyarildi and time.time() - son < 10:
                uyarildi = False
                print("  kayıt yeniden geliyor", flush=True)
            time.sleep(0.5)
        print("  durduruluyor", flush=True)
    except BaseException as e:  # iş hatası: sahne yine de kapatılır, hata aşağıda yeniden yükseltilir
        hata = e
    # Video akışındaki kural: durdurma doğrulanamazsa ya da kuyruk boşalmazsa temizlik atlanır ve iş hatayla biter.
    sorun = _sahneyi_kapat(kod, bitir, 1.5)
    if sorun is None:
        _acik_parcalari_kapat(kod)  # izleme durduruldu: süren parça kapanış kaydı bırakamadı
    else:
        print("  uyarı: " + sorun, flush=True)
    if hata is not None:
        raise hata
    if kuyruk.kosu_hatasi(kod, kosu):  # hata kaydı son kayıtlarla işlenmiş olabilir
        raise motor_hatasi(kuyruk.kosu_hatasi(kod, kosu))
    if sorun is not None:
        raise SystemExit(sorun)
    return {"git": "#/"}


def is_video(is_: Is, kod: str) -> dict:
    """Video dosyası türündeki kamerayı (ör. kayıt cihazından alınmış kayıt) AugeLab Studio'da baştan sona analiz eder."""
    import kuyruk

    ayar = ayar_oku(kod)
    if (ayar.get("kamera") or {}).get("tur") != "dosya":
        raise SystemExit("Bu kamera bir video dosyası değil.")
    engel = _kodu_ayir(is_, kod)
    if engel:
        raise SystemExit(engel)
    print(f"{ayar.get('ad', kod)} AugeLab Studio'da analiz ediliyor…", flush=True)
    kuyruk.SON_KAYIT.pop(kod, None)
    studioda_analiz(is_, kod)
    return {"git": "#/"}


def is_kalibre(is_: Is, kod: str, tur: str, yanik: list[str], an: float, sifre: str | None) -> dict:
    """Lamba ya da hareket kalibrasyonu: birkaç saniyelik görüntüden düzeyleri ölçer ve kamera ayarına yazar. Kamera canlı
    izleniyorsa izleme yeni ayarla kendiliğinden yeniden başlar (motor ayar dosyasının değiştiğini görür)."""
    import kalibrasyon

    ayar = ayar_oku(kod)
    kareler = kalibrasyon.kareler(ayar, sifre, an=an, dur=is_.dur)
    if is_.dur.is_set():
        print("Durduruldu; ayar değişmedi.", flush=True)
        return {}
    with _AYAR_KILIDI:
        ayar = ayar_oku(kod)  # görüntü alınırken ayar değişmiş olabilir: en son hali üzerine yazılır
        sonuc = kalibrasyon.lambalar(ayar, yanik, kareler) if tur == "lamba" else kalibrasyon.hareket_bolgeleri(ayar, kareler)
        if not sonuc:
            raise SystemExit("Ölçüm yapılamadı: çizilen bölgeler görüntünün dışında kalıyor olabilir.")
        ayar_yolu(kod).write_text(json.dumps(ayar, ensure_ascii=False, indent=1), encoding="utf-8")
    print("Kaydedildi.", flush=True)
    return {"kod": kod, "kalibrasyon": sonuc, "tamamlandi": True}


SAAT_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def vardiya_plani_temizle(plan: dict) -> dict:
    """Arayüzden gelen vardiya planını doğrular: günde en çok 4 vardiya, vardiyada en çok 4 mola."""
    out: dict = {"gunler": {}}
    gunler = plan.get("gunler") if isinstance(plan.get("gunler"), dict) else {}
    for g in range(7):
        liste = []
        for v in (gunler.get(str(g)) or [])[:4]:
            if not isinstance(v, dict) or not SAAT_RE.match(str(v.get("bas", ""))) or not SAAT_RE.match(str(v.get("bit", ""))):
                raise SystemExit("Vardiya saatleri SS:DD biçiminde olmalı (ör. 08:00).")
            molalar = []
            for m in (v.get("molalar") or [])[:4]:
                if not isinstance(m, dict) or not SAAT_RE.match(str(m.get("bas", ""))) or not SAAT_RE.match(str(m.get("bit", ""))):
                    raise SystemExit("Mola saatleri SS:DD biçiminde olmalı (ör. 12:00).")
                molalar.append({"bas": m["bas"], "bit": m["bit"]})
            liste.append({"ad": str(v.get("ad") or "").strip()[:30] or f"Vardiya {len(liste) + 1}", "bas": v["bas"], "bit": v["bit"], "molalar": molalar})
        if liste:
            out["gunler"][str(g)] = liste
    return out


# ---------------------------------------------------------------- canlı izleme: kamera başına ayrı koşu, açılışta kendiliğinden
#
# Her canlı kamera kendi gizli Studio sürecinde, kendi işiyle (Is) izlenir: durdurma, kuyruk boşaltma ve hata ayrı ayrı yürür.
# Tek seferlik işler (bağlantı denemesi, video ve örnek analizi, Studio denemesi) AKTIF yuvasında birer birer çalışır; izlemeler
# onları, onlar izlemeleri bekletmez. İzlenmesi istenen kameralar <VERI>/izleme.json'da tutulur (yalnızca kodlar). İzleme
# günün her saatinde sürer; vardiya dışı motor tarafında KAPALI sayılır. Program açılınca istenen kameralar kendiliğinden başlar; hatayla
# biten kamera artan aralıkla (GERI_CEKILME_SN) yeniden denenir, kullanıcının ilgilenmesi gereken hatada (lisans, şifre, ayar)
# kendiliğinden denenmez. Kullanıcı durdurursa kamera listeden çıkar; program kapanırken liste olduğu gibi kalır. Kamera şifresi diske yazılmaz: şifre kutusuna yazılan şifre yalnızca bu süreçte bellekte
# tutulur; program yeniden açılınca şifre gereken kamera (sifre_degiskeni ortam değişkeni yoksa) "şifre bekleniyor" kalır.
# Kilit sırası her yerde IS_KILIDI -> _IZLEME_KILIDI (ikisini birden yalnızca kapanış tutar).


def _en_cok_canli() -> int:
    """Aynı anda en çok kaç kamera canlı izlenir. Her kamera ayrı bir Studio süreci açar ve kişi modelini kendi belleğine
    yükler; kişi tespiti kamera başına saniyede bir karedir, lamba ve hareket ölçümü hafiftir. Çok kameralı yük gerçek
    Studio'da ölçülmedi. Bilgisayara göre DURUS_EN_COK_CANLI ortam değişkeniyle değiştirilir."""
    try:
        return max(1, int(os.environ.get("DURUS_EN_COK_CANLI") or 8))
    except ValueError:
        return 8


EN_COK_CANLI = _en_cok_canli()
# Art arda hatayla biten izlemenin yeniden deneme beklemesi: 1, 2, 5 dk; sonra hep 5 dk (tavan). Ölçülmeyen süre raporda
# boşluk bıraktığı için tavan kısa tutuldu. Her deneme bir Studio süreci açar; Studio'nun kendi yeniden başlatması da sınırlıdır
# (studio.CANLI_YENIDEN_BASLATMA), böylece arızalı bir kamera durmadan açılıp kapanmaz.
GERI_CEKILME_SN = (60.0, 120.0, 300.0)
STABIL_SN = 600.0  # en az bu kadar çalışıp düşen izleme "art arda hata" sayılmaz: bekleme baştan (1 dk) başlar
IZLEMELER: dict[str, Is] = {}           # kod → o kameranın son izleme işi
_IZLEME_KILIDI = threading.Lock()
_SIFRELER: dict[str, str] = {}          # kod → şifre (yalnızca bellek; diske yazılmaz)
# kod → {"bekleme": neden, "hata_sayisi": art arda hata, "sayilan": sayılan son işin numarası, "mudahale": neden}
_IZLEME_DURUMU: dict[str, dict] = {}
CANLI_TURLER = ("rtsp", "onvif", "http")
CANLI_METNI = "Canlı izleme IP kamera, kayıt cihazı ya da HTTP akışı içindir. Video dosyasında “Videoyu analiz et”i kullanın."
# Kendiliğinden yeniden denemekle düzelmeyen, kullanıcının ilgilenmesi gereken hatalar (Studio lisansı, kurulum, kamera şifresi
# ya da kimlik doğrulama, kamera ayarı). Studio'nun genel "lisansınızı kontrol edin" önerisi bunlara girmez: yalnızca nedenin
# kendisine bakılır (Studio'nun "license" hatası). Motorun kuyruktan bildirdiği tespit hataları bu desenlerle değil, aşağıdaki
# açık listeyle sınıflanır.
_MUDAHALE_DESENLERI = [re.compile(d, re.I) for d in (
    r"etkinleştirilmemiş", r"\blicen[cs]e\b", r"kurulu değil", r"Python'u bulunamadı", r"Ayar bulunamadı",
    r"şifresi girilmedi", r"Şifre bekleniyor", r"\b401\b", r"unauthori[sz]ed", r"authentication failed", r"kimlik doğrulama",
    r"şifre(si)? yanlış", r"desteklenmiyor", r"Canlı izleme IP kamera")]
# Motorun "tespit çalışmıyor" kaydındaki nedenlerden YALNIZCA bunlar kullanıcı gerektirir: model açılamadı ya da lisans
# (motor/durus_motor/blok.py ve community_model.py metinleri). Geri kalan her neden geçicidir ve artan beklemeyle yeniden
# denenir: tek karede tespit çalışmadı, tespit çıktısı okunamadı, kamera ayarı o an okunamadı, Studio lisans durumu bir kez
# okunamadı, "bilinmiyor" ve listede olmayan her yeni neden.
MOTOR_MUDAHALE_NEDENLERI = (
    "model yüklenemedi",                                          # Algilayici açılamadı (dosya yok, onnxruntime, bozuk)
    "lisans:",                                                    # lisans kontrolü sonucu (yayım kipindeki engel dahil)
    "Model dosyasının biçimi geçersiz", "Model dosyası doğrulanamadı", "Model bileşeni açılamadı",
    "Windows x64 gerektirir",
    "arayüzsüz analize izin veren etkin bir lisans bulunamadı",   # Studio lisansı etkin değil
)


def _mudahale_gerekir(metin: str | None) -> bool:
    return bool(metin) and any(d.search(metin) for d in _MUDAHALE_DESENLERI)


def motor_hatasi_mudahale(neden: str | None) -> bool:
    """Motorun kuyruktan bildirdiği tespit hatası kullanıcı gerektiriyor mu (açık liste; bilinmeyen neden geçicidir)."""
    return bool(neden) and any(n in neden for n in MOTOR_MUDAHALE_NEDENLERI)


def _sonucu_isle(kod: str, d: dict) -> None:
    """Kameranın son izlemesi hatayla bittiyse bir kez sayar: art arda hata sayısı (uzun süre çalışıp düştüyse baştan) ve
    kullanıcının ilgilenmesi gereken hata mı. _IZLEME_KILIDI tutulurken çağrılır."""
    onceki = IZLEMELER.get(kod)
    if onceki is None or onceki.durum != "hata" or d.get("sayilan") == onceki.no:
        return
    d["sayilan"] = onceki.no
    if (onceki.bitis or time.time()) - onceki.bas >= STABIL_SN:
        d["hata_sayisi"] = 0
    d["hata_sayisi"] = d.get("hata_sayisi", 0) + 1
    # motor hatasında karar is_izle'de açık listeyle verilmiştir (Is.mudahale); öbür hatalarda metne bakılır
    gerek = onceki.mudahale if onceki.mudahale is not None else _mudahale_gerekir(onceki.hata_metni)
    if gerek:
        d["mudahale"] = onceki.hata_metni


def _yeniden_deneme_sn(d: dict) -> float:
    n = d.get("hata_sayisi", 0)
    return GERI_CEKILME_SN[min(n, len(GERI_CEKILME_SN)) - 1] if n else 0.0


def _kodu_ayir(is_: Is, kod: str) -> str | None:
    """Tek seferlik iş (video ya da örnek analizi) bu kamerayı kullanacak: kamera canlı izleniyorsa nedeni döner, değilse iş
    koda bağlanır. Denetim ve bağlama izleme_baslat'ın baktığı kilitler altında: arada aynı kodla izleme başlayamaz."""
    with IS_KILIDI:
        with _IZLEME_KILIDI:
            if izleme_calisiyor(kod):
                return "bu kamera canlı izleniyor; önce izlemeyi durdurun (kayıtları silinmedi)."
            is_.kod = kod
    return None


def _izleme_dosyasi() -> Path:
    return yollar.VERI / "izleme.json"


def _izleme_listesi() -> list[str]:
    try:
        liste = json.loads(_izleme_dosyasi().read_text(encoding="utf-8")).get("kameralar") or []
    except (OSError, ValueError, AttributeError):
        liste = []
    return [k for k in liste if isinstance(k, str) and KOD_RE.match(k)]


def istenen_izlemeler() -> list[str]:
    """İzlenmesi istenen ve ayarı hâlâ duran kameralar."""
    return [k for k in _izleme_listesi() if ayar_yolu(k).exists()]


def _izleme_listesini_yaz(kod: str, istenir: bool) -> None:
    """İzlenmesi istenen kameralar listesini günceller (yalnızca kodlar). _IZLEME_KILIDI tutulurken çağrılır."""
    liste = [k for k in _izleme_listesi() if k != kod] + ([kod] if istenir else [])
    yollar.VERI.mkdir(parents=True, exist_ok=True)
    gecici = _izleme_dosyasi().with_suffix(".json.tmp")
    gecici.write_text(json.dumps({"kameralar": liste}, ensure_ascii=False), encoding="utf-8")
    os.replace(gecici, _izleme_dosyasi())


def izleme_istenmez(kod: str) -> None:
    """Kamerayı izlenmesi istenenlerden çıkarır ve bellekteki şifresini unutur (kullanıcı durdurdu ya da kamerayı sildi)."""
    with _IZLEME_KILIDI:
        _izleme_listesini_yaz(kod, False)
        _SIFRELER.pop(kod, None)
        _IZLEME_DURUMU.pop(kod, None)


def izleme_calisiyor(kod: str) -> bool:
    i = IZLEMELER.get(kod)
    return i is not None and i.durum == "calisiyor"


def izleme_baslat(kod: str, sifre: str | None = None, istek: bool = True) -> tuple[bool, str]:
    """Kameranın canlı izlemesini kendi işiyle başlatır. Aynı kamera iki kez izlenmez; aynı anda en çok EN_COK_CANLI kamera.

    `istek`: kullanıcı başlattı; kamera aynı kilit altında izlenmesi istenenlere yazılır (kapanış başladıysa ne başlar ne
    yazılır). Planlayıcı `istek=False` ile çağırır: kamera bu arada listeden çıkarıldıysa (kullanıcı durdurdu) başlatılmaz."""
    try:
        ayar = ayar_oku(kod)
    except SystemExit as e:
        return False, str(e.code)
    ad = ayar.get("ad", kod)
    if (ayar.get("kamera") or {}).get("tur") not in CANLI_TURLER:
        return False, CANLI_METNI
    if sifre is None and kod not in _SIFRELER:
        # şifre ne kutudan ne bellekten ne ortam değişkeninden: başlatılmaz (konsolda şifre sorulup iş askıda kalmasın)
        engel = _sifre_bekleniyor(kod, ayar)
        if engel:
            return False, engel
    kayit_sorunu = None
    with IS_KILIDI, _IZLEME_KILIDI:  # kilit sırası IS_KILIDI -> _IZLEME_KILIDI: tek seferlik işe de tutarlı bakılır
        if KAPANIYOR.is_set():
            return False, KAPANIYOR_METNI
        if izleme_calisiyor(kod):
            return False, f"{ad} zaten izleniyor."
        if not istek and kod not in _izleme_listesi():  # planlayıcı eski listeyle geldiyse: güncel liste kilit altında
            return False, "Bu kameranın izlenmesi artık istenmiyor."
        aktif = AKTIF if AKTIF is not None and AKTIF.durum == "calisiyor" else None
        if aktif is not None and aktif.tur in STUDIO_ISLERI:  # lisans kaydı da "studio-dene" yuvasıyla çalışır
            return False, "AugeLab Studio'nun kurulumu ya da lisans kontrolü sürüyor; bitince izleme başlatılabilir."
        if aktif is not None and aktif.kod == kod and aktif.tur in ("video", "ornek"):
            return False, f"{ad} kodunda video ya da örnek analizi sürüyor; bitince izleme başlatılabilir."
        calisan = sum(1 for i in IZLEMELER.values() if i.durum == "calisiyor")
        if calisan >= EN_COK_CANLI:
            return False, (f"Aynı anda en çok {EN_COK_CANLI} kamera canlı izlenebilir (sınır DURUS_EN_COK_CANLI ortam "
                           "değişkeniyle değiştirilir). Önce bir kameranın izlemesini durdurun.")
        if istek:
            try:
                _izleme_listesini_yaz(kod, True)
            except OSError as e:
                kayit_sorunu = (f"  uyarı: izlenecek kameralar listesi kaydedilemedi ({type(e).__name__}); program yeniden "
                                "açılınca bu kamera kendiliğinden başlamaz.")
        if sifre is not None:
            _SIFRELER[kod] = sifre  # yeniden denemek için yalnızca bellekte
        sifre = _SIFRELER.get(kod)
        is_ = Is("izle", f"İzleme · {ad}")
        is_.kod = kod
        IZLEMELER[kod] = is_
        d = _IZLEME_DURUMU.setdefault(kod, {})
        d.pop("bekleme", None)
        if istek:  # kullanıcı başlattı: art arda hata sayacı ve "ilgilenmeniz gerekiyor" durumu sıfırlanır
            d.pop("mudahale", None)
            d["hata_sayisi"] = 0
    if kayit_sorunu:
        is_.ekle(kayit_sorunu + "\n")
    _is_calistir(is_, is_izle, kod, sifre, 0)
    return True, ""


def izleme_durdur(kod: str, istenmez: bool = True) -> bool:
    """Kameranın izlemesini durdurur. `istenmez`: kullanıcı durdurdu; kamera listeden çıkar, açılışta başlamaz."""
    if istenmez:
        izleme_istenmez(kod)
    i = IZLEMELER.get(kod)
    if i is not None and i.durum == "calisiyor":
        i.dur.set()
        print(f"Durdurma istendi: {i.baslik}", flush=True)
        return True
    return False


def _sifre_bekleniyor(kod: str, ayar: dict) -> str | None:
    import kamera

    if kod in _SIFRELER or not kamera.sifre_gerekli(ayar):
        return None
    degisken = (ayar.get("kamera") or {}).get("sifre_degiskeni", "KAMERA_SIFRE")
    if os.environ.get(degisken) is not None:
        return None
    return ("Şifre bekleniyor: program yeniden açıldı ve kamera şifresi kaydedilmez. Şifreyi kameranın satırına yazıp "
            "“İzlemeyi başlat”a basın.")


def izleme_planla() -> list[str]:
    """İzlenmesi istenen ama çalışmayan kameraları başlatır (program açılışı, hatayla biten izlemenin artan aralıkla yeniden
    denenmesi). Kullanıcının ilgilenmesi gereken hatada kamera kendiliğinden denenmez. Çalışma saati yoktur. Dönüş: başlatılan
    kodlar. Okunan liste eskimiş olabilir: izleme_baslat(istek=False) kameranın hâlâ listede olduğunu kilit altında doğrular."""
    if KAPANIYOR.is_set():
        return []
    basladi: list[str] = []
    model_engeli: list = []  # model engeline bir kez bakılır (yalnızca başlatılacak kamera varsa)
    for kod in istenen_izlemeler():
        if izleme_calisiyor(kod):
            continue
        with _IZLEME_KILIDI:
            d = _IZLEME_DURUMU.setdefault(kod, {})
            _sonucu_isle(kod, d)
            if d.get("mudahale"):
                continue
            onceki = IZLEMELER.get(kod)
            if (onceki is not None and onceki.durum == "hata"
                    and time.time() - (onceki.bitis or time.time()) < _yeniden_deneme_sn(d)):
                continue
        try:
            ayar = ayar_oku(kod)
        except SystemExit:
            continue
        if not model_engeli:
            model_engeli.append(_model_engeli())
        engel = model_engeli[0] or _sifre_bekleniyor(kod, ayar)
        if engel:
            d["bekleme"] = engel
            continue
        ok, m = izleme_baslat(kod, istek=False)
        if ok:
            basladi.append(kod)
            print(f"{ayar.get('ad', kod)}: izleme kendiliğinden başlatıldı.", flush=True)
        else:
            d["bekleme"] = m
            if _mudahale_gerekir(m):  # ör. kamera video dosyasına çevrilmiş: beklemekle düzelmez
                d["mudahale"] = m
    return basladi


def izleme_dongusu(dur: threading.Event, ilk_sn: float = 3.0, aralik_sn: float = 15.0) -> None:
    """Arka plan: açılıştan kısa süre sonra ve sonra düzenli aralıkla izleme planını uygular."""
    bekle = ilk_sn
    while not dur.wait(bekle):
        bekle = aralik_sn
        try:
            izleme_planla()
        except Exception:
            traceback.print_exc(file=sys.__stderr__)


def izleme_durumlari() -> dict[str, dict]:
    """Ekran için kamera başına canlı izleme durumu: çalışan ya da izlenmesi istenen her kamera.

    `hal`: izleniyor | bekliyor (istenen, başlatılıyor ya da bir engel var) | sifre (şifre bekleniyor) | hata (son izleme hatayla
    bitti; istenen kamera artan aralıkla yeniden denenir) | mudahale (kullanıcının ilgilenmesi gerekiyor; kendiliğinden
    denenmez) | durdu. `bekleme`: istenen kamera neden çalışmıyor; `hata_sayisi`: art arda hata."""
    istenen = set(istenen_izlemeler())
    out = {}
    for kod in sorted(istenen | set(IZLEMELER)):
        i = IZLEMELER.get(kod)
        oz = i.ozet() if i else {}
        if oz:
            oz["satirlar"] = oz["satirlar"][-30:]
        durum_ = oz.get("durum")
        with _IZLEME_KILIDI:
            d = _IZLEME_DURUMU.setdefault(kod, {}) if kod in istenen else dict(_IZLEME_DURUMU.get(kod) or {})
            if kod in istenen:
                _sonucu_isle(kod, d)
            d = dict(d)
        bekleme = None
        if kod in istenen and durum_ != "calisiyor":
            if d.get("mudahale"):
                bekleme = (f"İlgilenmeniz gerekiyor: {d['mudahale']} Sorunu giderip “İzlemeyi başlat”a basın; o zamana kadar "
                           "kendiliğinden denenmez.")
            elif KAPANIYOR.is_set():
                bekleme = "Program kapanıyor; açılışta kendiliğinden yeniden başlar."
            elif durum_ == "hata":
                kalan = max(0.0, _yeniden_deneme_sn(d) - (time.time() - (i.bitis or time.time())))
                bekleme = (f"İzleme hatayla bitti ({d.get('hata_sayisi', 1)}. kez art arda); yeniden deneme "
                           + (f"yaklaşık {max(1, round(kalan / 60))} dk sonra." if kalan > 30 else "birazdan."))
            else:
                bekleme = d.get("bekleme") or "Başlatılıyor…"
        if durum_ == "calisiyor":
            hal = "izleniyor"
        elif kod in istenen and d.get("mudahale"):
            hal = "mudahale"
        elif bekleme and bekleme.startswith("Şifre"):
            hal = "sifre"
        elif durum_ == "hata":
            hal = "hata"
        else:
            hal = "bekliyor" if kod in istenen else "durdu"
        out[kod] = {**oz, "hal": hal, "istenen": kod in istenen, "bekleme": bekleme, "hata_sayisi": d.get("hata_sayisi", 0)}
    return out


# ---------------------------------------------------------------- ayarlar


def sifreyi_temizle(ayar: dict) -> list[str]:
    """Ayar dosyasına şifre yazılmasın: şifre alanlarını siler, adresteki şifreyi {sifre} yapar."""
    notlar = []
    k = ayar.get("kamera")
    if isinstance(k, dict):
        for alan in list(k):
            if alan != "sifre_degiskeni" and re.search(r"sifre|şifre|password|pass$|parola", alan, re.I):
                del k[alan]
                notlar.append("Şifre alanı kaydedilmedi.")
        adres = k.get("adres")
        if isinstance(adres, str):
            m = re.search(r"://([^:/@]+):([^@]*)@", adres)
            if m and m.group(2) not in ("{sifre}", ""):
                k["adres"] = adres[:m.start(2)] + "{sifre}" + adres[m.end(2):]
                notlar.append("Adresteki şifre kaydedilmedi; yerine {sifre} yazıldı. Şifreyi çalışırken şifre kutusuna yazın.")
    ayar.pop("sifre", None)
    return notlar


def model_kilidi() -> dict:
    """Model paketinin durumu. Panel modeli açmaz: korumalı paket yalnızca AugeLab Studio'nun içinde, etkin lisansla açılır."""
    import kurallar
    import studio_kurulum

    if not yollar.DONDURULMUS:
        return kurallar.model_kilidi(str(yollar.MODELLER))
    if not studio_kurulum.model_gerekli():  # düz derleme: model programla gelir
        return kurallar.model_kilidi(str(yollar.PAKET_MODELLER))
    # Exe, korumalı paket: işaret ve DLL programla gelen kopyadan; model veri klasöründen ve yalnızca bu süreçte
    # SHA-256 ile doğrulanmışsa (Studio'ya giden görünüm: studio_kurulum.motor_modelleri).
    from durus_motor import community_model as cm

    sonuc = {"sifreli": True, "community": True}
    try:
        kimlik = cm._kimlik(yollar.PAKET_MODELLER)
        if not cm._dosya(yollar.PAKET_MODELLER, kimlik).is_file():
            raise cm.LisansHatasi(cm._MESAJ[1])
        if not studio_kurulum.model_dogrulandi():
            return dict(sonuc, durum="hazirlaniyor", mesaj="Algılama modeli hazırlanıyor.")
        with studio_kurulum.model_yolu().open("rb") as f:
            if f.read(24) != cm.SIHIR + kimlik:
                raise cm.LisansHatasi(cm._MESAJ[1])
    except (OSError, cm.LisansHatasi) as e:
        return dict(sonuc, durum="bozuk", mesaj=str(e) if isinstance(e, cm.LisansHatasi) else cm._MESAJ[1])
    return dict(sonuc, durum="studio_kosusunda_dogrulanir")


def _model_var() -> bool:
    """Algılama modeli kullanılabilir mi (exe'de korumalı pakette: bu süreçte doğrulanmış model dosyası)."""
    import kurallar
    import studio_kurulum

    if not yollar.DONDURULMUS:
        return kurallar.model_var(str(yollar.MODEL))
    if studio_kurulum.model_gerekli():
        return studio_kurulum.model_dogrulandi()
    return kurallar.model_var(str(yollar.PAKET_MODELLER / kurallar.MODEL_DOSYASI))


def _model_indirme_engeli() -> str | None:
    """Korumalı paketin model dosyası hazır değilse nedeni (doğrulanıyor, indiriliyor ya da indirilmesi gerekiyor)."""
    import studio_kurulum

    d = studio_kurulum.model_durumu()
    if not d["eksik"]:
        return None
    if d["asama"] == "dogrulaniyor":
        return "Algılama modeli hazırlanıyor (dosya doğrulanıyor). Birkaç saniye sonra analizi yeniden başlatın."
    if d["asama"] == "indiriliyor":
        yuzde = round(100 * d["indirilen"] / d["toplam"]) if d["toplam"] else 0
        return f"Algılama modeli indiriliyor (%{yuzde}). İndirme bitince analizi yeniden başlatın."
    return ("Algılama modeli henüz indirilmedi. Sayfanın üstündeki “Yeniden dene” düğmesiyle indirin; "
            "indirme bitince analizi başlatın.")


def _model_engeli() -> str | None:
    """Analiz başlatılamıyorsa nedeni (model dosyası yok ya da paket bozuk); başlatılabiliyorsa None."""
    indirme = _model_indirme_engeli()
    if indirme:
        return indirme
    kilit = model_kilidi()
    if kilit["sifreli"] and kilit["durum"] != "studio_kosusunda_dogrulanir":
        return kilit.get("mesaj") or "Model paketi açılamıyor."
    if not _model_var():
        return "Model dosyası yerinde değil (motor/modeller). Programı yeniden kurun."
    return None


def durum() -> dict:
    import depo
    import kamera
    import rapor
    import studio_kurulum

    kameralar = rapor.kameralar()
    for k in kameralar:
        try:
            k["sifre"] = kamera.sifre_gerekli(ayar_oku(k["kod"]))
        except SystemExit:
            k["sifre"] = False
    return {
        "uygulama": yollar.UYGULAMA, "surum": yollar.SURUM, "veri": str(yollar.VERI),
        "model": _model_var(), "model_kilidi": model_kilidi(),
        "ornek_var": bool(yollar.ornek_kodlar()), "kameralar": kameralar, "genel": depo.genel(), "dinlenen": DINLENEN,
        "is": AKTIF.ozet() if AKTIF else None, "studio": studio_durumu(),
        "izlemeler": izleme_durumlari(), "en_cok_canli": EN_COK_CANLI,
        "studio_kurulu": studio_kurulum.kurulu_studio() is not None,
        "studio_kurulum": studio_kurulum.durum(), "hesap_url": studio_kurulum.HESAP_URL,
        "model_indirme": studio_kurulum.model_durumu(),
    }


_STUDIO = {"an": 0.0, "durum": None, "yokluyor": False}
_STUDIO_KILIDI = threading.Lock()


def _studio_yokla() -> None:
    try:
        import studio

        d = _studio(studio.durum())
        _STUDIO["durum"] = {"bagli": d.get("hazir") is True, "kurulu": True, **d}
    except Exception as e:
        _STUDIO["durum"] = {"bagli": False, "kurulu": False, "mesaj": str(e)[:200]}
    finally:
        _STUDIO["an"] = time.time()
        _STUDIO["yokluyor"] = False


def studio_durumu() -> dict:
    """AugeLab Studio arayüzsüz çalışmaya hazır mı (kurulu ve deneme geçti). Yoklama arka planda yapılır ve Studio'yu
    çalıştırmaz; bu işlev hiç beklemez ve son bilinen durumu döndürür."""
    with _STUDIO_KILIDI:
        if not _STUDIO["yokluyor"] and time.time() - _STUDIO["an"] > 5:
            _STUDIO["yokluyor"] = True
            threading.Thread(target=_studio_yokla, daemon=True, name="studio-yoklama").start()
    return _STUDIO["durum"] or {"bagli": False, "yoklaniyor": True, "mesaj": "AugeLab Studio yoklanıyor…"}


def katalog() -> dict:
    import baglanti
    import kamera
    import kurallar
    from durus_motor import vardiya

    return {
        "durumlar": kurallar.DURUMLAR, "lamba_rolleri": kurallar.LAMBA_ROLLERI, "ipuclari": kurallar.IPUCLARI,
        "varsayilan": kurallar.VARSAYILAN, "deneysel": kurallar.DENEYSEL, "gunler": vardiya.GUN_ADLARI,
        "model": _model_var(), "surum_kipi": kurallar.surum_kipi(str(yollar.PAKET_MODELLER)),
        "markalar": {k: v["ad"] for k, v in kamera.MARKALAR.items()},
        "baglanti_turleri": baglanti.TURLER, "durum_kodlari": baglanti.DURUM_KODLARI, "api": API_UCLARI,
    }


# ---------------------------------------------------------------- dış sistemler için API (yalnızca okuma)

API_UCLARI = {
    "/api/v1/kameralar": "Makineler: şu anki durum, süresi, bugünkü kullanılabilirlik",
    "/api/v1/duruslar": "Duruş listesi (gun | bas, bit, kamera, vardiya, etiketsiz=1)",
    "/api/v1/duruslar.csv": "Aynı liste CSV olarak (Excel, Power BI)",
    "/api/v1/rapor": "Makine başına kullanılabilirlik, duruşlar, Pareto, OEE (gun | bas, bit, kamera, vardiya)",
    "/api/v1/parcalar": "Durum parçaları (gun | bas, bit, kamera)",
    "/api/v1/medya/<yol>": "Parçanın başlangıç karesi (parçadaki kare alanı)",
}
CSV_ALANLARI = ("id", "kamera", "kamera_ad", "durum", "bas", "bit", "sure_sn", "ipucu", "etiket", "etiket_notu")


def api_v1(yol: str, q: dict):
    """Dönüş: ("json", veri) | ("csv", metin) | ("dosya", Path) | None."""
    import rapor

    uc = yol[len("/api/v1"):].rstrip("/")
    if uc == "":
        return "json", {"uygulama": yollar.UYGULAMA, "surum": yollar.SURUM, "uclar": API_UCLARI}
    if uc == "/kameralar":
        return "json", {"kameralar": rapor.kameralar()}
    if uc in ("/duruslar", "/duruslar.csv"):
        d = rapor.duruslar({"sinir": 5000, **q})
        if uc == "/duruslar":
            return "json", d
        tampon = io.StringIO()
        yaz = csv.writer(tampon, delimiter=";", lineterminator="\n")
        yaz.writerow(CSV_ALANLARI)
        for o in d["duruslar"]:
            yaz.writerow(["" if o.get(a) is None else o[a] for a in CSV_ALANLARI])
        return "csv", tampon.getvalue()
    if uc == "/rapor":
        return "json", rapor.rapor(q)
    if uc == "/parcalar":
        bas, bit = rapor.aralik(q)
        return "json", {"parcalar": rapor.parcalar(bas, bit, q.get("kamera") or None)}
    if uc.startswith("/medya/"):
        hedef = (yollar.CIKTI / uc[len("/medya/"):]).resolve()
        if yollar.CIKTI.resolve() in hedef.parents and hedef.suffix.lower() == ".jpg":
            return "dosya", hedef
    return None


# ---------------------------------------------------------------- HTTP


class Sunucu(ThreadingHTTPServer):
    allow_reuse_address = False  # Windows'ta aynı portu ikinci kez açmasın
    daemon_threads = True

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class Istek(BaseHTTPRequestHandler):
    server_version = "DurusKamera"
    sys_version = ""

    def log_message(self, *a):  # konsolu istek satırlarıyla doldurma
        pass

    # --- yardımcılar
    def _izinli(self) -> bool:
        """Arayüz ve bütün işlemler yalnızca bu bilgisayardan."""
        port = self.server.server_address[1]
        izinli = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if self.client_address[0] not in ("127.0.0.1", "::1") or self.headers.get("Host", "") not in izinli:
            return False
        koken = self.headers.get("Origin")
        if self.command == "POST" and koken is not None and koken not in {f"http://{h}" for h in izinli}:
            return False
        return True

    def _anahtarli(self) -> bool:
        """Ağdaki başka bir sistem: yalnızca ağ erişimi açıksa ve doğru API anahtarını gönderiyorsa."""
        import depo

        g = depo.genel()
        anahtar = g.get("api_anahtari") or ""
        if not g.get("ag_erisimi") or len(anahtar) < 20:
            return False
        gelen = self.headers.get("X-API-Key") or ""
        yetki = self.headers.get("Authorization") or ""
        if not gelen and yetki.lower().startswith("bearer "):
            gelen = yetki[7:].strip()
        return hmac.compare_digest(gelen.encode("utf-8"), anahtar.encode("utf-8"))

    def _v1(self, yol: str, q: dict):
        r = api_v1(yol, q)
        if r is None:
            return self._json({"hata": "Bulunamadı."}, 404)
        if r[0] == "json":
            return self._json(r[1])
        if r[0] == "csv":
            return self._gonder(200, ("\ufeff" + r[1]).encode("utf-8"), "text/csv; charset=utf-8", {"Content-Disposition": 'attachment; filename="duruslar.csv"'})
        return self._dosya(r[1])

    def _gonder(self, kod: int, govde: bytes, tur: str, ek: dict | None = None):
        self.send_response(kod)
        self.send_header("Content-Type", tur)
        self.send_header("Content-Length", str(len(govde)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (ek or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(govde)

    def _json(self, veri, kod: int = 200):
        self._gonder(kod, json.dumps(veri, ensure_ascii=False).encode("utf-8"), TURLER[".json"])

    def _yok(self):
        self._gonder(404, "Bulunamadı".encode("utf-8"), "text/plain; charset=utf-8")

    def _dosya(self, yol: Path):
        if not yol.is_file():
            return self._yok()
        tur = TURLER.get(yol.suffix.lower()) or mimetypes.guess_type(yol.name)[0] or "application/octet-stream"
        boyut = yol.stat().st_size
        aralik = self.headers.get("Range")
        bas, son = 0, boyut - 1
        kod = 200
        m = re.match(r"bytes=(\d*)-(\d*)$", aralik or "")
        if m and boyut > 0 and (m.group(1) or m.group(2)):
            if m.group(1):
                bas = int(m.group(1))
                son = min(int(m.group(2)), boyut - 1) if m.group(2) else boyut - 1
            else:
                bas = max(0, boyut - int(m.group(2)))
            if bas > son or bas >= boyut:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{boyut}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            kod = 206
        self.send_response(kod)
        self.send_header("Content-Type", tur)
        self.send_header("Content-Length", str(son - bas + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store")
        if kod == 206:
            self.send_header("Content-Range", f"bytes {bas}-{son}/{boyut}")
        if yol.suffix.lower() == ".xlsx":
            self.send_header("Content-Disposition", f'attachment; filename="{yol.name}"')
        self.end_headers()
        if self.command == "HEAD":
            return
        try:
            with open(yol, "rb") as f:
                f.seek(bas)
                kalan = son - bas + 1
                while kalan > 0:
                    parca = f.read(min(1 << 16, kalan))
                    if not parca:
                        break
                    self.wfile.write(parca)
                    kalan -= len(parca)
        except (ConnectionError, OSError):
            pass

    def _altinda(self, kok: Path, goreli: str):
        hedef = (kok / goreli).resolve()
        if kok.resolve() not in hedef.parents:
            return self._yok()
        return self._dosya(hedef)

    def _govde(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if n > 5_000_000:
            raise ValueError("istek çok büyük")
        veri = self.rfile.read(n) if n else b"{}"
        return json.loads(veri.decode("utf-8") or "{}")

    # --- GET
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        ayrik = urlparse(self.path)
        yol = unquote(ayrik.path)
        q = dict(parse_qsl(ayrik.query))
        if not self._izinli():
            if yol.startswith("/api/v1") and self._anahtarli():
                try:
                    return self._v1(yol, q)
                except Exception:
                    traceback.print_exc(file=sys.__stderr__)
                    return self._json({"hata": "Beklenmeyen hata."}, 500)
            return self._gonder(403, b"Forbidden", "text/plain")
        try:
            return self._get(yol, q)
        except SystemExit as e:
            return self._json({"hata": str(e.code)}, 400)
        except Exception as e:
            traceback.print_exc(file=sys.__stderr__)
            return self._json({"hata": f"Beklenmeyen hata: {e}"}, 500)

    def _get(self, yol: str, q: dict):
        import rapor

        if yol in ("/", "/index.html"):
            return self._dosya(yollar.WEB / "index.html")
        if yol.startswith("/web/"):
            return self._altinda(yollar.WEB, yol[len("/web/"):])
        if yol == "/favicon.ico":
            return self._dosya(yollar.WEB / "favicon.ico")
        if yol.startswith("/api/v1"):
            return self._v1(yol, q)
        if yol == "/api/durum":
            return self._json(durum())
        if yol == "/api/katalog":
            return self._json(katalog())
        if yol == "/api/duruslar":
            return self._json(rapor.duruslar(q))
        if yol == "/api/rapor":
            return self._json(rapor.rapor(q))
        if yol == "/api/cizelge":
            if not KOD_RE.match(q.get("kamera", "")):
                return self._json({"hata": "Kamera seçilmedi."}, 400)
            return self._json(rapor.zaman_cizelgesi(q["kamera"], dt.date.fromisoformat(q.get("gun") or dt.date.today().isoformat())))
        if yol == "/api/rapor.xlsx":
            return self._dosya(rapor.excel(q))
        if yol.startswith("/api/canli/"):  # kalibrasyon ekranı: motorun son ölçtüğü lamba ve hareket düzeyleri
            import kuyruk

            return self._json(kuyruk.CANLI.get(yol[len("/api/canli/"):]) or {})
        if yol.startswith("/api/ayar/"):
            kod = yol[len("/api/ayar/"):]
            if not KOD_RE.match(kod) or not ayar_yolu(kod).exists():
                return self._json({"hata": "Ayar bulunamadı."}, 404)
            return self._json(json.loads(ayar_yolu(kod).read_text(encoding="utf-8")))
        if yol.startswith("/ayar/"):
            ad = yol[len("/ayar/"):]
            if re.match(r"^_kare_[a-z0-9_-]{1,40}\.jpg$", ad):  # yalnızca bölge çizme kareleri
                return self._dosya(yollar.AYAR / ad)
            return self._yok()
        if yol.startswith("/cikti/"):
            return self._altinda(yollar.CIKTI, yol[len("/cikti/"):])
        return self._yok()

    # --- POST
    def do_POST(self):
        if not self._izinli():
            return self._gonder(403, b"Forbidden", "text/plain")
        yol = urlparse(self.path).path
        try:
            g = self._govde()
        except Exception:
            return self._json({"hata": "İstek okunamadı."}, 400)
        try:
            return self._post(yol, g)
        except SystemExit as e:
            return self._json({"hata": str(e.code)}, 400)
        except Exception as e:
            traceback.print_exc(file=sys.__stderr__)
            return self._json({"hata": f"Beklenmeyen hata: {e}"}, 500)

    def _kod(self, g: dict) -> str:
        kod = str(g.get("kod", ""))
        if not KOD_RE.match(kod):
            raise SystemExit("Kısa kod yalnızca küçük harf (a-z), rakam, - ve _ içerebilir (ör. depo2).")
        return kod

    def _mesgul(self) -> bool:
        return AKTIF is not None and AKTIF.durum == "calisiyor"

    def _post(self, yol: str, g: dict):
        import depo

        if yol in ("/api/is/ornek", "/api/is/izle", "/api/is/video"):  # bağlantı denemesi modeli kullanmaz
            engel = _model_engeli()
            if engel:
                return self._json({"hata": engel}, 409)
        if yol == "/api/studio/kur":
            import studio_kurulum

            ok, m = is_baslat("studio-kurulum", "AugeLab Studio kurulumu", studio_kurulum.kur)
        elif yol == "/api/studio/lisans":
            import studio
            import studio_kurulum

            # Lisans kaydı ve ardından gelen lisans kontrolü tek iş: yuva baştan ayrılır, kayıt bu istekte yapılır (hata
            # kullanıcıya hemen döner), kontrol aynı işle arka planda sürer. Arada Studio kurulumu ya da başka bir iş, Studio
            # işi sürdüğü için de yeni izleme başlayamaz. Her hata yolunda iş bitirilir: yuva boşalır.
            is_, m = yuva_ayir("studio-dene", "AugeLab Studio lisans kaydı ve kontrolü", engel_turu="studio-lisans")
            if is_ is None:
                return self._json({"hata": m}, 409)
            kaydedildi = False
            try:
                studio_kurulum.lisans_kaydet(str(g.get("kod") or ""))  # kod saklanmaz, günlüğe yazılmaz
                kaydedildi = True
                studio.kaydet(lisans=time.time(), hazir=None)
                _STUDIO["an"] = 0.0
            except SystemExit as e:
                metin = str(e.code or "Lisans kodu kaydedilemedi.")
                _isi_bitir(is_, metin)
                return self._json({"hata": metin}, 400)
            except Exception as e:
                traceback.print_exc(file=sys.__stderr__)
                metin = ((f"Lisans kodu Studio'ya kaydedildi, ama durum bilgisi yazılamadı ({type(e).__name__}). "
                          "Kurulum sihirbazındaki “Studio’yu dene” ile kontrol edin.") if kaydedildi else
                         f"Lisans kodu kaydedilemedi ({type(e).__name__}).")
                _isi_bitir(is_, metin)
                return self._json({"hata": metin}, 500)
            try:
                _is_calistir(is_, is_studio_dene)
            except Exception as e:  # iş parçacığı başlatılamadı: ayrılmış iş "çalışıyor" kalıp sonraki işleri engellemesin
                traceback.print_exc(file=sys.__stderr__)
                metin = f"Lisans kodu kaydedildi, ama kontrol başlatılamadı ({type(e).__name__}). “Studio’yu dene” ile tekrar deneyin."
                _isi_bitir(is_, metin)
                return self._json({"hata": metin}, 500)
            ok, m = True, ""
        elif yol == "/api/studio/dene":
            ok, m = is_baslat("studio-dene", "AugeLab Studio lisans kontrolü", is_studio_dene)
        elif yol == "/api/model/indir":  # arka planda indirilir; panelin işlerini bekletmez (ilerleme /api/durum'da)
            import studio_kurulum

            ok, m = studio_kurulum.model_indirmeyi_baslat()
        elif yol == "/api/is/ornek":
            ok, m = is_baslat("ornek", "Örnek analiz", is_ornek)
        elif yol in ("/api/is/test", "/api/is/izle", "/api/is/video"):
            kod = self._kod(g)
            if not ayar_yolu(kod).exists():
                return self._json({"hata": f"Ayar bulunamadı: {kod}"}, 404)
            sifre = g.get("sifre")
            sifre = str(sifre) if sifre is not None else None
            ad = ayar_oku(kod).get("ad", kod)
            if yol == "/api/is/test":
                ok, m = is_baslat("test", f"Bağlantı denemesi · {ad}", is_test, kod, sifre)
            elif yol == "/api/is/video":
                ok, m = is_baslat("video", f"Video analizi · {ad}", is_video, kod)
            else:  # canlı izleme: kamera başına ayrı koşu (tek seferlik işlerin sırasına girmez)
                if (ayar_oku(kod).get("kamera") or {}).get("tur") not in CANLI_TURLER:
                    return self._json({"hata": CANLI_METNI}, 400)
                ok, m = izleme_baslat(kod, sifre)
                if not ok:
                    return self._json({"hata": m}, 409)
                return self._json({"tamam": True, "izleme": IZLEMELER[kod].ozet()})
        elif yol in ("/api/izleme/durdur", "/api/is/durdur") and g.get("kod"):
            izleme_durdur(self._kod(g))  # kullanıcı durdurdu: listeden çıkar, açılışta kendiliğinden başlamaz
            return self._json({"tamam": True})
        elif yol == "/api/is/durdur":
            if self._mesgul():
                AKTIF.dur.set()
                print(f"Durdurma istendi: {AKTIF.baslik}", flush=True)
            return self._json({"tamam": True})
        elif yol == "/api/durus/etiket":  # duruşlara neden etiketi (boş: etiketi kaldır)
            import rapor

            idler = [int(x) for x in (g.get("idler") or [g.get("id")]) if x is not None]
            etiket = str(g["etiket"]).strip()[:60] if g.get("etiket") else None
            n = rapor.etiketle(idler, etiket, g.get("not"))
            return self._json({"tamam": True, "n": n})
        elif yol == "/api/kalite":
            import rapor

            kod = self._kod(g)
            rapor.kalite_yaz(kod, str(g.get("tarih") or dt.date.today().isoformat())[:10], str(g.get("vardiya") or "")[:30],
                             g.get("toplam"), g.get("hatali"))
            return self._json({"tamam": True})
        elif yol == "/api/kalibre":
            kod = self._kod(g)
            if not ayar_yolu(kod).exists():
                return self._json({"hata": f"Ayar bulunamadı: {kod}"}, 404)
            tur = "lamba" if g.get("tur") == "lamba" else "hareket"
            sifre = str(g["sifre"]) if g.get("sifre") is not None else None
            yanik = [str(x) for x in (g.get("yanik") or [])]
            try:
                an = max(0.0, float(g.get("an") or 0))
            except (TypeError, ValueError):
                an = 0.0
            ad = ayar_oku(kod).get("ad", kod)
            ok, m = is_baslat("kalibrasyon", f"{'Lamba' if tur == 'lamba' else 'Hareket'} kalibrasyonu · {ad}", is_kalibre, kod, tur, yanik, an, sifre)
        elif yol == "/api/genel":
            yeni = {}
            if isinstance(g.get("tesis"), str):
                yeni["tesis"] = g["tesis"].strip()[:80] or "Tesis"
            if isinstance(g.get("vardiya_plani"), dict):
                yeni["vardiya_plani"] = vardiya_plani_temizle(g["vardiya_plani"])
            if isinstance(g.get("nedenler"), list):
                nedenler = list(dict.fromkeys(str(x).strip()[:60] for x in g["nedenler"] if str(x).strip()))[:40]
                if not nedenler:
                    return self._json({"hata": "Nedenler listesi boş olamaz."}, 400)
                yeni["nedenler"] = nedenler
            if isinstance(g.get("baglantilar"), list):
                import baglanti

                ham = [x for x in g["baglantilar"][:20] if isinstance(x, dict)]
                yeni["baglantilar"] = baglanti.gizlileri_ayir(ham, [baglanti.temizle(x) for x in ham])
            if "ag_erisimi" in g:
                yeni["ag_erisimi"] = bool(g["ag_erisimi"])
                if yeni["ag_erisimi"] and not depo.genel().get("api_anahtari"):
                    yeni["api_anahtari"] = secrets.token_urlsafe(32)
            if g.get("anahtar_yenile"):
                yeni["api_anahtari"] = secrets.token_urlsafe(32)
            depo.genel_yaz(yeni)
            return self._json({"tamam": True, "genel": depo.genel()})
        elif yol == "/api/baglanti/dene":
            import baglanti

            ham = g.get("baglanti") or {}
            b = baglanti.temizle(ham)
            if str(ham.get("token") or "").strip():
                b["_token"] = str(ham["token"]).strip()  # yalnızca bu deneme için bellekte
            tamam, mesaj = baglanti.dene(b)
            return self._json({"tamam": tamam, "mesaj": mesaj})
        elif yol == "/api/onvif/kesfet":  # ağdaki ONVIF kameraları ve kayıt cihazları (şifre gerekmez)
            import onvif_istemci

            return self._json({"cihazlar": onvif_istemci.kesfet(3.0)})
        elif yol == "/api/onvif/profiller":  # cihazın kanalları ve profilleri; şifre yalnızca bu istekte kullanılır, saklanmaz
            import onvif_istemci

            try:
                cihaz = onvif_istemci.Cihaz(str(g.get("ip") or "").strip(), int(g.get("port") or 80), str(g.get("kullanici") or "admin"), str(g.get("sifre") or ""))
                profiller = cihaz.profiller()
                return self._json({"cihaz": cihaz.bilgi(), "profiller": profiller})
            except (onvif_istemci.OnvifHatasi, ValueError) as e:
                return self._json({"hata": str(e)}, 400)
        elif yol == "/api/ayar/kanallar":  # kayıt cihazının kanalları ayrı kameralar olarak: ya hepsi eklenir ya hiçbiri
            try:
                return self._json({"tamam": True, **kameralari_olustur(kanal_ayarlari(g.get("taban"), g.get("kanallar"), g.get("profiller")))})
            except AyarHatasi as e:
                return self._json({"hata": str(e)}, 400)
        elif yol == "/api/ayar":
            try:
                if g.get("yeni"):  # yalnızca yeni kamera: var olanın üstüne yazılmaz
                    sonuc = kameralari_olustur([g.get("ayar")])
                    return self._json({"tamam": True, "kod": sonuc["kodlar"][0], "notlar": sonuc["notlar"]})
                kod, ayar, notlar = _ayar_hazirla(g.get("ayar"))
            except AyarHatasi as e:
                return self._json({"hata": str(e)}, 400)
            with _AYAR_KILIDI:
                yollar.AYAR.mkdir(parents=True, exist_ok=True)
                ayar_yolu(kod).write_text(json.dumps(ayar, ensure_ascii=False, indent=1), encoding="utf-8")
            return self._json({"tamam": True, "kod": kod, "notlar": notlar})
        elif yol == "/api/ayar/sil":
            kod = self._kod(g)
            if self._mesgul() and (AKTIF.kod == kod or AKTIF.tur == "ornek"):
                return self._json({"hata": "Önce bu kamerada çalışan işi bitirin ya da durdurun."}, 409)
            if izleme_calisiyor(kod):
                return self._json({"hata": "Bu kamera canlı izleniyor. Önce izlemeyi durdurun."}, 409)
            izleme_istenmez(kod)
            if kod not in yollar.ornek_kodlar():  # örnek kameranın ayarı kalır; kayıtları ve kareleri silinir
                ayar_yolu(kod).unlink(missing_ok=True)
                (yollar.AYAR / f"_kare_{kod}.jpg").unlink(missing_ok=True)
            depo.kamera_sil(kod)
            shutil.rmtree(yollar.CIKTI / kod, ignore_errors=True)
            return self._json({"tamam": True})
        elif yol == "/api/klasor":
            if hasattr(os, "startfile"):
                os.startfile(str(yollar.VERI))  # noqa: S606 - yalnızca kendi veri klasörümüz
            return self._json({"tamam": True})
        elif yol == "/api/kapat":
            self._json({"tamam": True})
            if AKTIF is not None:
                AKTIF.dur.set()
            threading.Thread(target=kapat, args=(self.server,), daemon=True).start()
            return None
        else:
            return self._json({"hata": "Bilinmeyen istek."}, 404)
        if not ok:
            return self._json({"hata": m}, 409)
        if yol in ("/api/is/test", "/api/is/video", "/api/kalibre") and AKTIF is not None:
            AKTIF.kod = kod
        return self._json({"tamam": True, "is": AKTIF.ozet() if AKTIF else None})


def kapanis_temizligi(is_bekle_sn: float = 20.0) -> None:
    """Program kapanırken: süren tek seferlik işi ve bütün canlı izlemeleri birlikte durdurur, (tek bir sınırlı süre) bitmelerini
    bekler; her iş sahnesini durdurup kuyruğun son kayıtlarını alabilsin ve açık parçaları kapatabilsin. Sonra arkada kalan
    arayüzsüz Studio süreçlerini birlikte kapatır. İlk andan itibaren yeni iş, yeni izleme ya da izleme isteği kabul edilmez
    (beklenirken sunucu istekleri yanıtlamayı sürdürebilir). İzlenmesi istenen kameralar listede kalır: program yeniden açılınca
    kendiliğinden başlar."""
    with IS_KILIDI:
        # is_baslat bayrağa IS_KILIDI, izleme_baslat _IZLEME_KILIDI altında bakar: bayrak ikisi de tutulurken kurulur, bundan
        # sonra ikisi de yeni iş kaydedemez (kilit sırası her yerde IS_KILIDI -> _IZLEME_KILIDI)
        with _IZLEME_KILIDI:
            KAPANIYOR.set()
            isler = [i for i in [AKTIF, *IZLEMELER.values()] if i is not None and i.durum == "calisiyor"]
    for i in isler:
        i.dur.set()
    son = time.monotonic() + is_bekle_sn
    while any(i.durum == "calisiyor" for i in isler) and time.monotonic() < son:
        time.sleep(0.3)
    try:
        import studio

        studio.durdur_hepsi()  # arayüzsüz Studio süreçleri arkada kalmasın
    except Exception:
        pass


def kapat(sunucu) -> None:
    time.sleep(0.4)
    print("Duruş Kamera kapatılıyor.", flush=True)
    kapanis_temizligi()
    sunucu.shutdown()


# ---------------------------------------------------------------- başlatma


def calisiyor_mu(port: int) -> bool:
    """Bu portta zaten bir Duruş Kamera çalışıyor mu?"""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/durum", timeout=2) as r:
            return json.loads(r.read().decode("utf-8")).get("uygulama") == yollar.UYGULAMA
    except Exception:
        return False


def splash_kapat() -> None:
    try:
        import pyi_splash  # yalnızca exe'de var

        pyi_splash.close()
    except Exception:
        pass


def isin() -> None:
    """Ağır kütüphaneleri arka planda yükle; ilk iş daha çabuk başlasın."""
    try:
        import kamera  # noqa: F401
        import kuyruk  # noqa: F401
    except Exception:
        traceback.print_exc(file=sys.__stderr__)


def main() -> None:
    ap = argparse.ArgumentParser(prog=yollar.UYGULAMA, description="Duruş Kamera: makine çalışıyor mu, duruyor mu; yerel sunucu")
    ap.add_argument("--port", type=int, default=VARSAYILAN_PORT)
    ap.add_argument("--tarayici-yok", action="store_true", help="tarayıcıyı açma")
    a = ap.parse_args()

    if calisiyor_mu(a.port):
        splash_kapat()
        url = f"http://127.0.0.1:{a.port}/"
        print(f"Duruş Kamera zaten çalışıyor: {url}")
        if not a.tarayici_yok:
            webbrowser.open(url)
        time.sleep(2)
        return

    sys.stdout, sys.stderr = YON_OUT, YON_ERR
    print(f"Duruş Kamera {yollar.SURUM}")
    if yollar.hazirla():
        print("İlk kurulum: veri klasörü hazırlandı.")
    if yollar.DONDURULMUS:  # algılama modeli arka planda bir kez SHA-256 ile doğrulanır; yoksa ya da bozuksa indirilir
        import studio_kurulum

        studio_kurulum.model_indirmeyi_baslat()
    import depo

    depo.vt()

    ag = bool(depo.genel().get("ag_erisimi")) and len(depo.genel().get("api_anahtari") or "") >= 20
    dinle = "0.0.0.0" if ag else "127.0.0.1"
    sunucu = None
    for port in [a.port] + list(range(a.port + 1, a.port + 25)):
        try:
            sunucu = Sunucu((dinle, port), Istek)
            break
        except OSError:
            if calisiyor_mu(port):
                splash_kapat()
                print(f"Duruş Kamera zaten çalışıyor: http://127.0.0.1:{port}/")
                if not a.tarayici_yok:
                    webbrowser.open(f"http://127.0.0.1:{port}/")
                time.sleep(2)
                return
    if sunucu is None:
        splash_kapat()
        print("Boş port bulunamadı.")
        time.sleep(5)
        raise SystemExit(1)
    port = sunucu.server_address[1]
    url = f"http://127.0.0.1:{port}/"
    DINLENEN.update(adres=dinle, port=port)
    if ag:
        try:
            DINLENEN["ag"] = sorted({b[4][0] for b in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET) if not b[4][0].startswith("127.")})
        except OSError:
            pass
        print("  Ağ erişimi AÇIK: ağdaki sistemler API anahtarıyla /api/v1/... adreslerini okuyabilir (arayüz yine yalnızca bu bilgisayardan).")
    print(f"  Adres   : {url}")
    print(f"  Veriler : {yollar.VERI}")
    print("Kapatmak için bu pencereyi kapatın (ya da Ayarlar sayfasındaki Kapat düğmesine basın).\n", flush=True)
    threading.Thread(target=isin, daemon=True).start()
    import kuyruk

    kuyruk_dur = threading.Event()
    threading.Thread(target=kuyruk.surekli, args=(kuyruk_dur, _bildir), name="kuyruk", daemon=True).start()
    # izlenmesi istenen kameralar açılışta kendiliğinden başlar; başlayamayan ya da hatayla biten yeniden denenir
    threading.Thread(target=izleme_dongusu, args=(kuyruk_dur,), name="izleme-plani", daemon=True).start()
    import baglanti

    threading.Thread(target=baglanti.ozet_dongusu, args=(kuyruk_dur,), name="ozet", daemon=True).start()
    threading.Thread(target=baglanti.uyari_dongusu, args=(kuyruk_dur,), name="durus-uyarisi", daemon=True).start()
    splash_kapat()
    if not a.tarayici_yok:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        sunucu.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        pass
    finally:
        sunucu.server_close()
    kapanis_temizligi()  # süren iş ve izlemeler durdurulup beklenir, arayüzsüz Studio süreçleri kapatılır


if __name__ == "__main__":
    main()
