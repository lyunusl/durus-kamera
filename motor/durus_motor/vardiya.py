"""Vardiya planı: haftanın her günü için vardiyalar ve molalar. Panel ve motor aynı kodu kullanır.

Plan (veri/genel.json içinde "vardiya_plani"):
  {"gunler": {"0": [{"ad": "Sabah", "bas": "08:00", "bit": "16:00", "molalar": [{"bas": "12:00", "bit": "12:30"}]}], ...}}
Gün numarası: 0 pazartesi … 6 pazar. Bitişi başlangıcından küçük vardiya ertesi güne taşar (ör. 22:00-06:00); o vardiya
başladığı günün planındadır.

Planlı süre = vardiyalar − molalar. Hiç vardiya tanımlanmamışsa plan "her an planlı" sayılır (kurulumdan sonra panel
ilk günden ölçsün diye).
"""
from __future__ import annotations

import datetime as dt

GUN_ADLARI = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]


def _saat(s: str) -> dt.time:
    h, _, m = str(s).partition(":")
    return dt.time(int(h) % 24, int(m or 0))


def bos_mu(plan: dict | None) -> bool:
    return not any((plan or {}).get("gunler", {}).get(str(g)) for g in range(7))


def _vardiya_araliklari(plan: dict, bas: dt.datetime, bit: dt.datetime):
    """[bas, bit) ile kesişen vardiyalar: (vardiya başı, vardiya sonu, ad, [(mola başı, mola sonu)])."""
    gun = (bas - dt.timedelta(days=1)).date()
    son = bit.date()
    while gun <= son:
        for v in (plan.get("gunler") or {}).get(str(gun.weekday())) or []:
            try:
                vb = dt.datetime.combine(gun, _saat(v["bas"]))
                vs = dt.datetime.combine(gun, _saat(v["bit"]))
            except (KeyError, ValueError):
                continue
            if vs <= vb:
                vs += dt.timedelta(days=1)
            if vs <= bas or vb >= bit:
                continue
            molalar = []
            for m in v.get("molalar") or []:
                try:
                    mb = dt.datetime.combine(gun, _saat(m["bas"]))
                    ms = dt.datetime.combine(gun, _saat(m["bit"]))
                except (KeyError, ValueError):
                    continue
                if mb < vb:  # gece vardiyasının gece yarısından sonraki molası
                    mb += dt.timedelta(days=1)
                    ms += dt.timedelta(days=1)
                if ms <= mb:
                    ms += dt.timedelta(days=1)
                molalar.append((max(mb, vb), min(ms, vs)))
            yield vb, vs, v.get("ad") or "", molalar
        gun += dt.timedelta(days=1)


def araliklar(plan: dict | None, bas: dt.datetime, bit: dt.datetime) -> list[tuple[dt.datetime, dt.datetime, str]]:
    """[bas, bit) içindeki planlı çalışma aralıkları (molalar çıkarılmış): [(başlangıç, bitiş, vardiya adı)].
    Plan boşsa bütün aralık planlıdır."""
    if bos_mu(plan):
        return [(bas, bit, "")] if bit > bas else []
    out = []
    for vb, vs, ad, molalar in _vardiya_araliklari(plan, bas, bit):
        parcalar = [(max(vb, bas), min(vs, bit))]
        for mb, ms in molalar:
            yeni = []
            for pb, ps in parcalar:
                if ms <= pb or mb >= ps:
                    yeni.append((pb, ps))
                    continue
                if mb > pb:
                    yeni.append((pb, mb))
                if ms < ps:
                    yeni.append((ms, ps))
            parcalar = yeni
        out += [(pb, ps, ad) for pb, ps in parcalar if ps > pb]
    out.sort()
    return out


def molada(plan: dict | None, an: dt.datetime) -> bool:
    if bos_mu(plan):
        return False
    for vb, vs, _, molalar in _vardiya_araliklari(plan, an, an + dt.timedelta(seconds=1)):
        if any(mb <= an < ms for mb, ms in molalar):
            return True
    return False


def icinde(plan: dict | None, an: dt.datetime) -> bool:
    """`an` planlı çalışma süresinde mi (vardiya içinde ve molada değil)."""
    return bool(araliklar(plan, an, an + dt.timedelta(seconds=1)))


def vardiyada(plan: dict | None, an: dt.datetime) -> bool:
    """`an` bir vardiyanın içinde mi (mola dahil)."""
    if bos_mu(plan):
        return True
    return any(True for _ in _vardiya_araliklari(plan, an, an + dt.timedelta(seconds=1)))


def vardiya_adi(plan: dict | None, an: dt.datetime) -> str:
    for _, _, ad, _ in _vardiya_araliklari(plan or {}, an, an + dt.timedelta(seconds=1)):
        return ad
    return ""


def planli_sn(plan: dict | None, bas: dt.datetime, bit: dt.datetime) -> float:
    return sum((b - a).total_seconds() for a, b, _ in araliklar(plan, bas, bit))
