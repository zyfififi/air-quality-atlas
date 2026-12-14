"""Check the tracked static showcase without connecting to the VM or API."""
import json
import re
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[1] / 'demo' / 'projects' / 'air-quality'
PREFIX = '/projects/air-quality/'
PAGES = ('', 'city', 'episodes', 'clusters', 'region')


class PageLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = set()
        self.root = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'body':
            self.root = attrs.get('data-atlas-root')
        for name in ('href', 'src'):
            url = urlsplit(attrs.get(name) or '')
            if not (url.scheme or url.netloc) and url.path.startswith(PREFIX):
                self.paths.add(url.path[len(PREFIX):])


def check(ok, context):
    if not ok:
        raise ValueError(context)


def payload(name):
    return json.loads((ROOT / 'snapshot' / (name + '.json')).read_text(encoding='utf-8'))


def check_hours(series, name):
    times = [row['t'] for row in series]
    check(0 < len(times) <= 72 and times == sorted(set(times)), 'invalid sample: ' + name)
    check((date.fromisoformat(times[-1][:10]) - date.fromisoformat(times[0][:10])).days <= 2,
          'more than three days: ' + name)


def main():
    for page in PAGES:
        markup = (ROOT / page / 'index.html').read_text(encoding='utf-8')
        parser = PageLinks()
        parser.feed(markup)
        check(parser.root == PREFIX, 'incorrect base path: ' + page)
        check('本地问答 · 无需 API Key' not in markup, 'removed assistant copy: ' + page)
        for path in parser.paths:
            target = ROOT / path
            check((target / 'index.html' if not path or path.endswith('/') else target).is_file(),
                  'missing local link: ' + path)

    meta = payload('meta')
    cities = [city['code'] for city in payload('overview')['cities']]
    check(len(set(cities)) == len(cities) == meta['cities'] == 31, 'city count')
    stations = 0
    for city in cities:
        check(re.fullmatch(r'[0-9]{6}', city), 'invalid city code')
        detail = payload('city/' + city)
        check_hours(detail['series'], city)
        check(detail['aqi_summary']['valid'] >= sum(row['aqi'] is not None for row in detail['series']),
              'batch and sample count: ' + city)
        detail = payload('city/' + city + '/stations')
        check(len(detail['stations']) == 2, 'station count: ' + city)
        for station in detail['stations']:
            check_hours(station['series'], city + ' station')
            stations += 1
    check(stations == meta['stations'] == 62, 'station count')

    for scope in ('city', 'station'):
        for threshold in (100, 200):
            data = payload(f'episodes/{scope}-{threshold}')
            check(data['total'] == len(data['items']) and all(
                item['threshold'] == threshold and item['peak'] > threshold and
                bool(item['station']) == (scope == 'station') for item in data['items']
            ), f'episodes: {scope} {threshold}')
    clusters = payload('clusters')
    check(len(clusters['centers']) == 4 and sum(c['samples'] for c in clusters['centers']) == 47766,
          'clustering totals')
    check(len(payload('regions')['zone4']) == 4, 'region totals')
    payload('provinces')
    report = payload('report')
    months = [row['month'] for row in report['monthly']]
    check(months == [f'{2021 + i // 12}-{1 + i % 12:02d}' for i in range(70)], 'monthly coverage')
    print('DEMO=PASS pages=5 cities=31 stations=62 episode_groups=4 months=70')


if __name__ == '__main__':
    main()
