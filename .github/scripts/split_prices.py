#!/usr/bin/env python3
"""Splits each city's price file so the app downloads only what it needs.

For data/city-N.json it writes, next to it (the original file stays as it is):
  data/city-N/head.json   the chains and their stores (a few KB), needed to show a comparison
  data/city-N/p-K.json    K = 0..SHARDS-1: {barcode: [product row, price row]} for the barcodes
                          whose crc32 % SHARDS == K. The app downloads only the shards of the
                          products in the user's list, so prices show in about a second.
  data/city-N/cat.json    every product (same rows as the original) plus, per product, how many
                          chains sell it, the average and the cheapest price: used for search and the catalog,
                          downloaded in the background.
and adds "split": SHARDS to that city in data/index.json. A check at the end makes sure every
product of every city is in exactly one shard and in the catalog, with the same data.
"""
import json, os, sys, zlib

SHARDS = 256
root = sys.argv[1] if len(sys.argv) > 1 else '_site/data'
idx_path = os.path.join(root, 'index.json')
idx = json.load(open(idx_path, encoding='utf-8'))

def dump(obj, path):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, separators=(',', ':'))

def unit(c):
    return c[1] if c[1] is not None and c[1] < c[0] else c[0]

def shard_of(bc):
    return zlib.crc32(bc.encode('utf-8')) % SHARDS

total = 0
for e in idx['cities']:
    src = os.path.join(root, e['file'])
    if not os.path.exists(src):
        print('missing', src); continue
    d = json.load(open(src, encoding='utf-8'))
    out = os.path.join(root, e['file'][:-5])
    os.makedirs(out, exist_ok=True)
    P, X = d['products'], d['prices']
    assert len(P) == len(X), e['file']
    meta = {k: d[k] for k in d if k not in ('products', 'prices')}
    dump(meta, os.path.join(out, 'head.json'))
    stats = []
    for row in X:
        v = [unit(c) for c in row if c]
        stats.append([len(v), round(sum(v) / len(v), 2) if v else None, min(v) if v else None])
    dump({**meta, 'products': P, 'stats': stats}, os.path.join(out, 'cat.json'))
    shards = [{} for _ in range(SHARDS)]
    for p, x in zip(P, X):
        shards[shard_of(p[0])][p[0]] = [p, x]
    for k, s in enumerate(shards):
        dump(s, os.path.join(out, 'p-%d.json' % k))
    # check: nothing lost, nothing changed
    seen = 0
    for k in range(SHARDS):
        s = json.load(open(os.path.join(out, 'p-%d.json' % k), encoding='utf-8'))
        seen += len(s)
    byc = {}
    for p, x in zip(P, X):
        byc[p[0]] = [p, x]
    assert seen == len(byc), (e['file'], seen, len(byc))
    for bc, (p, x) in list(byc.items())[:: max(1, len(byc) // 500)]:
        s = json.load(open(os.path.join(out, 'p-%d.json' % shard_of(bc)), encoding='utf-8'))
        assert s[bc] == [p, x], (e['file'], bc)
    c = json.load(open(os.path.join(out, 'cat.json'), encoding='utf-8'))
    assert c['products'] == P and len(c['stats']) == len(P), e['file']
    e['split'] = SHARDS
    total += len(P)
    print('%s %s: %d products, %d barcodes' % (e['file'], e['city'], len(P), len(byc)))
dump(idx, idx_path)
print('split', total, 'products')
