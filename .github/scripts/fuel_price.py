#!/usr/bin/env python3
"""Official fuel price for the split-shopping "brain" (20.12.2026, Avi: real data from reliable sources).
Downloads the Ministry of Energy monthly fuel-price notice (gov.il PDF) for this month (else last month),
reads the maximum price of a litre of 95 petrol at a self-service station, and writes it to <site>/fuel.json.
On any failure it leaves the fuel.json that is already in the site (the last known official price).
Usage: python3 fuel_price.py <site_dir>   (needs: pip install pypdf)"""
import datetime, io, json, os, re, sys, urllib.request

MONTHS = 'january february march april may june july august september october november december'.split()


def urls(today):
    for back in (0, 1):
        y, m = today.year, today.month - back
        if m < 1:
            y, m = y - 1, 12
        name = f'fuel-{MONTHS[m - 1]}-{y}'
        for f in (name, f'fuel_{MONTHS[m - 1]}{y}'):
            yield datetime.date(y, m, 1), f'https://www.gov.il/BlobFolder/news/{name}/he/{f}.pdf'


def price_in(text):
    """The litre price of 95 petrol, self service: the first X.XX between 5 and 12 after 'יעלה על' (also reversed RTL text)."""
    t = re.sub(r'\s+', ' ', text)
    for key in ('יעלה על', 'לע הלעי'):
        for m in re.finditer(key, t):
            for n in re.findall(r'\d{1,2}\.\d{1,2}', t[max(0, m.start() - 60):m.end() + 60]):
                for v in (n, n[::-1]):
                    try:
                        f = float(v)
                    except ValueError:
                        continue
                    if 5 <= f <= 12:
                        return f
    return None


def main(site):
    from pypdf import PdfReader
    for date, url in urls(datetime.date.today()):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'SmartCart site publish (fuel price)'})
            data = urllib.request.urlopen(req, timeout=30).read()
            text = '\n'.join(p.extract_text() or '' for p in PdfReader(io.BytesIO(data)).pages)
        except Exception as e:  # noqa: BLE001 - try the next month / keep the old file
            print('no', url, e)
            continue
        p = price_in(text)
        if p:
            out = {'p95': p, 'date': date.isoformat(), 'src': url,
                   'note': 'המחיר המרבי לליטר בנזין 95 בשירות עצמי, כולל מע"מ, משרד האנרגיה'}
            json.dump(out, open(os.path.join(site, 'fuel.json'), 'w', encoding='utf-8'), ensure_ascii=False)
            print('fuel', out)
            return 0
        print('price not found in', url)
    print('::warning::official fuel price not updated, keeping', open(os.path.join(site, 'fuel.json'), encoding='utf-8').read())
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else 'site'))
