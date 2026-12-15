"""Compose share cards from the same local web fonts and reviewed gallery stills.

Run with Python, Pillow, fontTools and Brotli from the site folder when updating the brand.
Only the composed JPEG ships. No fonts are downloaded.
The normal site build only needs the resulting staged JPEG.
"""
from io import BytesIO
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

root = Path(__file__).resolve().parents[1]
stills = root / 'public/stills'
def face(name, **axes):
    f = TTFont(root / 'node_modules/@fontsource-variable' / name)
    f = instantiateVariableFont(f, axes)
    f.flavor = None
    out = BytesIO()
    f.save(out)
    return out.getvalue()

sans = face('instrument-sans/files/instrument-sans-latin-wght-normal.woff2', wght=635)
italic = face('newsreader/files/newsreader-latin-standard-italic.woff2', wght=430, opsz=62)
ink, green = '#12231c', '#096046'
card = Image.new('RGB', (1200, 630), '#f8f7f2')
draw = ImageDraw.Draw(card)
wordmark = ImageFont.truetype(BytesIO(sans), 139)
subtitle = ImageFont.truetype(BytesIO(sans), 50)
emphasis = ImageFont.truetype(BytesIO(italic), 59)
name = 'Greenware'
x = round((card.width - wordmark.getlength(name) - 162) / 2)
logo = Image.open(root / 'public/identity/sprout.webp').convert('RGBA')
logo = logo.resize((148, 148), Image.Resampling.LANCZOS)
card.paste(logo, (x, 184), logo)
draw.text((x+162, 309), name, font=wordmark, anchor='ls', fill=ink)
line, end = 'Build 3D game assets in ', 'Python.'
x = (card.width - subtitle.getlength(line) - emphasis.getlength(end)) / 2
draw.text((x, 408), line, font=subtitle, anchor='ls', fill=ink)
draw.text((x+subtitle.getlength(line), 410), end, font=emphasis, anchor='ls', fill=green)
stills.mkdir(parents=True, exist_ok=True)
card.save(stills / 'greenware-social.jpg', quality=95, subsampling=0)
