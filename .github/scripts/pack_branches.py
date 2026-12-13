#!/usr/bin/env python3
"""Packs the per-branch price files for the site, so the app can show the prices of the branch the user picked (SC-01).

The price server writes one file per branch (data/branches/<chain>-<store>.json, see
server/smartcart_parser/webexport.py). All of them together are about 290 MB, which would take the site
over the GitHub Pages limit of 1 GB, so the site gets them gzipped (about 50 MB):

  data/b/<name>.json.gz   one branch's own file, unchanged, gzipped (the app unpacks it itself)
  data/b/index.json       {"generated_at", "k": {"<chain>|<store>": "<name>"}}  which branches have a file

Only branches whose town has a city file are packed: the app offers a branch only in its city's comparison.
Usage: pack_branches.py <site data folder>   (does nothing when the data has no branch files)
"""
import gzip, json, os, sys

root = sys.argv[1] if len(sys.argv) > 1 else '_site/data'
src = os.path.join(root, 'branches')
idx_path = os.path.join(src, 'index.json')
if not os.path.exists(idx_path):
    print('no branch files in the data, nothing to pack')
    sys.exit(0)
idx = json.load(open(idx_path, encoding='utf-8'))
cols = idx.get('cols') or ['chain', 'chain_name', 'store', 'name', 'address', 'city', 'city_file', 'file', 'products', 'date']
C = {c: i for i, c in enumerate(cols)}
out = os.path.join(root, 'b')
os.makedirs(out, exist_ok=True)
keys, size, skipped = {}, 0, 0
for row in idx['branches']:
    fname = row[C['file']]
    if not row[C['city_file']] or not fname:
        continue
    path = os.path.join(src, fname)
    if not os.path.exists(path):
        skipped += 1
        continue
    raw = open(path, 'rb').read()
    p = json.loads(raw)['p']  # check: a real branch file
    assert isinstance(p, dict), fname
    name = fname[:-5]
    gz = gzip.compress(raw, 9, mtime=0)
    with open(os.path.join(out, name + '.json.gz'), 'wb') as fh:
        fh.write(gz)
    size += len(gz)
    keys['%s|%s' % (row[C['chain']], row[C['store']])] = name
with open(os.path.join(out, 'index.json'), 'w', encoding='utf-8') as fh:
    json.dump({'v': 1, 'generated_at': idx.get('generated_at'), 'k': keys}, fh, ensure_ascii=False, separators=(',', ':'))
print('packed %d branch files, %.1f MB gzipped%s' % (len(keys), size / 1e6, ', %d listed but missing' % skipped if skipped else ''))
