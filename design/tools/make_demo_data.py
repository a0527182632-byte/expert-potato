#!/usr/bin/env python3
"""Writes a small DEMO price set (4 chains, 10 everyday products, made-up prices) for local screenshots
and tests only. It is never published: real prices come from the daily price server.
Usage: python3 design/tools/make_demo_data.py <out_dir>   -> <out_dir>/data/index.json, city-5.json, split files"""
import json, os, random, subprocess, sys
out = os.path.join(sys.argv[1] if len(sys.argv) > 1 else '/tmp/sc-demo', 'data')
os.makedirs(out, exist_ok=True)
random.seed(3)
chains = [('7290027600007', 'שופרסל'), ('7290058140886', 'רמי לוי'), ('7290696200003', 'ויקטורי'), ('7290700100008', 'יוחננוף')]
prods = [('7290004131074', 'חלב 3% שומן 1 ליטר', 'תנובה', '1 ליטר', 6.9), ('7290000068114', 'לחם אחיד פרוס', "אנג'ל", "750 גר'", 8.5),
         ('7290000060125', 'ביצים L תריסר', '', '12 יח', 13.9), ('7290000176000', 'במבה 80 גרם', 'אסם', "80 גר'", 4.9),
         ('7290011498481', 'גבינה לבנה 5%', 'תנובה', "250 גר'", 5.6), ('7290016334166', "קוטג' 5%", 'תנובה', "250 גר'", 5.9),
         ('7290000555007', 'פסטה ספגטי', 'אסם', "500 גר'", 6.4), ('7290002331124', 'שמן קנולה', 'עץ הזית', '1 ליטר', 11.9),
         ('7290000066318', 'עגבניות שרי', '', "500 גר'", 9.9), ('7290000042435', 'אורז פרסי', 'סוגת', '1 ק"ג', 10.5)]
prices = []
for k, p in enumerate(prods):
    row = []
    for ci in range(4):
        row.append(None if (ci == 3 and k == 8) else [round(p[4] * random.uniform(.88, 1.15), 1), None, None, 1])
    prices.append(row)
prices[3][1] = [4.9, None, None, 1, 3, 12.0, None, 0]   # a "3 for 12" deal at Rami Levy
city = {'v': 1, 'generated_at': '2026-12-10T08:00:00', 'city': 'ירושלים',
        'chains': [{'id': i, 'name': n, 'kosher_focus': 0, 'online': 0, 'website': None,
                    'stores': [['1', n + ' מרכז', 'רחוב הרצל 10']], 'ref': ['1', n + ' מרכז', 'רחוב הרצל 10'],
                    'date': '2026-12-07' if i == chains[3][0] else '2026-12-10'} for i, n in chains],  # one old price file
        'products': [[b, n, m, u, 0, None, None] for b, n, m, u, _ in prods], 'prices': prices}
json.dump(city, open(os.path.join(out, 'city-5.json'), 'w', encoding='utf-8'), ensure_ascii=False)
json.dump({'v': 1, 'generated_at': '2026-12-10T08:00:00', 'cities': [{'city': 'ירושלים', 'file': 'city-5.json',
          'chains': [n for _, n in chains], 'branches': 4, 'products': len(prods)}], 'branches': 0},
          open(os.path.join(out, 'index.json'), 'w', encoding='utf-8'), ensure_ascii=False)
split = os.path.join(os.path.dirname(__file__), '..', '..', '.github', 'scripts', 'split_prices.py')
subprocess.run([sys.executable, split, out], check=True, stdout=subprocess.DEVNULL)
print('demo data ->', out)
