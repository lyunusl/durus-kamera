"""Duruş Kamera kataloğu: makine durumları, lamba rolleri, duruş nedenleri ve varsayılan ayarlar.

Panel ve AugeLab Studio'daki motor aynı kataloğu kullanır (panel tarafında kurallar.py bu modülü yükler).

Durumlar (öncelik sırası durum.ham_durum'dadır):
  CALISIYOR   yeşil lamba yanıyor ya da hareket bölgesinde hareket var
  BEKLIYOR    sarı lamba yanıyor ya da hareket yokken operatör yerinde
  ARIZA       kırmızı lamba yanıyor
  DURUYOR     hareket yok, lamba yok, operatör yok ya da bilinmiyor
  KAPALI      lambalar uzun süre sönük ve hareket yok, ya da vardiya dışı
  BILINMIYOR  kamera görüntüsü yok

Kamera ayarı (veri/ayar/<kod>.json) içinde, koordinatlar karenin eni ve boyuna göre 0-1:
  "lambalar":  [{"id", "ad", "rol": yesil|sari|kirmizi|mavi|beyaz, "durum": (mavi/beyaz için eşlenen durum),
                 "poly": [[x, y], ...], "kal": {"kapali": {"v", "s"}, "acik": {"v", "s"}}}]
  "hareket":   [{"id", "ad", "poly", "esik": elle verilen eşik ya da null, "kal": {"ort", "std", "esik"}}]
  "operator":  {"poly": [...]} ya da null
  "durus":     {"debounce_sn", "kapali_sn", "cevrim": bool, "cevrim_en_az_sn", "kisi_gizle": bool}
"""
from __future__ import annotations

import os
import time

from . import community_model

DURUMLAR = {
    "CALISIYOR": {"ad": "Çalışıyor", "renk": "#2fbf71"},
    "BEKLIYOR": {"ad": "Bekliyor", "renk": "#f5b301"},
    "ARIZA": {"ad": "Arıza", "renk": "#e5484d"},
    "DURUYOR": {"ad": "Duruyor", "renk": "#ff7a1a"},
    "KAPALI": {"ad": "Kapalı", "renk": "#5b6270"},
    "BILINMIYOR": {"ad": "Bilinmiyor", "renk": "#8a7fd1"},
}
# Kullanılabilirliğe "çalışma" sayılan durum; geri kalan planlı süre duruştur (KAPALI ve BILINMIYOR dahil, ayrı gösterilir).
CALISMA = "CALISIYOR"
DURUS_DURUMLARI = ("BEKLIYOR", "ARIZA", "DURUYOR")

# Lamba rolleri: renk ve hangi durumu gösterdiği. Mavi ve beyaz lambanın durumu kamera ayarında seçilir.
LAMBA_ROLLERI = {
    "yesil": {"ad": "Yeşil", "durum": "CALISIYOR", "renkli": True},
    "sari": {"ad": "Sarı", "durum": "BEKLIYOR", "renkli": True},
    "kirmizi": {"ad": "Kırmızı", "durum": "ARIZA", "renkli": True},
    "mavi": {"ad": "Mavi", "durum": None, "renkli": True},
    "beyaz": {"ad": "Beyaz", "durum": None, "renkli": False},  # beyaz ışıkta doygunluk artmaz: yalnızca parlaklık
}

# Duruş nedenleri (panelde düzenlenebilir; ilk açılışta bu liste yazılır). Motorun ipucu nedenleri ayrıdır.
NEDENLER = ["Malzeme bekleme", "Ayar/setup", "Arıza", "Mola", "Operatör yok", "Planlı bakım", "Diğer"]

# Motorun kayıt ipucu (durum.ham_durum verir)
IPUCLARI = {
    "kirmizi_isik": "arıza ışığı",
    "yesil_isik": "çalışıyor ışığı",
    "sari_isik": "bekliyor ışığı",
    "ozel_isik": "özel ışık",
    "hareket": "hareket var",
    "operator_var": "operatör var, hareket yok",
    "operator_yok": "operatör yok",
    "hareket_yok": "hareket yok",
    "isiklar_sonuk": "ışıklar uzun süredir sönük",
    "vardiya_disi": "vardiya dışı",
    "kamera_yok": "kamera görüntüsü yok",
}

VARSAYILAN = {
    "debounce_sn": 5.0,          # yeni durum en az bu kadar sürmeden geçilmez
    "kapali_sn": 600.0,          # lambalar sönük ve hareket yokken bu süreden sonra KAPALI
    "durus_en_az_sn": 120.0,     # panelde "duruş" sayılan en kısa süre (Duruşlar listesi)
    "cevrim": False,             # çevrim sayacı (deneysel)
    "cevrim_en_az_sn": 2.0,      # çevrim sayılan en kısa hareket atımı
    "kisi_gizle": True,          # kaydedilen karelerde kişiler bulanıklaştırılır
    "lamba_tutma_sn": 1.5,       # yanıp sönen lamba bu süre içinde yandıysa yanık sayılır
    "hareket_pencere_sn": 2.0,   # hareket puanının ortancası bu pencerede alınır
}
DENEYSEL = {"cevrim": "Çevrim sayacı hareket atımlarını sayar; gerçek makinede doğrulanmadı."}

MODEL_DOSYASI = "durus-kisi.onnx"   # COCO YOLO11, yalnızca kişi sınıfı kullanılır
MODEL_DOSYALARI = [MODEL_DOSYASI]
MODEL_KLASORU = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "modeller")
KISI_ESIK = 0.35
ORTAM_SURUM = "DURUS_SURUM_KIPI"     # "1": yayım kipi (aşağıya bakın)


def surum_kipi(klasor: str | None = None) -> bool:
    """Yayım kipi: analiz yalnızca korumalı model paketi (community) AugeLab Studio lisansıyla açılırsa çalışır.

    Model klasöründe paket işareti varsa (kurulan program) ya da DURUS_SURUM_KIPI=1 verilmişse açıktır. Kaynak koddan
    geliştirirken (düz .onnx, işaret yok) kapalıdır: düz model açılır."""
    if os.environ.get(ORTAM_SURUM, "").strip() == "1":
        return True
    return community_model.isaretli(klasor or MODEL_KLASORU)


def model_var(yol: str) -> bool:
    """Model dosyası (kaynak koddan çalışırken düz .onnx) ya da paket girdisi yerinde mi."""
    if community_model.model_mi(yol):
        return os.path.isfile(yol + community_model.UZANTI)
    return os.path.isfile(yol)


def model_kilidi(klasor: str | None = None) -> dict:
    """Model paketinin durumu. Korumalı paket yalnızca AugeLab Studio'nun içinde, etkin lisansla açılır; panel modeli
    hiç açmaz, yalnızca dosyaların yerinde olup olmadığına bakar."""
    klasor = klasor or MODEL_KLASORU
    if community_model.isaretli(klasor) or any(community_model.model_mi(os.path.join(klasor, d)) for d in MODEL_DOSYALARI):
        return community_model.durum(klasor, MODEL_DOSYALARI)
    return {"sifreli": False, "durum": "duz"}


_EKSIK = {"t": 0.0, "klasor": None, "v": {}}


def eksik_modeller(klasor: str | None = None) -> dict[str, str]:
    """Model dosyası yerinde değilse {"kisi": dosya adı}. Sonuç beş saniye saklanır."""
    klasor = klasor or MODEL_KLASORU
    simdi = time.monotonic()
    if _EKSIK["klasor"] == klasor and simdi - _EKSIK["t"] < 5.0:
        return _EKSIK["v"]
    out = {} if model_var(os.path.join(klasor, MODEL_DOSYASI)) else {"kisi": MODEL_DOSYASI}
    _EKSIK.update(t=simdi, klasor=klasor, v=out)
    return out


def ayarlar(ayar: dict) -> dict:
    """Kameranın "durus" ayarını varsayılanlarla birleştirir."""
    out = dict(VARSAYILAN)
    for k, v in (ayar.get("durus") or {}).items():
        if k in VARSAYILAN and v is not None:
            out[k] = type(VARSAYILAN[k])(v)
    return out


def lamba_durumu(lamba: dict) -> str | None:
    """Lambanın gösterdiği durum (mavi/beyaz lambada ayardan)."""
    rol = LAMBA_ROLLERI.get(lamba.get("rol") or "")
    if rol is None:
        return None
    d = rol["durum"] or lamba.get("durum")
    return d if d in ("CALISIYOR", "BEKLIYOR", "ARIZA", "KAPALI") else None
