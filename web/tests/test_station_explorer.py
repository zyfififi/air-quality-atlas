"""Read-only station API and contextual guide regression on the accepted export."""
import csv
import gzip
import os
import sys
import unittest
from collections import defaultdict
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import app
from data_service import INPUT


class StationExplorerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = defaultdict(lambda: defaultdict(list))
        with gzip.open(INPUT / 'csv' / 'ads_station_hour.csv.gz', 'rt', encoding='utf-8', newline='') as stream:
            for row in csv.DictReader(stream):
                cls.source[row['city_code']][row['station_code']].append(row)

    def setUp(self):
        env = patch.dict(os.environ, {'AQ_OFFLINE': '1', 'DEEPSEEK_API_KEY': ''})
        env.start()
        self.addCleanup(env.stop)
        self.client = app.test_client()

    def ask(self, question, **context):
        response = self.client.post('/api/assistant', json={'question': question, 'context': context})
        self.assertEqual(response.status_code, 200)
        return response.get_json()

    def test_all_station_points_match_frozen_csv(self):
        metrics = ('aqi', 'pm25', 'pm10', 'so2', 'no2', 'o3', 'co')
        points = nulls = 0
        self.assertEqual(len(self.source), 31)
        for code, originals in self.source.items():
            with self.subTest(city=code):
                response = self.client.get(f'/api/city/{code}/stations')
                self.assertEqual(response.status_code, 200)
                data = response.get_json()
                self.assertEqual((data['city_code'], data['source'], data['snapshot']),
                                 (code, 'file', 'vm8_aq_core_v2_20261211'))
                self.assertEqual((data['start'], data['end']), ('2026-11-03 00:00:00', '2026-12-04 23:00:00'))
                self.assertEqual([station['code'] for station in data['stations']], sorted(originals))
                self.assertEqual(len(data['stations']), 2)
                for station in data['stations']:
                    rows = sorted(originals[station['code']], key=lambda row: row['observation_time'])
                    self.assertEqual(station['name'], rows[0]['station_name'])
                    self.assertEqual(len(station['series']), len(rows))
                    self.assertEqual(len({p['t'] for p in station['series']}), len(rows))
                    for entry, raw in zip(station['series'], rows):
                        self.assertEqual(entry['t'], raw['observation_time'])
                        for metric in metrics:
                            self.assertEqual(entry[metric], float(raw[metric]) if raw[metric].strip() else None)
                            nulls += entry[metric] is None
                        points += 1
        self.assertEqual(points, 47616)
        self.assertEqual(nulls, 10233)

    def test_invalid_cities_and_unavailable_snapshot(self):
        for code in ('abc', '11000', '999999', '１１００００'):
            self.assertEqual(self.client.get(f'/api/city/{code}/stations').status_code, 404)
        with patch('app.station_detail', side_effect=FileNotFoundError):
            self.assertEqual(self.client.get('/api/city/110000/stations').status_code, 503)

    def test_station_context_uses_common_valid_hours_and_keeps_link_filters(self):
        first, last = '2026-11-09', '2026-11-13'
        data = self.source['110000']
        pairs = [{r['observation_time']: float(r['pm25']) for r in rows if r['pm25'] and
                  first <= r['observation_time'][:10] <= last} for _, rows in sorted(data.items())]
        common = sorted(pairs[0].keys() & pairs[1].keys())
        self.assertLess(len(common), 5 * 24)
        context = dict(page='city', city_code='110000', station='both', station_metric='pm25', station_from=first, station_to=last)
        reply = self.ask('帮我对比两站', **context)
        self.assertIn(f'{len(common)} 个同时有效的 PM₂.₅ 小时', reply['answer'])
        for points in pairs:
            value = f'{sum(points[t] for t in common) / len(common):.2f}'.rstrip('0').rstrip('.')
            self.assertIn(value + ' µg/m³', reply['answer'])
        self.assertEqual(parse_qs(urlsplit(reply['sources'][0]['url']).query),
                         {'code': ['110000'], 'station': ['both'], 'metric': ['pm25'], 'from': [first], 'to': [last]})
        self.assertIn('用两站的PM₂.₅都有记录的', reply['speech'])
        reply = self.ask('这个站平均是多少？', **{**context, 'station': '1003A'})
        self.assertIn('东四的 PM₂.₅ 样本均值', reply['answer'])
        self.assertIn('station=1003A', reply['sources'][0]['url'])

    def test_relative_dates_unknown_warning_and_regional_link(self):
        reply = self.ask('郑州今天平均 AQI 是多少？', page='city', city_code='410100')
        self.assertFalse(reply['grounded'])
        self.assertIn('不能回答今天', reply['answer'])
        reply = self.ask('深圳有预警案例吗？', page='episodes', city_code='110000')
        self.assertFalse(reply['grounded'])
        self.assertNotIn('72.88', reply['answer'])
        reply = self.ask('这张图哪个分组最高？', page='region', balance_dim='南北', balance_metric='pm25')
        self.assertIn('按南北分组的 PM₂.₅', reply['answer'])
        self.assertEqual(parse_qs(urlsplit(reply['sources'][0]['url']).query), {'group': ['南北'], 'metric': ['pm25']})
        self.assertFalse(self.ask('这张图今天哪个分组最高？', page='region', balance_dim='南北', balance_metric='pm25')['grounded'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
