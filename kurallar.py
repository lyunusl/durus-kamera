"""Katalog (durumlar, lamba rolleri, varsayılanlar) panelde ve AugeLab Studio'daki motorda aynıdır:
motor/durus_motor/katalog.py. Bu modül motoru içe aktarılabilir yapar (sys.path) ve kataloğu yükler.

Panel modeli yüklemez (model yalnızca AugeLab Studio'nun içinde açılır)."""
import sys
from pathlib import Path

_motor = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "motor"
if str(_motor) not in sys.path:
    sys.path.insert(0, str(_motor))

from durus_motor.katalog import *  # noqa: E402,F401,F403
from durus_motor.katalog import DURUMLAR, LAMBA_ROLLERI, VARSAYILAN  # noqa: E402,F401
