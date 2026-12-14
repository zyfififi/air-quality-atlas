"""Freeze official monthly reports and extract the national PM2.5 observation."""
import csv
import hashlib
import io
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin
from urllib.request import urlopen

from pypdf import PdfReader

BASE = 'https://www.mee.gov.cn/hjzl/dqhj/cskqzlzkyb/'
ROOT = Path(__file__).resolve().parents[1] / 'analysis/input/official_monthly_20261211'
END = '2026-10'
# These reports have missing or corrupt PDF text layers. Values were read
# from PDF page 3, first section (339 cities), and checked visually.
VISUAL = {'2025-12': '44.6', '2026-01': '45.2', '2026-02': '39.3',
          '2026-03': '36.7', '2026-04': '24.0', '2026-05': '19.1',
          '2026-06': '16.8', '2026-07': '13.9', '2026-09': '19.0', '2026-10': '23.4'}
FIELDS = ('month', 'city_count', 'pm25_ug_m3', 'standard_period', 'published_on',
          'source_url', 'pdf_url', 'pdf_page', 'pdf_sha256')


class Links(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.items = []
        self.href = None
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            self.href = dict(attrs).get('href')
            self.text = ''

    def handle_data(self, data):
        if self.href:
            self.text += data

    def handle_endtag(self, tag):
        if tag == 'a' and self.href:
            self.items.append((self.href, self.text))
            self.href = None


def fetch(url):
    for attempt in range(3):
        try:
            with urlopen(url, timeout=18) as response:
                return response.read()
        except OSError:
            if attempt == 2:
                raise


def extract(month, article):
    if article.endswith('.pdf'):
        pdf_url = article
    else:
        links = Links(fetch(article).decode('utf-8-sig')).items
        pdf_url, = {urljoin(article, href) for href, _ in links if href.lower().endswith('.pdf')}
    path = ROOT / 'sources' / (month + '.pdf')
    raw = path.read_bytes() if path.is_file() else fetch(pdf_url)
    if not path.exists():
        path.write_bytes(raw)
    pdf = PdfReader(io.BytesIO(raw))
    _, mon = (int(s) for s in month.split('-'))
    for i, page in enumerate(pdf.pages[:5], 1):
        text = re.sub(r'\s+', '', unicodedata.normalize('NFKC', page.extract_text()))
        match = re.search(r'全国(\d{3})个地级及以上城市.*?PM2\.5(?:月)?平均浓度[为是]([\d.]+)[μµ]g/m3', text)
        if month in VISUAL:
            if i != 3:
                continue
            cities, value = '339', VISUAL[month]
        elif match and re.search(fr'(?<![\d—–至-])0?{mon}月[，,]?', text[:match.start()]):
            cities, value = match.groups()
        else:
            continue
        stamp = re.search(r'/t(20\d{6})_', article) or re.search(r'/[PW]0(20\d{6})', article)
        if not stamp:
            raise ValueError(f'No publication date: {article}')
        day = stamp[1]
        return dict(zip(FIELDS, (month, cities, value, 'GB3095_2026' if month >= '2026-01' else 'GB3095_2012',
            f'{day[:4]}-{day[4:6]}-{day[6:]}', article, pdf_url, i, hashlib.sha256(raw).hexdigest())))
    raise ValueError(f'Cannot identify national PM2.5: {month} {pdf_url}')


def main():
    (ROOT / 'sources').mkdir(parents=True, exist_ok=True)
    articles = {}
    for i in range(5):
        index = BASE + ('index.shtml' if not i else f'index_{i}.shtml')
        for href, title in Links(fetch(index).decode('utf-8-sig')).items:
            match = re.search(r'(20\d{2})\s*年\s*(\d{1,2})\s*月\s*全国城市空气质量', title)
            if match:
                month = f'{match[1]}-{int(match[2]):02d}'
                if '2021-01' <= month <= END:
                    articles[month] = urljoin(index, href)
    months = [f'{y}-{m:02d}' for y in range(2021, 2027) for m in range(1, 13) if f'{y}-{m:02d}' <= END]
    if sorted(articles) != months:
        raise ValueError(f'Missing months: {sorted(set(months) - articles.keys())}')
    records = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = {m: pool.submit(extract, m, articles[m]) for m in months}
        for m in months:
            try:
                records.append(jobs[m].result())
            except Exception as error:
                print(f'{m}: {error}', flush=True)
    if len(records) != len(months):
        raise SystemExit(f'Extraction incomplete: {len(records)}/{len(months)}')
    with (ROOT / 'official_pm25_monthly.tsv').open('w', encoding='utf-8', newline='') as stream:
        out = csv.DictWriter(stream, FIELDS, delimiter='\t', lineterminator='\n')
        out.writeheader()
        out.writerows(records)
    print(f'OFFICIAL_MONTHLY_SOURCE=PASS rows={len(records)} {months[0]}..{months[-1]}')


if __name__ == '__main__':
    main()
