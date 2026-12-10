"""Geliştirici aracı: programla gelen hazır sahneyi (kurulum/sahne/durus-kamera.augerun) yeniden üretir.

Studio sahne dosyalarını şifreli yazar; sahne bu yüzden bir kez, geliştirici bilgisayarında açık Studio'da kurulur ve
Studio'nun kendi "arayüzsüz dışa aktarma"sıyla (hmi.export, target=headless) .augerun dosyası olarak yazılır. Elle
kaydetmek gerekmez:

    1. AugeLab Studio'yu açın (MCP varsayılan 127.0.0.1:8765 adresinde açık olmalı).
    2. python kurulum/sablon.py           → Sürü bloklarını Studio'ya kaydeder, sahneyi yeni bir sekmede kurar ve
                                            kurulum/sahne/durus-kamera.augerun olarak dışa aktarır
    3. Studio'yu kapatın (sekmeyi kaydetmeniz gerekmez).

`python -m studio run` .augerun dosyasını .pmod gibi çalıştırır. Dosya depoya konmaz (.gitignore).

Sahne üç Sürü bloğundan oluşur: Sürü Video → Sürü Algılama → Sürü Sayım. Kamera kodunu üçüne de veren bir
metin girişi de vardır; arayüzsüz koşuda o değer yok sayılır (kamera ortam değişkeninden gelir).

Blok tanımları (studio_blok.py) değiştiğinde sahneyi yeniden üretmek gerekmez: bloklar sahneye adlarıyla bağlıdır ve panel
blok dosyalarını her çalıştırmada günceller. Yalnızca giriş/çıkış sayısı ya da sırası değişirse yeniden üretin.
Kullanıcı bilgisayarında bu araç çalışmaz; orada sahne Studio penceresi açılmadan çalıştırılır (studio.py).
"""
from __future__ import annotations

import asyncio
import json
import secrets
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import studio_blok  # noqa: E402

ADRES = "http://127.0.0.1:8765/mcp"
OP_METIN = "119"  # String Input
KOD_BASLIGI = "Duruş Kamera Kodu"
SAHNE_KODU = "SURU"  # arayüzsüz koşuda yok sayılır: kamera ortam değişkeninden gelir (durus_motor.blok.ORTAM_KAMERA)


def _anahtar() -> str:
    return "suru-" + secrets.token_hex(12)


async def cagir(arac: str, arg: dict[str, Any]) -> dict[str, Any]:
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    async with streamable_http_client(ADRES) as (oku, yaz, *_):
        async with ClientSession(oku, yaz) as oturum:
            await oturum.initialize()
            sonuc = await oturum.call_tool(arac, arg)
    yuk = getattr(sonuc, "structuredContent", None) or getattr(sonuc, "structured_content", None) or {}
    if not yuk and sonuc.content:
        try:
            yuk = json.loads(getattr(sonuc.content[0], "text", "") or "{}")
        except ValueError:
            yuk = {"error": getattr(sonuc.content[0], "text", "")}
    if getattr(sonuc, "isError", False) or getattr(sonuc, "is_error", False) or yuk.get("error"):
        raise SystemExit(f"{arac}: {json.dumps(yuk.get('error') or yuk, ensure_ascii=False)[:500]}")
    veri = dict(yuk.get("data") or {})
    if yuk.get("operation") and "operation" not in veri:
        veri["operation"] = yuk["operation"]
    return veri


async def bekle(veri: dict[str, Any], sinir_sn: float) -> dict[str, Any]:
    is_ = veri.get("operation") or veri
    bas = time.monotonic()
    while is_.get("state") in ("queued", "running") and time.monotonic() - bas < sinir_sn:
        dahasi = await cagir("operation.get", {"operationId": is_["id"], "waitTimeoutMs": 15000, "updateLimit": 1})
        is_ = dahasi.get("operation") or dahasi
    return is_


def sahne_kaynagi() -> str:
    b = studio_blok
    return "\n".join([
        f"kod = node('{OP_METIN}', title='{KOD_BASLIGI}')",
        f"kaynak = node('{b.VIDEO_OP}', title='{b.VIDEO_BASLIK}')",
        f"algi = node('{b.ALGILA_OP}', title='{b.ALGILA_BASLIK}')",
        f"kural = node('{b.SAYIM_OP}', title='{b.SAYIM_BASLIK}')",
        f"kod.params['threshold'] = '{SAHNE_KODU}'",
        "connect(kod.out[0], kaynak.in_[0])",     # Kamera
        "connect(kaynak.out[0], algi.in_[0])",    # Image
        "connect(kod.out[0], algi.in_[1])",       # Kamera
        "connect(kaynak.out[1], algi.in_[2])",    # Zaman
        "connect(kaynak.out[0], kural.in_[0])",   # Image
        "connect(algi.out[0], kural.in_[1])",     # Tespitler
        "connect(kod.out[0], kural.in_[2])",      # Kamera
        "connect(kaynak.out[1], kural.in_[3])",   # Zaman
        "connect(kaynak.out[2], kural.in_[4])",   # Bitti
    ]) + "\n"


async def main() -> None:
    is_ = await bekle(await cagir("node.custom.create", {"specifications": studio_blok.TANIMLAR, "replaceExisting": True,
                                                          "idempotencyKey": _anahtar()}), 120)
    if is_.get("state") != "succeeded":
        raise SystemExit(f"Sürü blokları Studio'ya eklenemedi: {is_.get('error') or is_.get('state')}")
    veri = await cagir("graph.program", {"target": "create_new", "expectedRevision": "none", "idempotencyKey": _anahtar(),
                                         "source": sahne_kaynagi()})
    klasor = Path(__file__).resolve().parent / "sahne"
    klasor.mkdir(parents=True, exist_ok=True)
    disari = await cagir("hmi.export", {"target": "headless", "sceneId": veri.get("scene"), "name": "durus-kamera", "autoStart": True,
                                        "outputPath": str(klasor), "idempotencyKey": _anahtar()})
    print(f"Sahne Studio'da kuruldu (sahne {veri.get('scene')}) ve dışa aktarıldı:\n  {disari.get('augerunPath')}\n"
          "Studio'yu kapatabilirsiniz; sekmeyi kaydetmeniz gerekmez.")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main())
