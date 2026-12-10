"""kurulum/durus-kamera.ico dosyasını çizer (depoda ikili çizim tutulmasın diye): koyu zemin üstünde üç lambalı ışık
kulesi (kırmızı, sarı, yeşil). Panelin renkleriyle aynıdır (--zemin #0e1014, --vurgu #f5b301, --yesil #2fbf71,
--kirmizi #e5484d).

  python kurulum/simge.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

S = 1024  # büyük çizilip küçültülür: kenarlar yumuşak olsun

img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle((32, 32, S - 32, S - 32), radius=224, fill=(14, 16, 20))
# kule gövdesi ve ayağı
d.rounded_rectangle((352, 110, 672, 800), radius=90, fill=(38, 43, 51))
d.rectangle((488, 800, 536, 900), fill=(86, 93, 105))
d.rounded_rectangle((392, 890, 632, 930), radius=20, fill=(86, 93, 105))
# lambalar: yukarıdan aşağı kırmızı, sarı (yanık, hafif hale), yeşil
for cy, renk in ((235, (229, 72, 77)), (455, (245, 179, 1)), (675, (47, 191, 113))):
    d.ellipse((422, cy - 90, 602, cy + 90), fill=renk)
d.ellipse((462, 405, 522, 440), fill=(255, 225, 140))  # sarının parıltısı

out = Path(__file__).with_name("durus-kamera.ico")
img.resize((256, 256), Image.LANCZOS).save(out, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print(out)
