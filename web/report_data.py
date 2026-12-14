"""Read the frozen Hive monthly result and the published J4 report outputs."""
import csv
import json
from functools import lru_cache

from data_service import PROJ

OUT = PROJ / 'analysis' / '输出结果补充'
MONTHLY = PROJ / 'analysis' / 'input' / 'official_monthly_20261211' / 'dws_official_pm25_monthly.tsv'


@lru_cache(maxsize=1)
def report_data():
    with MONTHLY.open(encoding='utf-8', newline='') as stream:
        monthly = [{'month': month, 'cities': int(cities), 'pm25': float(pm25), 'standard': standard,
                    'yoy': float(yoy) if status == 'comparable_report_fields' else None, 'url': url}
                   for month, cities, pm25, standard, _, yoy, _, status, url in csv.reader(stream, delimiter='\t')]
    with (OUT / '表格' / 'J4_城市等权与小时池化.csv').open(encoding='utf-8-sig', newline='') as stream:
        balanced = [{'dimension': r['分组维度'], 'group': r['分组'], 'metric': r['指标'],
                     'cities': int(r['纳入城市数']), 'hours': int(r['纳入城市有效小时数']),
                     'pooled': float(r['同批城市池化均值']), 'balanced': float(r['城市等权均值'])}
                    for r in csv.DictReader(stream)]
    report = json.loads((OUT / 'J4_防控分析.json').read_text(encoding='utf-8'))
    return {'monthly': monthly, 'balanced': balanced, **report}
