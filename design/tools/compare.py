#!/usr/bin/env python3
"""Makes comparison.png (before on the right, after on the left, Hebrew labels) for one screen folder.
Usage: python3 design/tools/compare.py design/screenshots/<screen> [scale]"""
import glob, os, sys
from PIL import Image, ImageDraw, ImageFont
d = sys.argv[1]; scale = float(sys.argv[2]) if len(sys.argv) > 2 else 1.0
A, B = Image.open(os.path.join(d, 'before.png')), Image.open(os.path.join(d, 'after.png'))
if scale != 1:
    A = A.resize((int(A.width * scale), int(A.height * scale))); B = B.resize((int(B.width * scale), int(B.height * scale)))
fonts = glob.glob('/usr/share/fonts/**/DejaVuSans-Bold.ttf', recursive=True)
f = ImageFont.truetype(fonts[0], 44) if fonts else None
g, top = 40, 110
im = Image.new('RGB', (A.width + B.width + g * 3, max(A.height, B.height) + top + g), '#e9eeeb'); dr = ImageDraw.Draw(im)
im.paste(B, (g, top)); im.paste(A, (g * 2 + B.width, top))
dr.text((g + B.width // 2, 42), 'אחרי', fill='#078B5A', font=f, anchor='mm')
dr.text((g * 2 + B.width + A.width // 2, 42), 'לפני', fill='#687771', font=f, anchor='mm')
sf = ImageFont.truetype(fonts[0].replace('-Bold', ''), 22) if fonts else None
dr.text((im.width // 2, 90), 'נתוני בדיקה (לא מחירים אמיתיים) · אותו גודל מסך ואותם נתונים בשני הצילומים', fill='#687771', font=sf, anchor='mm')
im.save(os.path.join(d, 'comparison.png'), optimize=True); print('wrote', os.path.join(d, 'comparison.png'))
