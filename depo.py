"""Veritabanı (SQLite, tek dosya: veri/durus.db): durum parçaları, ölçümler, çevrimler, kalite girişleri.

Bütün zamanlar yerel saatle ISO biçiminde ("2026-11-11T09:30:00") tutulur.
"""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
import threading

import yollar

_KILIT = threading.RLock()

SEMA = """
CREATE TABLE IF NOT EXISTS parca (            -- makinenin bir durumda kaldığı süre (motorun "segment"i)
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kimlik TEXT NOT NULL UNIQUE,    -- motorun verdiği kimlik (parça açılırken ve kapanırken aynı)
  kamera TEXT NOT NULL, kamera_ad TEXT NOT NULL,
  durum TEXT NOT NULL,            -- CALISIYOR | BEKLIYOR | ARIZA | DURUYOR | KAPALI | BILINMIYOR
  neden TEXT,                     -- motorun ipucu kodu (kirmizi_isik, operator_yok, hareket_yok, ...)
  ipucu TEXT,                     -- ipucunun metni
  bas TEXT NOT NULL,
  bit TEXT,                       -- parça sürüyorsa NULL
  sure_sn REAL NOT NULL DEFAULT 0,
  kare TEXT,                      -- cikti/ altındaki başlangıç karesi (kişiler gizlenmiş)
  etiket TEXT,                    -- kullanıcının seçtiği duruş nedeni (genel ayardaki listeden)
  etiket_notu TEXT, etiket_zamani TEXT,
  ornek INTEGER NOT NULL DEFAULT 0,
  kosu TEXT
);
CREATE INDEX IF NOT EXISTS parca_kamera ON parca(kamera, bas);
CREATE INDEX IF NOT EXISTS parca_bas ON parca(bas);

CREATE TABLE IF NOT EXISTS olcum (            -- 30 sn'de bir: durum süreleri, lamba ve hareket düzeyleri
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kamera TEXT NOT NULL, zaman TEXT NOT NULL,
  durum TEXT, sureler TEXT NOT NULL, cevrim INTEGER NOT NULL DEFAULT 0,
  ayrinti TEXT,                   -- JSON: lambalar, hareket bölgeleri
  son_kare TEXT,
  ornek INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS olcum_kamera ON olcum(kamera, zaman);

CREATE TABLE IF NOT EXISTS cevrim (           -- deneysel çevrim sayacının her çevrimi
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kamera TEXT NOT NULL, zaman TEXT NOT NULL, sure_sn REAL NOT NULL,
  ornek INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS cevrim_kamera ON cevrim(kamera, zaman);

CREATE TABLE IF NOT EXISTS kalite (           -- elle girilen üretim ve hatalı adet (OEE kalite oranı)
  kamera TEXT NOT NULL, tarih TEXT NOT NULL, vardiya TEXT NOT NULL DEFAULT '',
  toplam INTEGER, hatali INTEGER NOT NULL DEFAULT 0, notlar TEXT, zaman TEXT,
  PRIMARY KEY (kamera, tarih, vardiya)
);
"""


def baglan() -> sqlite3.Connection:
    yollar.VERI.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(yollar.VT), timeout=30, check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    c.executescript(SEMA)
    return c


_VT: sqlite3.Connection | None = None


def vt() -> sqlite3.Connection:
    global _VT
    with _KILIT:
        if _VT is None:
            _VT = baglan()
        return _VT


def kapat() -> None:
    global _VT
    with _KILIT:
        if _VT is not None:
            _VT.close()
            _VT = None


def simdi() -> str:
    return dt.datetime.now().replace(microsecond=0).isoformat()


def sor(sql: str, *p) -> list[dict]:
    with _KILIT:
        return [dict(r) for r in vt().execute(sql, p).fetchall()]


def yaz(sql: str, *p) -> int:
    with _KILIT:
        c = vt().execute(sql, p)
        vt().commit()
        return c.lastrowid


def ekle(tablo: str, kayit: dict) -> int:
    alanlar = list(kayit)
    return yaz(f"INSERT INTO {tablo} ({', '.join(alanlar)}) VALUES ({', '.join('?' * len(alanlar))})",
               *[json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v for v in kayit.values()])


def kamera_sil(kod: str, yalniz_ornek: bool = False) -> None:
    ek = " AND ornek = 1" if yalniz_ornek else ""
    with _KILIT:
        for tablo in ("parca", "olcum", "cevrim"):
            vt().execute(f"DELETE FROM {tablo} WHERE kamera = ?{ek}", (kod,))
        if not yalniz_ornek:
            vt().execute("DELETE FROM kalite WHERE kamera = ?", (kod,))
        vt().commit()


# ---------------------------------------------------------------- genel ayarlar

VARSAYILAN_GENEL = {
    "tesis": "Atölye",
    # Vardiya planı (motor/durus_motor/vardiya.py): boşsa her an planlı sayılır
    "vardiya_plani": {"gunler": {}},
    "nedenler": ["Malzeme bekleme", "Ayar/setup", "Arıza", "Mola", "Operatör yok", "Planlı bakım", "Diğer"],
    "baglantilar": [],   # [{"ad": "...", "tur": "webhook", "adres": "https://...", "durum_degisimi": true, "ozet_dk": 0}]
}


def genel() -> dict:
    try:
        g = json.loads(yollar.GENEL_AYAR.read_text(encoding="utf-8"))
    except Exception:
        g = {}
    return {**VARSAYILAN_GENEL, **g}


def genel_yaz(g: dict) -> None:
    yollar.VERI.mkdir(parents=True, exist_ok=True)
    yollar.GENEL_AYAR.write_text(json.dumps({**genel(), **g}, ensure_ascii=False, indent=1), encoding="utf-8")
