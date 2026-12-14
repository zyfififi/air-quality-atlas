"""Station drill-down from the accepted VM8 export. Never connects or writes."""
import csv
import gzip
from functools import lru_cache

from data_service import INPUT


METRICS = ('aqi', 'pm25', 'pm10', 'so2', 'no2', 'o3', 'co')
SNAPSHOT = 'vm8_aq_core_v2_20261211'


@lru_cache(maxsize=1)
def _station_index():
    cities = {}
    with gzip.open(INPUT / 'csv' / 'ads_station_hour.csv.gz', 'rt', encoding='utf-8', newline='') as stream:
        for row in csv.DictReader(stream):
            code = row['city_code']
            station_code = row['station_code']
            city = cities.setdefault(code, {})
            station = city.setdefault(station_code, {'code': station_code, 'name': row['station_name'], 'series': []})
            station['series'].append({'t': row['observation_time'], **{
                metric: float(row[metric]) if row[metric].strip() else None for metric in METRICS
            }})
    for city in cities.values():
        for station in city.values():
            station['series'].sort(key=lambda point: point['t'])
    return cities


def station_detail(code):
    if len(code) != 6 or not code.isascii() or not code.isdecimal():
        return None
    city = _station_index().get(code)
    if not city:
        return None
    stations = [city[key] for key in sorted(city)]
    return {
        'city_code': code, 'source': 'file', 'snapshot': SNAPSHOT,
        'start': min(s['series'][0]['t'] for s in stations),
        'end': max(s['series'][-1]['t'] for s in stations),
        'stations': stations,
    }
