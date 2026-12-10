"""Telegram çıkışı ve duruş uyarısı sınaması. Gerçek Telegram'a hiç istek gitmez: Bot API yerine yerel sahte bir HTTP
sunucusu çalışır (baglanti.TELEGRAM_API). Veri klasörü geçicidir; bot anahtarı DPAPI ile saklanır.

  python egitim/dene_telegram.py
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
kok = Path(__file__).resolve().parent.parent
veri = Path(tempfile.mkdtemp(prefix="durus_telegram_"))
os.environ["DURUS_KAMERA_VERI"] = str(veri)
sys.path.insert(0, str(kok))
sys.path.insert(0, str(kok / "motor"))
sys.path.insert(0, str(kok / "motor" / "deps"))

import baglanti  # noqa: E402
import depo  # noqa: E402
import gizli  # noqa: E402
import uygulama  # noqa: E402
import yollar  # noqa: E402

sonuc: list[tuple[str, bool]] = []
ANAHTAR = "123456789:AAH-sahte_anahtar_yalnizca_sinama_0042"


def denetle(ad, kosul, ek=""):
    sonuc.append((ad, bool(kosul)))
    print(("  geçti  " if kosul else "  KALDI  ") + ad + (f"  [{ek}]" if ek and not kosul else ""), flush=True)


# ------------------------------------------------------------------ sahte Bot API
GELEN: list[dict] = []
SENARYO: list[tuple[int, dict]] = []  # sıradaki yanıtlar (kod, gövde); boşsa 200 ok


class SahteTelegram(BaseHTTPRequestHandler):
    def do_POST(self):
        govde = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        GELEN.append({"yol": self.path, **govde})
        kod, yanit = SENARYO.pop(0) if SENARYO else (200, {"ok": True, "result": {"message_id": len(GELEN)}})
        veri_ = json.dumps(yanit).encode()
        self.send_response(kod)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(veri_)))
        self.end_headers()
        self.wfile.write(veri_)

    def log_message(self, *a):
        pass


tg = ThreadingHTTPServer(("127.0.0.1", 0), SahteTelegram)
threading.Thread(target=tg.serve_forever, daemon=True).start()
baglanti.TELEGRAM_API = f"http://127.0.0.1:{tg.server_address[1]}"
baglanti.TELEGRAM_BEKLEMELER = (0.05, 0.1, 0.2)

print("Telegram gönderimi (sahte Bot API)")
B = {"tur": "telegram", "ad": "Telefon", "kimlik": "abcdef012345", "sohbet": "-1001234567", "_token": ANAHTAR}
baglanti.telegram_gonder(B, "deneme")
denetle("sendMessage: doğru yol, sohbet ve metin", len(GELEN) == 1 and GELEN[0]["yol"] == f"/bot{ANAHTAR}/sendMessage"
        and GELEN[0]["chat_id"] == "-1001234567" and GELEN[0]["text"] == "deneme", GELEN)

GELEN.clear()
SENARYO[:] = [(500, {"ok": False, "description": "Internal"}), (502, {"ok": False}), (200, {"ok": True})]
t0 = time.monotonic()
baglanti.telegram_gonder(B, "yeniden dene")
denetle("5xx: artan beklemeyle yeniden denenir, üçüncüde gider", len(GELEN) == 3 and time.monotonic() - t0 >= 0.15)

GELEN.clear()
SENARYO[:] = [(429, {"ok": False, "description": "Too Many Requests", "parameters": {"retry_after": 1}}), (200, {"ok": True})]
t0 = time.monotonic()
baglanti.telegram_gonder(B, "sınır")
denetle("429: retry_after kadar beklenip yeniden denenir", len(GELEN) == 2 and time.monotonic() - t0 >= 0.95)

GELEN.clear()
SENARYO[:] = [(401, {"ok": False, "description": "Unauthorized"})]
try:
    baglanti.telegram_gonder(B, "yanlış anahtar")
    hata = ""
except baglanti.TelegramHatasi as e:
    hata = str(e)
denetle("401 kalıcı: yeniden denenmez, anlaşılır hata", len(GELEN) == 1 and "401" in hata and "Unauthorized" in hata, hata)
denetle("hata metninde bot anahtarı yok", ANAHTAR not in hata and ANAHTAR.split(":")[1] not in hata)

GELEN.clear()
SENARYO[:] = [(503, {"ok": False, "description": f"bot{ANAHTAR} geçici"})] * 4
try:
    baglanti.telegram_gonder(B, "hep hata")
    hata = ""
except baglanti.TelegramHatasi as e:
    hata = str(e)
denetle("4 denemede de 5xx: vazgeçilir (1 + 3 yeniden deneme)", len(GELEN) == 4 and hata, hata)
denetle("yanıtta anahtar geçse de hata metninde maskelenir", ANAHTAR not in hata and "••••" in hata, hata)

GELEN.clear()
SENARYO.clear()
eski = baglanti.TELEGRAM_DAKIKADA
baglanti.TELEGRAM_DAKIKADA = 3
B2 = dict(B, kimlik="0123456789ab")
gonderildi, atlandi = 0, 0
for i in range(5):
    try:
        baglanti.telegram_gonder(B2, f"ileti {i}")
        gonderildi += 1
    except baglanti.TelegramHatasi as e:
        atlandi += "hız sınırı" in str(e)
baglanti.TELEGRAM_DAKIKADA = eski
denetle("hız sınırı: dakikada 3 iletiye ayarlıyken 3 gider, 2 atlanır", gonderildi == 3 and atlandi == 2 and len(GELEN) == 3)

# ------------------------------------------------------------------ duruş uyarısı kararları
print("Duruş uyarısı (karar işlevi)")
b = {"tur": "telegram", "kimlik": "abcdef012345", "durus_uyarisi": True, "gecikme_dk": 2}
mak = {"kamera": "torna3", "kamera_ad": "TORNA-3", "durum": "ARIZA", "neden": "kirmizi_isik", "ipucu": "arıza ışığı",
       "bas": "2026-12-11T14:22:00", "durus_bas": "2026-12-11T14:22:00"}
gon: dict = {}
t = dt.datetime(2026, 12, 11, 14, 23, 30)
denetle("gecikme dolmadan (1,5 dk) ileti yok", baglanti.durus_uyarilari(b, [mak], t, gon) == [] and gon == {})
u = baglanti.durus_uyarilari(b, [mak], t + dt.timedelta(seconds=30), gon)
denetle("2 dk dolunca bir ileti: \"TORNA-3 durdu · ARIZA ışığı · 14:22\"", len(u) == 1 and u[0]["metin"] == "TORNA-3 durdu · ARIZA ışığı · 14:22",
        u and u[0]["metin"])
denetle("aynı duruş için ikinci ileti yok", baglanti.durus_uyarilari(b, [mak], t + dt.timedelta(minutes=5), gon) == [])
duruyor = dict(mak, durum="DURUYOR", neden="operator_yok", ipucu="operatör yok", bas="2026-12-11T14:26:00")
denetle("ARIZA → DURUYOR (aynı duruş): yeni ileti yok", baglanti.durus_uyarilari(b, [duruyor], t + dt.timedelta(minutes=6), gon) == [])
calisti = dict(mak, durum="CALISIYOR", neden="yesil_isik", ipucu="çalışıyor ışığı", bas="2026-12-11T14:34:00", durus_bas="2026-12-11T14:34:00")
u = baglanti.durus_uyarilari(b, [calisti], t + dt.timedelta(minutes=11), gon)
denetle("çalışınca: \"TORNA-3 tekrar çalışıyor · 12 dk durdu\"", len(u) == 1 and u[0]["metin"] == "TORNA-3 tekrar çalışıyor · 12 dk durdu",
        u and u[0]["metin"])
denetle("çalışmaya dönünce kayıt silinir; ikinci 'çalışıyor' gitmez", gon == {} and baglanti.durus_uyarilari(b, [calisti], t, gon) == [])
kisa = dict(mak, durus_bas="2026-12-11T15:00:00", bas="2026-12-11T15:00:00")
baglanti.durus_uyarilari(b, [kisa], dt.datetime(2026, 12, 11, 15, 1), gon)
u = baglanti.durus_uyarilari(b, [dict(calisti, bas="2026-12-11T15:01:30")], dt.datetime(2026, 12, 11, 15, 1, 30), gon)
denetle("2 dk'dan kısa duruş: ne 'durdu' ne 'çalışıyor' iletisi", u == [])
d2 = dict(mak, durum="DURUYOR", neden="hareket_yok", ipucu="hareket yok", durus_bas="2026-12-11T16:00:00", bas="2026-12-11T16:00:00")
u = baglanti.durus_uyarilari(b, [d2], dt.datetime(2026, 12, 11, 16, 3), gon)
denetle("DURUYOR metni: \"TORNA-3 durdu · DURUYOR · hareket yok · 16:00\"", u and u[0]["metin"] == "TORNA-3 durdu · DURUYOR · hareket yok · 16:00",
        u and u[0]["metin"])
u = baglanti.durus_uyarilari(b, [dict(d2, durum="KAPALI", neden="vardiya_disi")], dt.datetime(2026, 12, 11, 17, 0), gon)
denetle("vardiya bitince (KAPALI) kayıt sessizce silinir", u == [] and gon == {})
bek = dict(mak, durum="BEKLIYOR", neden="operator_var")
denetle("BEKLİYOR uyarı vermez", baglanti.durus_uyarilari(b, [bek], dt.datetime(2026, 12, 11, 18, 0), gon) == [])
denetle("kamera süzgeci: listede olmayan makine için ileti yok",
        baglanti.durus_uyarilari(dict(b, kameralar=["pres1"]), [mak], dt.datetime(2026, 12, 11, 18, 0), {}) == [])
denetle("gecikme 0: hemen gönderilir", len(baglanti.durus_uyarilari(dict(b, gecikme_dk=0), [mak], dt.datetime(2026, 12, 11, 14, 22), {})) == 1)

print("Aynı uyarı öbür yollarla (webhook, e-posta)")
WEB: list[dict] = []


class Kanca(BaseHTTPRequestHandler):
    def do_POST(self):
        WEB.append(json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0))))
        self.send_response(204)
        self.end_headers()

    def log_message(self, *a):
        pass


kanca = ThreadingHTTPServer(("127.0.0.1", 0), Kanca)
threading.Thread(target=kanca.serve_forever, daemon=True).start()
u = baglanti.durus_uyarilari(b, [mak], t + dt.timedelta(minutes=3), {})[0]
baglanti.uyari_ilet({"tur": "webhook", "adres": f"http://127.0.0.1:{kanca.server_address[1]}/k"}, u)
denetle("webhook: durus_uyarisi JSON'u aynı metinle", WEB and WEB[0]["tur"] == "durus_uyarisi" and WEB[0]["olay"] == "durdu"
        and WEB[0]["metin"] == "TORNA-3 durdu · ARIZA ışığı · 14:22", WEB)
EPOSTA = []
asil = baglanti.eposta_gonder
baglanti.eposta_gonder = lambda b_, konu, govde: EPOSTA.append((konu, govde))
baglanti.uyari_ilet({"tur": "eposta"}, u)
baglanti.eposta_gonder = asil
denetle("e-posta: konu ve gövdede aynı metin", EPOSTA == [("[Duruş Kamera] TORNA-3 durdu · ARIZA ışığı · 14:22", "TORNA-3 durdu · ARIZA ışığı · 14:22")])

# ------------------------------------------------------------------ canlı makineler (veritabanından)
print("Canlı makinelerin duruş başlangıcı (veritabanı)")
yollar.hazirla()
(yollar.AYAR / "torna3.json").write_text(json.dumps({"ad": "TORNA-3", "kod": "torna3", "kamera": {"tur": "rtsp", "ip": "10.0.0.3"}}), encoding="utf-8")
(yollar.AYAR / "kayit.json").write_text(json.dumps({"ad": "Kayıt", "kod": "kayit", "kamera": {"tur": "dosya", "yol": "x.mp4"}}), encoding="utf-8")
for kod, durum, bas, bit in [("torna3", "CALISIYOR", "2026-12-11T13:00:00", "2026-12-11T14:20:00"),
                             ("torna3", "BEKLIYOR", "2026-12-11T14:20:00", "2026-12-11T14:22:00"),
                             ("torna3", "ARIZA", "2026-12-11T14:22:00", None),
                             ("kayit", "ARIZA", "2026-12-11T09:00:00", None)]:
    depo.ekle("parca", {"kimlik": f"{kod}-{bas}", "kamera": kod, "kamera_ad": kod, "durum": durum, "neden": "kirmizi_isik" if durum == "ARIZA" else None,
                        "ipucu": None, "bas": bas, "bit": bit, "sure_sn": 0, "kosu": "k"})
import kuyruk  # noqa: E402

kuyruk.CANLI.update({"torna3": {"an": time.time()}, "kayit": {"an": time.time()}, "eski": {"an": time.time() - 3600}})
m = baglanti.canli_makineler(dt.datetime(2026, 12, 11, 14, 30))
denetle("yalnızca canlı kaynak (video dosyası ve nabzı eski olan hariç)", [x["kamera"] for x in m] == ["torna3"], m)
denetle("duruş başlangıcı = son çalışmanın bitişi (14:20; araya giren BEKLİYOR dahil)", m and m[0]["durus_bas"] == "2026-12-11T14:20:00", m)

# ------------------------------------------------------------------ anahtar saklama ve panel uçları
print("Bot anahtarı: DPAPI'de, genel.json'da ve yanıtlarda yok")
sunucu = uygulama.Sunucu(("127.0.0.1", 0), uygulama.Istek)
port = sunucu.server_address[1]
threading.Thread(target=sunucu.serve_forever, daemon=True).start()


def istek(yol, govde=None):
    r = urllib.request.Request(f"http://127.0.0.1:{port}{yol}", data=None if govde is None else json.dumps(govde).encode("utf-8"),
                               headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=30) as y:
            return y.status, y.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        with e:
            return e.code, e.read().decode("utf-8")


GELEN.clear()
k, y = istek("/api/baglanti/dene", {"baglanti": {"tur": "telegram", "ad": "Telefon", "sohbet": "123456789", "token": ANAHTAR}})
denetle("\"Test mesajı gönder\": kaydetmeden formdaki anahtarla gider", k == 200 and json.loads(y)["tamam"] and len(GELEN) == 1
        and "test mesajı" in GELEN[0]["text"], y)
k, y = istek("/api/genel", {"baglantilar": [{"tur": "telegram", "ad": "Telefon", "sohbet": "123456789", "token": ANAHTAR,
                                             "durus_uyarisi": True, "gecikme_dk": 2}]})
kayit = depo.genel()["baglantilar"][0]
denetle("kaydedildi: anahtar yerine son dört karakterlik ipucu", k == 200 and kayit["token_ipucu"] == "••••0042" and "token" not in kayit, kayit)
butun = b"".join(p.read_bytes() for p in veri.rglob("*") if p.is_file())
denetle("anahtar veri klasöründe hiçbir dosyada düz metin değil (genel.json, veritabanı, gizli/)", ANAHTAR.encode() not in butun
        and ANAHTAR.split(":")[1].encode() not in butun)
denetle("DPAPI dosyası var ve aynı kullanıcı geri açabiliyor", gizli.oku(f"telegram-{kayit['kimlik']}") == ANAHTAR
        and (veri / "gizli" / f"telegram-{kayit['kimlik']}.dpapi").is_file())
k, y = istek("/api/durum")
denetle("/api/durum anahtarı içermez (yalnızca ipucu)", k == 200 and ANAHTAR not in y and ANAHTAR.split(":")[1] not in y and "••••0042" in y)
GELEN.clear()
k, y = istek("/api/baglanti/dene", {"baglanti": dict(kayit)})
denetle("kayıtlı bağlantıyla test: anahtar DPAPI'den okunur", k == 200 and json.loads(y)["tamam"] and GELEN and GELEN[0]["yol"] == f"/bot{ANAHTAR}/sendMessage", y)
k, y = istek("/api/genel", {"baglantilar": [dict(kayit, gecikme_dk=5)]})
denetle("anahtarsız yeniden kaydetmede anahtar korunur", k == 200 and gizli.oku(f"telegram-{kayit['kimlik']}") == ANAHTAR
        and depo.genel()["baglantilar"][0]["gecikme_dk"] == 5)
k, y = istek("/api/genel", {"baglantilar": [dict(kayit, token="kisa")]})
denetle("geçersiz biçimli anahtar 400", k == 400)
k, y = istek("/api/genel", {"baglantilar": []})
denetle("bağlantı silinince DPAPI dosyası da silinir", k == 200 and gizli.adlar() == [])
k, y = istek("/api/genel", {"baglantilar": [{"tur": "telegram", "ad": "x", "sohbet": "telefon numarası"}]})
denetle("geçersiz sohbet kimliği 400", k == 400)

sunucu.shutdown()
tg.shutdown()
kanca.shutdown()
depo.kapat()
gecen = sum(1 for _, k in sonuc if k)
print(f"\n{gecen}/{len(sonuc)} denetim geçti")
sys.exit(0 if gecen == len(sonuc) else 1)
