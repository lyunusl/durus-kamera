"""Dış bağlantılar: makinenin durum değişimlerini ve düzenli özeti kullanıcının tanımladığı sistemlere iletir.

genel.json içinde "baglantilar" listesi; her bağlantının türü ve süzgeçleri vardır:

  {"ad": "...", "tur": "...", "acik": true, "kameralar": ["torna1"], "durumlar": ["ARIZA", "DURUYOR"],
   "durum_degisimi": true, "ozet_dk": 0, ...türe özel alanlar}
  durumlar: yalnızca bu durumlara geçişler iletilir (boş: hepsi) · ozet_dk: kaç dakikada bir özet (0: özet yok)

Türler ve alanları:
  webhook   adres, basliklar? ({"Ad": "değer"})          durum değişimi ve özet JSON olarak POST edilir
  slack     adres (gelen webhook)                          kısa metin
  teams     adres (gelen webhook)                          kısa metin
  mqtt      sunucu, port (1883), konu, qos (0|1), kalici?, durum değişimi <konu>/<kamera>/durum, özet <konu>/ozet
            kullanici?, sifre_degiskeni?
  modbus    sunucu, port (502), birim (1), hedef ("yazmac"|"bobin"), adres
            yazmac: makinenin durum kodu adres + makine sırasına yazılır (işlev 6); özet açıksa ozet_adres + sıraya
                    bugünkü kullanılabilirlik ‰ (binde) yazılır
            bobin:  makine "durumlar"dan birindeyse 1, değilse 0 (işlev 5), adres + makine sırası
            Makine sırası: "kameralar" listesindeki sıra (liste boşsa kodların alfabetik sırası).
  opcua     adres (opc.tcp://...), dugum ("ns=2;s=Durum"), kullanici?, sifre_degiskeni?   durum kodu yazılır
  eposta    sunucu, port (587), tls (true), gonderen, alicilar [..], kullanici?, sifre_degiskeni?
  telegram  sohbet (chat id), kimlik; bot anahtarı gizli.py ile DPAPI'de (genel.json'a yazılmaz) ya da token_degiskeni

Duruş uyarısı (telegram, eposta, webhook, slack, teams; "durus_uyarisi": true, "gecikme_dk": 2): makine çalışmayı
bırakıp ARIZA ya da DURUYOR durumunda en az gecikme_dk dakika kalınca bir kez "Torna 3 durdu · ARIZA ışığı · 14:22",
yeniden çalışınca "Torna 3 tekrar çalışıyor · 12 dk durdu". Yalnızca canlı izlenen kameralar için (video dosyası
analizinde gönderilmez). Telegram'a giden iletiler hız sınırlıdır ve geçici hatada artan beklemeyle yeniden denenir.

Durum kodları (Modbus/OPC UA): 0 bilinmiyor, 1 çalışıyor, 2 bekliyor, 3 arıza, 4 duruyor, 5 kapalı.
Şifreler ayar dosyasına YAZILMAZ: "sifre_degiskeni" alanında adı verilen ortam değişkeninden okunur.
Görüntü gönderilmez; yalnızca metin bilgileri gider. Veri yalnızca kullanıcının yazdığı adreslere gider.
Çıkışlar, panel durum değişimini AugeLab Studio'dan aldığında tetiklenir (debounce süresi + bir-iki saniye sonra); bu
çıkışlar bilgi ve kayıt içindir, makine emniyet devresi olarak KULLANILAMAZ.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import secrets
import socket
import struct
import threading
import time
import urllib.error
import urllib.request

import depo
import gizli

TURLER = {
    "webhook": "Webhook (JSON)", "slack": "Slack", "teams": "Microsoft Teams", "mqtt": "MQTT", "modbus": "Modbus TCP (PLC)",
    "opcua": "OPC UA (PLC / SCADA)", "eposta": "E-posta (SMTP)", "telegram": "Telegram",
}
UYARI_TURLERI = ("telegram", "eposta", "webhook", "slack", "teams")  # duruş uyarısı gönderebilenler
UYARI_DURUMLARI = ("ARIZA", "DURUYOR")
TELEGRAM_API = os.environ.get("DURUS_TELEGRAM_API", "https://api.telegram.org")  # sınamada sahte sunucu
TELEGRAM_BEKLEMELER = (1.0, 2.0, 4.0)  # geçici hatada yeniden denemeden önce (sn)
TELEGRAM_DAKIKADA = 20                  # bir bağlantıdan dakikada en çok ileti (Telegram'ın grup sınırı)
DURUM_KODLARI = {"BILINMIYOR": 0, "CALISIYOR": 1, "BEKLIYOR": 2, "ARIZA": 3, "DURUYOR": 4, "KAPALI": 5}
DURUM_ADLARI = {"BILINMIYOR": "Bilinmiyor", "CALISIYOR": "Çalışıyor", "BEKLIYOR": "Bekliyor", "ARIZA": "Arıza", "DURUYOR": "Duruyor",
                "KAPALI": "Kapalı"}
ORNEK_DEGISIM = {"kamera": "deneme", "kamera_ad": "Deneme makinesi", "durum": "ARIZA", "neden": "kirmizi_isik", "ipucu": "arıza ışığı",
                 "bas": "2026-01-01T12:00:00", "kimlik": "deneme"}


def _sifre(b: dict) -> str | None:
    ad = b.get("sifre_degiskeni")
    return os.environ.get(ad) if ad else None


def degisim_yuku(p: dict) -> dict:
    return {"tur": "durum", "kamera": p["kamera"], "kamera_ad": p.get("kamera_ad") or p["kamera"], "durum": p["durum"],
            "durum_ad": DURUM_ADLARI.get(p["durum"], p["durum"]), "durum_kodu": DURUM_KODLARI.get(p["durum"], 0),
            "ipucu": p.get("ipucu"), "zaman": p["bas"]}


def degisim_metni(p: dict) -> str:
    return f"{p.get('kamera_ad') or p['kamera']}: {DURUM_ADLARI.get(p['durum'], p['durum'])}" + (f" ({p['ipucu']})" if p.get("ipucu") else "") + \
        f" · {p['bas'].replace('T', ' ')}"


def ozet_metni(oz: dict) -> str:
    satirlar = [f"Duruş Kamera özeti · {oz['zaman'].replace('T', ' ')}"]
    for m in oz["makineler"]:
        a = m.get("kullanilabilirlik")
        satirlar.append(f"{m['ad']}: {DURUM_ADLARI.get(m.get('durum') or '', '–')} · bugün kullanılabilirlik "
                        f"{'–' if a is None else f'%{100 * a:.0f}'} · {m.get('durus_sayisi', 0)} duruş")
    return "\n".join(satirlar)


# ---------------------------------------------------------------- HTTP


def _http(adres: str, govde: dict, basliklar: dict | None = None) -> None:
    if not str(adres).startswith(("http://", "https://")):
        raise ValueError("adres http:// ya da https:// ile başlamalı")
    istek = urllib.request.Request(adres, data=json.dumps(govde, ensure_ascii=False).encode("utf-8"), method="POST",
                                   headers={"Content-Type": "application/json; charset=utf-8", "User-Agent": "DurusKamera", **(basliklar or {})})
    with urllib.request.urlopen(istek, timeout=8) as r:
        r.read()


# ---------------------------------------------------------------- Telegram


class TelegramHatasi(Exception):
    pass


_TG_KILIT = threading.Lock()
_TG_GECMIS: dict[str, list[float]] = {}  # bağlantı kimliği → son bir dakikadaki gönderim anları


def telegram_anahtari(b: dict) -> str | None:
    """Bot anahtarı: denemede formdan gelen (_token), yoksa DPAPI'de saklanan, yoksa ortam değişkeni."""
    return b.get("_token") or (gizli.oku(f"telegram-{b['kimlik']}") if b.get("kimlik") else None) or \
        (os.environ.get(b["token_degiskeni"]) if b.get("token_degiskeni") else None)


def _hiz_siniri(anahtar: str) -> None:
    """Bir bağlantıdan dakikada en çok TELEGRAM_DAKIKADA ileti; sınır dolmuşsa ileti atılır (TelegramHatasi)."""
    with _TG_KILIT:
        simdi = time.monotonic()
        gecmis = [t for t in _TG_GECMIS.get(anahtar, []) if simdi - t < 60.0]
        if len(gecmis) >= TELEGRAM_DAKIKADA:
            _TG_GECMIS[anahtar] = gecmis
            raise TelegramHatasi(f"hız sınırı: dakikada en çok {TELEGRAM_DAKIKADA} ileti; ileti atlandı")
        gecmis.append(simdi)
        _TG_GECMIS[anahtar] = gecmis


def telegram_gonder(b: dict, metin: str) -> None:
    """sendMessage. 429'da Telegram'ın söylediği kadar (en çok 30 sn), ağ ya da 5xx hatasında artan beklemeyle yeniden
    dener; 400/401/403/404 kalıcıdır (anahtar ya da sohbet yanlış). Bot anahtarı hiçbir hata metnine girmez."""
    anahtar = telegram_anahtari(b)
    sohbet = str(b.get("sohbet") or "").strip()
    if not anahtar:
        raise TelegramHatasi("bot anahtarı yok: Telegram çıkışını düzenleyip anahtarı yazın")
    if not sohbet:
        raise TelegramHatasi("sohbet kimliği (chat id) yazılmamış")
    _hiz_siniri(b.get("kimlik") or sohbet)
    govde = json.dumps({"chat_id": sohbet, "text": metin[:4000], "disable_web_page_preview": True}, ensure_ascii=False).encode("utf-8")
    son_hata = ""
    for deneme in range(len(TELEGRAM_BEKLEMELER) + 1):
        bekle = None
        try:
            istek = urllib.request.Request(f"{TELEGRAM_API}/bot{anahtar}/sendMessage", data=govde, method="POST",
                                           headers={"Content-Type": "application/json; charset=utf-8", "User-Agent": "DurusKamera"})
            with urllib.request.urlopen(istek, timeout=10) as y:
                yanit = json.loads(y.read() or b"{}")
            if yanit.get("ok"):
                return
            son_hata = str(yanit.get("description") or "Telegram iletiyi kabul etmedi")[:160]
            break
        except urllib.error.HTTPError as e:
            try:
                ayrinti = json.loads(e.read() or b"{}")
            except ValueError:
                ayrinti = {}
            son_hata = f"Telegram {e.code}: {str(ayrinti.get('description') or e.reason)[:140]}"
            if e.code == 429:
                bekle = min(30.0, float((ayrinti.get("parameters") or {}).get("retry_after") or 1))
            elif e.code < 500:
                break  # kalıcı: anahtar ya da sohbet yanlış
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
            son_hata = _hata_metni(e)
        if deneme < len(TELEGRAM_BEKLEMELER):
            time.sleep(bekle if bekle is not None else TELEGRAM_BEKLEMELER[deneme])
    raise TelegramHatasi(son_hata.replace(anahtar, "••••"))


# ---------------------------------------------------------------- MQTT 3.1.1 (yalnızca yayımlama)


def _mqtt_dizi(s: bytes) -> bytes:
    return struct.pack("!H", len(s)) + s


def _mqtt_uzunluk(n: int) -> bytes:
    out = bytearray()
    while True:
        b, n = n % 128, n // 128
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def _oku(s: socket.socket, n: int) -> bytes:
    veri = b""
    while len(veri) < n:
        parca = s.recv(n - len(veri))
        if not parca:
            raise ConnectionError("bağlantı kapandı")
        veri += parca
    return veri


def mqtt_yayimla(sunucu: str, port: int, konu: str, ileti: bytes, qos: int = 0, kalici: bool = False,
                 kullanici: str | None = None, sifre: str | None = None, istemci: str = "durus-kamera") -> None:
    bayrak = 0x02  # temiz oturum
    yuk_ = _mqtt_dizi(istemci.encode())
    if kullanici:
        bayrak |= 0x80
        yuk_ += _mqtt_dizi(kullanici.encode())
        if sifre is not None:
            bayrak |= 0x40
            yuk_ += _mqtt_dizi(sifre.encode())
    degisken = _mqtt_dizi(b"MQTT") + bytes([0x04, bayrak]) + struct.pack("!H", 30)
    with socket.create_connection((sunucu, int(port)), timeout=8) as s:
        s.settimeout(8)
        s.sendall(bytes([0x10]) + _mqtt_uzunluk(len(degisken) + len(yuk_)) + degisken + yuk_)
        yanit = _oku(s, 4)
        if yanit[0] != 0x20 or yanit[3] != 0:
            raise ConnectionError(f"MQTT sunucusu bağlantıyı reddetti (kod {yanit[3]})")
        qos = 1 if int(qos) == 1 else 0
        govde = _mqtt_dizi(konu.encode()) + (struct.pack("!H", 1) if qos else b"") + ileti
        s.sendall(bytes([0x30 | (qos << 1) | (1 if kalici else 0)]) + _mqtt_uzunluk(len(govde)) + govde)
        if qos:  # PUBACK beklenir; araya giren başka paketler (bazı sunucular saklı iletiyi geri yollar) atlanır
            for _ in range(16):
                tur = _oku(s, 1)[0]
                uzunluk, carpan = 0, 1
                while True:
                    b = _oku(s, 1)[0]
                    uzunluk += (b & 0x7F) * carpan
                    carpan *= 128
                    if not b & 0x80:
                        break
                if uzunluk:
                    _oku(s, uzunluk)
                if tur == 0x40:
                    break
            else:
                raise ConnectionError("MQTT sunucusu iletiyi onaylamadı")
        s.sendall(bytes([0xE0, 0x00]))


# ---------------------------------------------------------------- Modbus TCP


def modbus_yaz(sunucu: str, port: int, birim: int, hedef: str, adres: int, deger: int) -> None:
    """Tek bobin (işlev 5) ya da tek tutma yazmacı (işlev 6) yazar. `adres` sıfırdan başlar (40001 → 0)."""
    if hedef == "bobin":
        islev, veri = 5, 0xFF00 if deger else 0x0000
    else:
        islev, veri = 6, int(deger) & 0xFFFF
    pdu = struct.pack("!BHH", islev, int(adres) & 0xFFFF, veri)
    cerceve = struct.pack("!HHHB", 1, 0, len(pdu) + 1, int(birim) & 0xFF) + pdu
    with socket.create_connection((sunucu, int(port)), timeout=5) as s:
        s.settimeout(5)
        s.sendall(cerceve)
        bas = _oku(s, 7)
        uzunluk = struct.unpack("!H", bas[4:6])[0]
        yanit = _oku(s, uzunluk - 1)
        if yanit[0] & 0x80:
            kod = yanit[1] if len(yanit) > 1 else 0
            raise ConnectionError(f"PLC yazmayı reddetti (Modbus hata kodu {kod}: "
                                  f"{ {1: 'işlev desteklenmiyor', 2: 'adres geçersiz', 3: 'değer geçersiz', 4: 'cihaz hatası'}.get(kod, 'bilinmeyen') })")
        if yanit[0] != islev:
            raise ConnectionError("PLC'den beklenmeyen yanıt")


# ---------------------------------------------------------------- OPC UA


def opcua_yaz(adres: str, dugum: str, deger, kullanici: str | None = None, sifre: str | None = None) -> None:
    try:
        from asyncua import ua
        from asyncua.sync import Client
    except ImportError as e:
        raise RuntimeError("OPC UA için asyncua paketi kurulu değil") from e
    istemci = Client(adres, timeout=6)
    if kullanici:
        istemci.set_user(kullanici)
        if sifre is not None:
            istemci.set_password(sifre)
    istemci.connect()
    try:
        d = istemci.get_node(dugum)
        tur = d.read_data_type_as_variant_type()
        if tur == ua.VariantType.Boolean:
            deger = bool(deger) if not isinstance(deger, str) else deger.lower() in ("1", "true", "evet", "açık", "acik")
        elif tur in (ua.VariantType.Float, ua.VariantType.Double):
            deger = float(deger)
        elif tur != ua.VariantType.String:
            deger = int(deger)
        else:
            deger = str(deger)
        d.write_value(ua.DataValue(ua.Variant(deger, tur)))
    finally:
        istemci.disconnect()


# ---------------------------------------------------------------- e-posta


def eposta_gonder(b: dict, konu: str, govde: str) -> None:
    import smtplib
    from email.message import EmailMessage

    alicilar = [a for a in b.get("alicilar") or [] if a]
    if not alicilar:
        raise ValueError("alıcı yazılmamış")
    ileti = EmailMessage()
    ileti["Subject"], ileti["From"], ileti["To"] = konu, b.get("gonderen") or b.get("kullanici") or "durus-kamera@localhost", ", ".join(alicilar)
    ileti.set_content(govde)
    with smtplib.SMTP(b["sunucu"], int(b.get("port") or 587), timeout=10) as s:
        if b.get("tls", True):
            s.starttls()
        if b.get("kullanici"):
            sifre = _sifre(b)
            if sifre is None:
                raise ValueError(f"e-posta şifresi bulunamadı: {b.get('sifre_degiskeni') or 'sifre_degiskeni yazılmamış'} ortam değişkenini ayarlayın")
            s.login(b["kullanici"], sifre)
        s.send_message(ileti)


# ---------------------------------------------------------------- gönderim


def _sira(b: dict, kamera: str) -> int:
    liste = b.get("kameralar") or _kamera_kodlari()
    return liste.index(kamera) if kamera in liste else -1


def _kamera_kodlari() -> list[str]:
    import yollar

    return sorted(y.stem for y in yollar.AYAR.glob("*.json") if not y.stem.startswith("_"))


def ilet_degisim(b: dict, p: dict) -> None:
    """Bir durum değişimini bir bağlantıya iletir; başarısızsa hata fırlatır."""
    tur = b.get("tur", "webhook")
    if tur in ("slack", "teams"):
        _http(b.get("adres", ""), {"text": degisim_metni(p)})
    elif tur == "webhook":
        _http(b.get("adres", ""), degisim_yuku(p), b.get("basliklar") if isinstance(b.get("basliklar"), dict) else None)
    elif tur == "mqtt":
        mqtt_yayimla(b["sunucu"], b.get("port") or 1883, f"{b.get('konu') or 'durus'}/{p['kamera']}/durum",
                     json.dumps(degisim_yuku(p), ensure_ascii=False).encode("utf-8"), b.get("qos") or 0, bool(b.get("kalici", True)),
                     b.get("kullanici") or None, _sifre(b))
    elif tur == "modbus":
        sira = _sira(b, p["kamera"])
        if sira < 0:
            return
        hedef = b.get("hedef", "yazmac")
        if hedef == "bobin":
            deger = 1 if p["durum"] in (b.get("durumlar") or ["ARIZA", "DURUYOR"]) else 0
        else:
            deger = DURUM_KODLARI.get(p["durum"], 0)
        modbus_yaz(b["sunucu"], b.get("port") or 502, b.get("birim") or 1, hedef, (b.get("adres") or 0) + sira, deger)
    elif tur == "opcua":
        opcua_yaz(b.get("adres", ""), b.get("dugum", ""), DURUM_KODLARI.get(p["durum"], 0), b.get("kullanici") or None, _sifre(b))
    elif tur == "eposta":
        eposta_gonder(b, f"[Duruş Kamera] {p.get('kamera_ad') or p['kamera']}: {DURUM_ADLARI.get(p['durum'], p['durum'])}", degisim_metni(p))
    elif tur == "telegram":
        telegram_gonder(b, degisim_metni(p))
    else:
        raise ValueError(f"bilinmeyen bağlantı türü: {tur}")


def ilet_ozet(b: dict, oz: dict) -> None:
    tur = b.get("tur", "webhook")
    makineler = [m for m in oz["makineler"] if not b.get("kameralar") or m["kod"] in b["kameralar"]]
    oz = {**oz, "makineler": makineler}
    if tur in ("slack", "teams"):
        _http(b.get("adres", ""), {"text": ozet_metni(oz)})
    elif tur == "webhook":
        _http(b.get("adres", ""), oz, b.get("basliklar") if isinstance(b.get("basliklar"), dict) else None)
    elif tur == "mqtt":
        mqtt_yayimla(b["sunucu"], b.get("port") or 1883, f"{b.get('konu') or 'durus'}/ozet", json.dumps(oz, ensure_ascii=False).encode("utf-8"),
                     b.get("qos") or 0, bool(b.get("kalici", True)), b.get("kullanici") or None, _sifre(b))
    elif tur == "modbus" and b.get("hedef", "yazmac") == "yazmac":
        for m in makineler:
            sira = _sira(b, m["kod"])
            if sira >= 0 and m.get("kullanilabilirlik") is not None:
                modbus_yaz(b["sunucu"], b.get("port") or 502, b.get("birim") or 1, "yazmac", (b.get("ozet_adres") or 100) + sira,
                           int(round(1000 * m["kullanilabilirlik"])))
    elif tur == "eposta":
        eposta_gonder(b, "[Duruş Kamera] Özet", ozet_metni(oz))
    elif tur == "telegram":
        telegram_gonder(b, ozet_metni(oz))


def uygun(b: dict, p: dict) -> bool:
    if not b.get("acik", True) or not b.get("durum_degisimi", True):
        return False
    if b.get("kameralar") and p["kamera"] not in b["kameralar"]:
        return False
    if b.get("durumlar") and b.get("tur") != "modbus" and p["durum"] not in b["durumlar"]:
        return False  # Modbus bobini durumlar dışına çıkınca da sıfırlanmalı: hepsi iletilir
    return True


def _hata_metni(e: Exception) -> str:
    if isinstance(e, (TimeoutError, socket.timeout)) or "timed out" in str(e):
        return "karşı taraf yanıt vermedi (zaman aşımı); adres, port ve ağ bağlantısını kontrol edin"
    if isinstance(e, ConnectionRefusedError):
        return "bağlantı reddedildi; adres ve port doğru mu, karşıdaki hizmet açık mı"
    if isinstance(e, socket.gaierror):
        return "sunucu adı çözülemedi; adresi kontrol edin"
    return (str(e) or e.__class__.__name__)[:160]


def gonder(degisimler: list[dict]) -> list[str]:
    """Yeni durum değişimlerini açık bağlantılara iletir. Dönüş: ekrana yazılacak kısa notlar (hata dahil)."""
    hedefler = [b for b in depo.genel().get("baglantilar") or [] if b.get("acik", True)]
    if not hedefler or not degisimler:
        return []
    notlar = []
    for b in hedefler:
        n, hatalar = 0, []
        for p in degisimler:
            if not uygun(b, p):
                continue
            try:
                ilet_degisim(b, p)
                n += 1
            except Exception as e:
                hatalar.append(_hata_metni(e))
        if n or hatalar:
            ad = b.get("ad") or TURLER.get(b.get("tur"), "bağlantı")
            notlar.append(f"Bağlantı \"{ad}\": {n} durum değişimi iletildi" + (f"; {len(hatalar)} iletilemedi ({hatalar[0]})" if hatalar else "") + ".")
    return notlar


def ozet_hazirla() -> dict:
    import rapor

    makineler = [{"kod": k["kod"], "ad": k["ad"], "durum": k["durum"], "sure_sn": k["sure_sn"], **k["bugun"]} for k in rapor.kameralar()]
    return {"tur": "ozet", "zaman": depo.simdi(), "makineler": makineler}


_SON_OZET: dict[int, float] = {}


def ozet_dongusu(dur: threading.Event) -> None:
    """Arka plan: "ozet_dk" verilmiş bağlantılara düzenli özet gönderir."""
    while not dur.wait(15.0):
        try:
            hedefler = [(i, b) for i, b in enumerate(depo.genel().get("baglantilar") or []) if b.get("acik", True) and int(b.get("ozet_dk") or 0) > 0]
            if not hedefler:
                continue
            simdi = time.monotonic()
            gerekenler = [(i, b) for i, b in hedefler if simdi - _SON_OZET.get(i, -1e9) >= 60 * int(b["ozet_dk"])]
            if not gerekenler:
                continue
            oz = ozet_hazirla()
            for i, b in gerekenler:
                _SON_OZET[i] = simdi
                try:
                    ilet_ozet(b, oz)
                except Exception as e:
                    print(f"Özet iletilemedi ({b.get('ad') or b.get('tur')}): {_hata_metni(e)}", flush=True)
        except Exception:
            import sys
            import traceback

            traceback.print_exc(file=sys.__stderr__)


def dene(b: dict) -> tuple[bool, str]:
    """Bağlantıya bir deneme iletisi yollar. Dönüş: (başarılı mı, kısa açıklama)."""
    try:
        if b.get("tur") == "telegram":
            telegram_gonder(b, f"Duruş Kamera test mesajı · {depo.genel().get('tesis') or ''} · {depo.simdi()[11:16]}")
            return True, "Test mesajı gönderildi."
        ornek = dict(ORNEK_DEGISIM, bas=depo.simdi())
        if b.get("tur") == "modbus":
            ornek["kamera"] = (b.get("kameralar") or _kamera_kodlari() or ["deneme"])[0]
            b = {**b, "kameralar": b.get("kameralar") or [ornek["kamera"]]}
        ilet_degisim(b, ornek)
        return True, "Deneme iletisi gönderildi."
    except Exception as e:
        return False, _hata_metni(e)


def gizlileri_ayir(ham: list[dict], temiz: list[dict]) -> list[dict]:
    """Arayüzden gelen Telegram bot anahtarını DPAPI'ye yazar (genel.json'a girmez), bağlantıda yalnızca son dört
    karakterlik ipucu kalır. Silinen Telegram bağlantılarının anahtarları da silinir."""
    for h, t in zip(ham, temiz):
        anahtar = str(h.get("token") or "").strip()
        if t["tur"] == "telegram" and anahtar:
            if not re.fullmatch(r"\d{3,20}:[A-Za-z0-9_-]{20,100}", anahtar):
                raise SystemExit("Telegram bot anahtarı geçersiz görünüyor (BotFather'ın verdiği 123456:ABC… biçiminde olmalı).")
            gizli.sakla(f"telegram-{t['kimlik']}", anahtar)
            t["token_ipucu"] = gizli.ipucu(anahtar)
    kalan = {f"telegram-{t['kimlik']}" for t in temiz if t["tur"] == "telegram"}
    for ad in gizli.adlar():
        if ad.startswith("telegram-") and ad not in kalan:
            gizli.sil(ad)
    return temiz


def temizle(b: dict) -> dict:
    """Arayüzden gelen bağlantıyı doğrular ve yalnızca bilinen alanları saklar (şifre alanı saklanmaz)."""
    tur = b.get("tur") if b.get("tur") in TURLER else "webhook"
    def sayi(alan, varsayilan, en_az, en_cok):
        try:
            return max(en_az, min(en_cok, int(float(b.get(alan, varsayilan)))))
        except (TypeError, ValueError):
            return varsayilan
    def yazi(alan, uzunluk=300):
        return str(b.get(alan) or "").strip()[:uzunluk]
    def liste(alan):
        return [str(x)[:60] for x in (b.get(alan) or []) if x][:64] if isinstance(b.get(alan), list) else []
    out = {"ad": yazi("ad", 60) or TURLER[tur], "tur": tur, "acik": bool(b.get("acik", True)), "kameralar": liste("kameralar"),
           "durumlar": [d for d in liste("durumlar") if d in DURUM_KODLARI], "durum_degisimi": bool(b.get("durum_degisimi", True)),
           "ozet_dk": sayi("ozet_dk", 0, 0, 1440), "kimlik": yazi("kimlik", 24) if re.fullmatch(r"[a-f0-9]{8,24}", yazi("kimlik", 24))
           else secrets.token_hex(6)}
    if tur in UYARI_TURLERI:
        out.update(durus_uyarisi=bool(b.get("durus_uyarisi", tur == "telegram")), gecikme_dk=sayi("gecikme_dk", 2, 0, 1440))
    if tur in ("webhook", "slack", "teams"):
        out["adres"] = yazi("adres", 500)
        if not out["adres"].startswith(("http://", "https://")):
            raise SystemExit("Bağlantı adresi http:// ya da https:// ile başlamalı.")
        if tur == "webhook" and isinstance(b.get("basliklar"), dict):
            out["basliklar"] = {str(k)[:60]: str(v)[:300] for k, v in list(b["basliklar"].items())[:8]}
    elif tur == "mqtt":
        out.update(sunucu=yazi("sunucu", 200), port=sayi("port", 1883, 1, 65535), konu=yazi("konu", 200) or "durus", qos=sayi("qos", 0, 0, 1),
                   kalici=bool(b.get("kalici", True)), kullanici=yazi("kullanici", 80), sifre_degiskeni=yazi("sifre_degiskeni", 60))
    elif tur == "modbus":
        out.update(sunucu=yazi("sunucu", 200), port=sayi("port", 502, 1, 65535), birim=sayi("birim", 1, 0, 255),
                   hedef="bobin" if b.get("hedef") == "bobin" else "yazmac", adres=sayi("adres", 0, 0, 65535),
                   ozet_adres=sayi("ozet_adres", 100, 0, 65535))
    elif tur == "opcua":
        out.update(adres=yazi("adres", 300), dugum=yazi("dugum", 200), kullanici=yazi("kullanici", 80), sifre_degiskeni=yazi("sifre_degiskeni", 60))
        if not out["adres"].startswith("opc.tcp://") or not out["dugum"]:
            raise SystemExit("OPC UA adresi opc.tcp:// ile başlamalı ve düğüm yazılmalı (ör. ns=2;s=Durum).")
    elif tur == "eposta":
        out.update(sunucu=yazi("sunucu", 200), port=sayi("port", 587, 1, 65535), tls=bool(b.get("tls", True)), gonderen=yazi("gonderen", 120),
                   alicilar=[str(a).strip()[:120] for a in (b.get("alicilar") or []) if str(a).strip()][:20] if isinstance(b.get("alicilar"), list) else [],
                   kullanici=yazi("kullanici", 120), sifre_degiskeni=yazi("sifre_degiskeni", 60))
    elif tur == "telegram":
        out.update(sohbet=yazi("sohbet", 64), token_degiskeni=yazi("token_degiskeni", 60), token_ipucu=yazi("token_ipucu", 12))
        if not re.fullmatch(r"-?\d{1,20}|@[A-Za-z0-9_]{4,64}", out["sohbet"]):
            raise SystemExit("Telegram sohbet kimliği sayı (ör. 123456789, grupta -100…) ya da @kanal_adi olmalı.")
    if tur in ("mqtt", "modbus", "eposta") and not out.get("sunucu"):
        raise SystemExit("Sunucu adresi yazılmamış.")
    return out


# ---------------------------------------------------------------- Duruş uyarısı (telefona anlık bildirim)


def _saat(iso: str) -> str:
    return iso[11:16]


def _sure_metni(sn: float) -> str:
    dk = int(round(sn / 60))
    return f"{dk} dk" if dk < 60 else f"{dk // 60} sa {dk % 60} dk"


def durus_metni(d: dict) -> str:
    """"Torna 3 durdu · ARIZA ışığı · 14:22" (saat: makinenin çalışmayı bıraktığı an)."""
    neden = "ARIZA ışığı" if d.get("neden") == "kirmizi_isik" else \
        DURUM_ADLARI.get(d["durum"], d["durum"]).upper() + (f" · {d['ipucu']}" if d.get("ipucu") else "")
    return f"{d.get('kamera_ad') or d['kamera']} durdu · {neden} · {_saat(d['durus_bas'])}"


def calisma_metni(d: dict, durus_bas: str) -> str:
    sure = (dt.datetime.fromisoformat(d["bas"]) - dt.datetime.fromisoformat(durus_bas)).total_seconds()
    return f"{d.get('kamera_ad') or d['kamera']} tekrar çalışıyor · {_sure_metni(sure)} durdu"


def durus_uyarilari(b: dict, makineler: list[dict], simdi: dt.datetime, gonderilen: dict) -> list[dict]:
    """Saf karar işlevi (sınanır). makineler: her canlı makinenin son parçası
    {kamera, kamera_ad, durum, neden, ipucu, bas, durus_bas} — durus_bas: makinenin son kez çalışmayı (ya da vardiyayı)
    bıraktığı an. gonderilen: {"<bağlantı>|<kamera>": {"bas": durus_bas}} (yerinde güncellenir).
    Dönüş: [{"olay": "durdu" | "calisiyor", "metin", ...makine}]."""
    gecikme = 60.0 * float(b.get("gecikme_dk", 2) or 0)
    out = []
    for d in makineler:
        if b.get("kameralar") and d["kamera"] not in b["kameralar"]:
            continue
        anahtar = f"{b.get('kimlik') or b.get('ad')}|{d['kamera']}"
        once = gonderilen.get(anahtar)
        if d["durum"] in UYARI_DURUMLARI:
            if once and once.get("bas") == d["durus_bas"]:
                continue  # bu duruş için zaten gönderildi
            if (simdi - dt.datetime.fromisoformat(d["durus_bas"])).total_seconds() >= gecikme:
                gonderilen[anahtar] = {"bas": d["durus_bas"]}
                out.append({**d, "olay": "durdu", "metin": durus_metni(d)})
        elif d["durum"] == "CALISIYOR" and once:
            gonderilen.pop(anahtar, None)
            out.append({**d, "olay": "calisiyor", "metin": calisma_metni(d, once["bas"]), "durus_bas": once["bas"]})
        elif d["durum"] == "KAPALI" and once:
            gonderilen.pop(anahtar, None)  # vardiya bitti ya da makine kapatıldı: "tekrar çalışıyor" beklenmez
    return out


def uyari_ilet(b: dict, u: dict) -> None:
    tur = b.get("tur")
    if tur == "telegram":
        telegram_gonder(b, u["metin"])
    elif tur in ("slack", "teams"):
        _http(b.get("adres", ""), {"text": u["metin"]})
    elif tur == "webhook":
        _http(b.get("adres", ""), {"tur": "durus_uyarisi", "olay": u["olay"], "kamera": u["kamera"], "kamera_ad": u.get("kamera_ad"),
                                   "durum": u["durum"], "ipucu": u.get("ipucu"), "durus_bas": u["durus_bas"], "zaman": u["bas"],
                                   "metin": u["metin"]}, b.get("basliklar") if isinstance(b.get("basliklar"), dict) else None)
    elif tur == "eposta":
        eposta_gonder(b, f"[Duruş Kamera] {u['metin']}", u["metin"])


def canli_makineler(simdi: dt.datetime, nabiz_sn: float = 120.0) -> list[dict]:
    """Canlı izlenen (son nabzı yeni, kaynağı video dosyası olmayan) makinelerin son parçası ve duruşun başladığı an."""
    import kuyruk
    import yollar

    out = []
    for kod, c in list(kuyruk.CANLI.items()):
        if time.time() - max(c.get("an") or 0, c.get("nabiz") or 0) > nabiz_sn:
            continue
        try:
            ayar = json.loads((yollar.AYAR / f"{kod}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if (ayar.get("kamera") or {}).get("tur") == "dosya":
            continue
        son = depo.sor("SELECT * FROM parca WHERE kamera = ? ORDER BY bas DESC, id DESC LIMIT 1", kod)
        if not son:
            continue
        p = son[0]
        once = depo.sor("SELECT MAX(COALESCE(bit, bas)) AS t FROM parca WHERE kamera = ? AND durum IN ('CALISIYOR', 'KAPALI') "
                        "AND bas < ?", kod, p["bas"])
        out.append({"kamera": kod, "kamera_ad": p.get("kamera_ad") or ayar.get("ad") or kod, "durum": p["durum"], "neden": p.get("neden"),
                    "ipucu": p.get("ipucu"), "bas": p["bas"], "durus_bas": (once[0]["t"] if once and once[0]["t"] else p["bas"])})
    return out


def _uyari_kaydi_yolu():
    import yollar

    return yollar.VERI / "uyari-durumu.json"


def uyari_dongusu(dur: threading.Event, aralik_sn: float = 5.0) -> None:
    """Arka plan: duruş uyarısı açık bağlantılar için canlı makineleri izler. Gönderilenler dosyada tutulur: program yeniden
    açılınca aynı duruş için ikinci ileti gitmez."""
    yol = _uyari_kaydi_yolu()
    try:
        gonderilen = json.loads(yol.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        gonderilen = {}
    while not dur.wait(aralik_sn):
        try:
            hedefler = [b for b in depo.genel().get("baglantilar") or []
                        if b.get("acik", True) and b.get("durus_uyarisi") and b.get("tur") in UYARI_TURLERI]
            if not hedefler:
                continue
            simdi = dt.datetime.now().replace(microsecond=0)
            makineler = canli_makineler(simdi)
            once = json.dumps(gonderilen, sort_keys=True)
            for b in hedefler:
                for u in durus_uyarilari(b, makineler, simdi, gonderilen):
                    try:
                        uyari_ilet(b, u)
                        print(f"Duruş uyarısı gönderildi ({b.get('ad')}): {u['metin']}", flush=True)
                    except Exception as e:
                        print(f"Duruş uyarısı gönderilemedi ({b.get('ad') or b.get('tur')}): {_hata_metni(e)}", flush=True)
            if json.dumps(gonderilen, sort_keys=True) != once:
                yol.write_text(json.dumps(gonderilen, ensure_ascii=False), encoding="utf-8")
        except Exception:
            import sys
            import traceback

            traceback.print_exc(file=sys.__stderr__)
