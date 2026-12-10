"""Çıkışların sınanması (durum değişimi ve özet): baglanti.py, bağımsız kütüphanelerin yerel sunucularına karşı çalıştırılır.

  Modbus TCP  → pymodbus sunucusu (makine sırasına göre yazmaç ve bobin, özette kullanılabilirlik; geçersiz adres hatası)
  MQTT        → amqtt sunucusu + amqtt abonesi (QoS 0 ve 1; durum ve özet konuları)
  OPC UA      → asyncua sunucusu (Int32 durum kodu)
  e-posta     → aiosmtpd sunucusu
  webhook     → http.server

Çalıştırma: .venv\\Scripts\\python egitim\\dene_cikis.py   (requirements-gelistirme.txt kurulu olmalı)
"""
import asyncio
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent.parent))
import baglanti  # noqa: E402

baglanti._kamera_kodlari = lambda: ["torna1", "pres2"]  # Modbus makine sırası (ayar klasörü yerine)

SONUC = []
DEGISIM = {"kamera": "pres2", "kamera_ad": "Pres 2 · Şişli", "durum": "ARIZA", "neden": "kirmizi_isik", "ipucu": "arıza ışığı",
           "bas": "2026-11-11T10:00:00", "kimlik": "a1"}
CALISMA = dict(DEGISIM, durum="CALISIYOR", ipucu="yeşil ışık", kimlik="a2")
OZET = {"tur": "ozet", "zaman": "2026-11-11T10:05:00", "makineler": [
    {"kod": "torna1", "ad": "Torna 1", "durum": "CALISIYOR", "kullanilabilirlik": 0.8125, "durus_sayisi": 2},
    {"kod": "pres2", "ad": "Pres 2 · Şişli", "durum": "ARIZA", "kullanilabilirlik": 0.5, "durus_sayisi": 4}]}


def kontrol(ad, kosul, ek=""):
    SONUC.append((ad, bool(kosul)))
    print(("TAMAM  " if kosul else "HATA   ") + ad + (f"  [{ek}]" if ek else ""), flush=True)


# ---------------------------------------------------------------- Modbus
def modbus():
    from pymodbus.datastore import ModbusDeviceContext, ModbusSequentialDataBlock, ModbusServerContext
    from pymodbus.server import StartAsyncTcpServer

    cihaz = ModbusDeviceContext(co=ModbusSequentialDataBlock(1, [0] * 200), hr=ModbusSequentialDataBlock(1, [0] * 200),
                                di=ModbusSequentialDataBlock(1, [0] * 20), ir=ModbusSequentialDataBlock(1, [0] * 20))
    baglam = ModbusServerContext(devices={1: cihaz}, single=False)
    dongu = asyncio.new_event_loop()
    threading.Thread(target=lambda: (asyncio.set_event_loop(dongu), dongu.run_until_complete(StartAsyncTcpServer(context=baglam, address=("127.0.0.1", 5020)))), daemon=True).start()
    time.sleep(1.0)

    from pymodbus.client import ModbusTcpClient

    okuyan = ModbusTcpClient("127.0.0.1", port=5020)
    okuyan.connect()

    def bobin(a):
        return int(okuyan.read_coils(a, count=1, device_id=1).bits[0])

    def yazmac(a):
        return okuyan.read_holding_registers(a, count=1, device_id=1).registers[0]

    b = {"tur": "modbus", "sunucu": "127.0.0.1", "port": 5020, "birim": 1, "hedef": "yazmac", "adres": 10, "ozet_adres": 100}
    baglanti.ilet_degisim(b, DEGISIM)
    time.sleep(0.2)
    kontrol("Modbus: makine sırasındaki yazmaca durum kodu (pres2 → 10+1 = 3 arıza)", yazmac(11) == 3 and yazmac(10) == 0, f"yazmaç={yazmac(11)}")
    baglanti.ilet_degisim(b, CALISMA)
    time.sleep(0.2)
    kontrol("Modbus: çalışmaya dönünce 1", yazmac(11) == 1)
    baglanti.ilet_ozet(b, OZET)
    time.sleep(0.2)
    kontrol("Modbus: özette kullanılabilirlik binde (100 = 812, 101 = 500)", yazmac(100) == 812 and yazmac(101) == 500, f"{yazmac(100)} {yazmac(101)}")
    bb = {**b, "hedef": "bobin", "adres": 3, "durumlar": ["ARIZA", "DURUYOR"]}
    baglanti.ilet_degisim(bb, DEGISIM)
    time.sleep(0.2)
    kontrol("Modbus: bobin (3+1) arızada 1", bobin(4) == 1, f"bobin={bobin(4)}")
    kontrol("Modbus: bobinde durumlar süzgeci uygulanmaz (dönüş de iletilir)", baglanti.uygun(bb, CALISMA))
    baglanti.ilet_degisim(bb, CALISMA)
    time.sleep(0.2)
    kontrol("Modbus: çalışmaya dönünce bobin 0", bobin(4) == 0)
    kontrol("Modbus: komşu adresler değişmedi", bobin(3) == 0 and bobin(5) == 0 and yazmac(12) == 0)
    tamam, mesaj = baglanti.dene({**b, "adres": 500})
    kontrol("Modbus: geçersiz adreste anlaşılır hata", not tamam and "adres" in mesaj, mesaj)
    tamam, mesaj = baglanti.dene({**b, "port": 5999})
    kontrol("Modbus: ulaşılamayan PLC'de hata", not tamam, mesaj)


# ---------------------------------------------------------------- MQTT
def mqtt():
    from amqtt.broker import Broker
    from amqtt.client import MQTTClient

    gelen = []
    hazir = threading.Event()

    async def calis():
        sunucu = Broker({"listeners": {"default": {"type": "tcp", "bind": "127.0.0.1:18830"}}, "sys_interval": 0,
                         "auth": {"allow-anonymous": True}, "topic-check": {"enabled": False}})
        await sunucu.start()
        abone = MQTTClient()
        await abone.connect("mqtt://127.0.0.1:18830/")
        await abone.subscribe([("atolye/#", 1)])
        hazir.set()
        try:
            while True:
                m = await abone.deliver_message(timeout_duration=8)
                gelen.append((m.topic, bytes(m.data)))
        except Exception:
            pass

    threading.Thread(target=lambda: asyncio.run(calis()), daemon=True).start()
    hazir.wait(10)
    time.sleep(0.3)
    b = {"tur": "mqtt", "sunucu": "127.0.0.1", "port": 18830, "konu": "atolye", "qos": 0}
    baglanti.ilet_degisim(b, DEGISIM)
    baglanti.ilet_ozet({**b, "qos": 1}, OZET)
    time.sleep(1.5)
    konular = [k for k, _ in gelen]
    kontrol("MQTT: durum değişimi <konu>/<kamera>/durum (QoS 0)", "atolye/pres2/durum" in konular, str(konular))
    kontrol("MQTT: özet <konu>/ozet (QoS 1, sunucu onayladı)", "atolye/ozet" in konular)
    if gelen:
        veri = json.loads(dict(gelen)["atolye/pres2/durum"].decode("utf-8"))
        kontrol("MQTT: ileti durum JSON'u (kod 3, Türkçe karakterler bozulmadı)", veri["durum_kodu"] == 3 and veri["kamera_ad"] == "Pres 2 · Şişli"
                and veri["durum_ad"] == "Arıza", veri["kamera_ad"])


# ---------------------------------------------------------------- OPC UA
def opcua():
    from asyncua import ua
    from asyncua.sync import Client, Server

    sunucu = Server()
    sunucu.set_endpoint("opc.tcp://127.0.0.1:48400/durus/")
    ns = sunucu.register_namespace("durus-deneme")
    nesne = sunucu.nodes.objects.add_object(ns, "Hat")
    kod = nesne.add_variable(ua.NodeId("Pres2Durum", ns), "Pres2Durum", ua.Variant(0, ua.VariantType.Int32))
    kod.set_writable()
    sunucu.start()
    try:
        b = {"tur": "opcua", "adres": "opc.tcp://127.0.0.1:48400/durus/", "dugum": f"ns={ns};s=Pres2Durum"}
        baglanti.ilet_degisim(b, DEGISIM)
        okuyan = Client("opc.tcp://127.0.0.1:48400/durus/")
        okuyan.connect()
        try:
            kontrol("OPC UA: Int32 düğüm = 3 (arıza)", okuyan.get_node(b["dugum"]).read_value() == 3)
            baglanti.ilet_degisim(b, CALISMA)
            kontrol("OPC UA: çalışmaya dönünce 1", okuyan.get_node(b["dugum"]).read_value() == 1)
        finally:
            okuyan.disconnect()
        tamam, mesaj = baglanti.dene({**b, "dugum": f"ns={ns};s=Yok"})
        kontrol("OPC UA: olmayan düğümde hata", not tamam, mesaj)
    finally:
        sunucu.stop()


# ---------------------------------------------------------------- e-posta
def eposta():
    from aiosmtpd.controller import Controller

    gelen = []

    class Tutucu:
        async def handle_DATA(self, sunucu, oturum, zarf):
            gelen.append((zarf.mail_from, zarf.rcpt_tos, zarf.content.decode("utf-8", "replace")))
            return "250 OK"

    denetci = Controller(Tutucu(), hostname="127.0.0.1", port=8025)
    denetci.start()
    try:
        baglanti.ilet_degisim({"tur": "eposta", "sunucu": "127.0.0.1", "port": 8025, "tls": False, "gonderen": "durus@ornek.test",
                               "alicilar": ["amir@ornek.test", "bakim@ornek.test"]}, DEGISIM)
        time.sleep(0.3)
        kontrol("E-posta: sunucu iletiyi aldı, iki alıcı", len(gelen) == 1 and len(gelen[0][1]) == 2, str(gelen[0][:2]) if gelen else "")
        kontrol("E-posta: konu satırı var", bool(gelen) and "Subject:" in gelen[0][2])
        tamam, mesaj = baglanti.dene({"tur": "eposta", "sunucu": "127.0.0.1", "port": 8025, "tls": False, "alicilar": ["a@ornek.test"], "kullanici": "x", "sifre_degiskeni": "DURUS_YOK_BOYLE_DEGISKEN"})
        kontrol("E-posta: şifre değişkeni yoksa gönderilmez", not tamam and "DURUS_YOK_BOYLE_DEGISKEN" in mesaj, mesaj)
    finally:
        denetci.stop()


# ---------------------------------------------------------------- webhook
def webhook():
    gelen = []

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            gelen.append((self.path, dict(self.headers), self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode("utf-8")))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *a):
            pass

    s = HTTPServer(("127.0.0.1", 8799), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    baglanti.ilet_degisim({"tur": "webhook", "adres": "http://127.0.0.1:8799/durum", "basliklar": {"X-Kaynak": "atolye"}}, DEGISIM)
    baglanti.ilet_degisim({"tur": "teams", "adres": "http://127.0.0.1:8799/teams"}, DEGISIM)
    baglanti.ilet_ozet({"tur": "webhook", "adres": "http://127.0.0.1:8799/ozet", "kameralar": ["torna1"]}, OZET)
    ilk = json.loads(gelen[0][2]) if gelen else {}
    kontrol("Webhook: durum JSON'u ve özel başlık ulaştı", len(gelen) == 3 and ilk.get("durum") == "ARIZA" and ilk.get("durum_kodu") == 3
            and gelen[0][1].get("X-Kaynak") == "atolye")
    kontrol("Teams/Slack biçimi: kısa metin", len(gelen) > 1 and "Pres 2 · Şişli: Arıza" in json.loads(gelen[1][2])["text"])
    kontrol("Özet: bağlantının kameraları süzülür", len(gelen) > 2 and [m["kod"] for m in json.loads(gelen[2][2])["makineler"]] == ["torna1"])
    kontrol("Süzgeç: durum ve kamera", not baglanti.uygun({"durumlar": ["DURUYOR"]}, DEGISIM) and baglanti.uygun({"durumlar": ["ARIZA"]}, DEGISIM)
            and not baglanti.uygun({"kameralar": ["baska"]}, DEGISIM) and not baglanti.uygun({"durum_degisimi": False}, DEGISIM)
            and not baglanti.uygun({"acik": False}, DEGISIM))
    try:
        baglanti.temizle({"tur": "webhook", "adres": "ftp://x"})
        kontrol("Temizle: geçersiz adres reddedilir", False)
    except SystemExit:
        kontrol("Temizle: geçersiz adres reddedilir", True)
    t = baglanti.temizle({"tur": "modbus", "sunucu": "10.0.0.2", "durumlar": ["ARIZA", "YOK"], "ozet_dk": "15", "sifre": "gizli"})
    kontrol("Temizle: bilinmeyen durum ve şifre alanı atılır", t["durumlar"] == ["ARIZA"] and t["ozet_dk"] == 15 and "sifre" not in t)
    s.shutdown()


for ad, fn in (("Modbus", modbus), ("MQTT", mqtt), ("OPC UA", opcua), ("e-posta", eposta), ("webhook", webhook)):
    try:
        fn()
    except Exception as e:
        import traceback

        traceback.print_exc()
        kontrol(f"{ad}: sınama çalışmadı", False, repr(e)[:200])
basarili = sum(1 for _, k in SONUC if k)
print(f"\n{basarili}/{len(SONUC)} kontrol geçti")
sys.exit(0 if basarili == len(SONUC) else 1)
