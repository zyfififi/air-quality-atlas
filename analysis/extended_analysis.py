"""Local report analysis over frozen VM8 and independent monthly Hive exports."""
import csv
import hashlib
from decimal import Decimal
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

PROJECT = Path(__file__).resolve().parents[1]
MONTHLY = PROJECT / 'analysis/input/official_monthly_20261211'
FIELDS = ['month', 'city_count', 'pm25_ug_m3', 'standard_period', 'prior_year_pm25_ug_m3',
          'yoy_ug_m3', 'yoy_pct', 'yoy_status', 'source_url']


def monthly_data():
    with (MONTHLY / 'official_pm25_monthly.tsv').open(encoding='utf-8', newline='') as stream:
        rows = list(csv.DictReader(stream, delimiter='\t'))
    months = pd.period_range('2021-01', '2026-10', freq='M').astype(str).tolist()
    assert [r['month'] for r in rows] == months, 'Missing, unordered or duplicated months'
    source = {r['month']: r for r in rows}
    for month, r in source.items():
        assert hashlib.sha256((MONTHLY / 'sources' / f'{month}.pdf').read_bytes()).hexdigest() == r['pdf_sha256'], month
    output = pd.read_csv(MONTHLY / 'dws_official_pm25_monthly.tsv', sep='\t', names=FIELDS,
                         keep_default_na=False, dtype=str, na_filter=False)
    assert output['month'].tolist() == months
    for r in output.to_dict('records'):
        month = r['month']
        s = source[month]
        base = source.get(str(int(month[:4]) - 1) + month[4:])
        assert all(r[k] == s[k] for k in ('city_count', 'standard_period', 'source_url')), month
        assert Decimal(r['pm25_ug_m3']) == Decimal(s['pm25_ug_m3']), month
        same = base and s['standard_period'] == base['standard_period']
        expected = 'comparable_report_fields' if same else 'different_reporting_standard' if base else 'no_prior_year'
        assert r['yoy_status'] == expected, month
        if base:
            assert Decimal(r['prior_year_pm25_ug_m3']) == Decimal(base['pm25_ug_m3']), month
        else:
            assert r['prior_year_pm25_ug_m3'] == r'\N', month
        if same:
            delta = Decimal(s['pm25_ug_m3']) - Decimal(base['pm25_ug_m3'])
            assert Decimal(r['yoy_ug_m3']) == delta, month
            assert abs(Decimal(r['yoy_pct']) - 100 * delta / Decimal(base['pm25_ug_m3'])) <= Decimal('0.001'), month
        else:
            assert r['yoy_ug_m3'] == r['yoy_pct'] == r'\N', month
    return output.replace(r'\N', '').assign(pm25_ug_m3=lambda d: d.pm25_ug_m3.astype(float))


def official_monthly(fig_dir, table_dir):
    data = monthly_data()
    data.to_csv(table_dir / 'J4_官方全国PM25月度趋势.csv', index=False, encoding='utf-8-sig')
    data['year'] = data.month.str[:4]
    data['month_no'] = data.month.str[5:].astype(int)
    same = (data.loc[data.month_no.le(10)].groupby(['year', 'standard_period'])['pm25_ug_m3']
            .agg(months='count', mean_of_monthly_values='mean').reset_index())
    same.to_csv(table_dir / 'J4_官方全国PM25同月段比较.csv', index=False, encoding='utf-8-sig', float_format='%.2f')
    fig, ax = plt.subplots(figsize=(11, 4.5))
    for period, part in data.groupby('standard_period', sort=False):
        dates = pd.to_datetime(part.month)
        ax.plot(dates, part.pm25_ug_m3, 'o-', markersize=3, label=period.replace('_', '—'))
    ax.set(title='全国339个地级及以上城市 PM2.5 月报发布值', ylabel='PM2.5（μg/m³）', xlabel='观测月份')
    ax.set_xticks(pd.date_range('2021-01', '2026-01', freq='YS'), labels=[str(y) for y in range(2021, 2027)])
    ax.legend(frameon=False, title='月报声明的评价标准')
    fig.savefig(fig_dir / 'J4_官方全国PM25月度趋势.png', bbox_inches='tight')
    plt.show()
    return same.round(2)


def city_balanced(city, fig_dir, table_dir):
    dims = ['区域', '南北', '城市群']
    start, stop = pd.Timestamp('2026-10-01'), pd.Timestamp('2026-12-05')
    window = city.loc[city.observation_time.between(start, stop, inclusive='left')].copy()
    assert window.city_code.nunique() == 31 and not window.duplicated(['city_code', 'observation_time']).any()
    expected_hours = int((stop - start) / pd.Timedelta(hours=1))
    minimum = (expected_hours * 80 + 99) // 100
    cells, records = [], []
    for metric in ('aqi', 'pm25'):
        percity = window.groupby(['city_code', 'city_name', *dims])[metric].agg(['count', 'mean']).reset_index()
        percity = percity.rename(columns={'count': '有效小时', 'mean': '城市小时均值'})
        percity['指标'] = metric
        percity['应有小时'] = expected_hours
        percity['覆盖率'] = percity['有效小时'] / expected_hours
        percity['纳入等权'] = percity['有效小时'].ge(minimum)
        cells.append(percity)
        for dim in dims:
            for group, g in percity.groupby(dim):
                eligible = g.loc[g['纳入等权']]
                pooled = window.loc[window[dim].eq(group), metric]
                assert pooled.count() == g['有效小时'].sum()
                records.append({'分组维度': dim, '分组': group, '指标': metric,
                                '样本城市数': len(g), '纳入城市数': len(eligible),
                                '有效小时数': int(pooled.count()), '纳入城市有效小时数': int(eligible['有效小时'].sum()),
                                '小时池化均值': pooled.mean(),
                                '同批城市池化均值': window.loc[window.city_code.isin(eligible.city_code), metric].mean(),
                                '城市等权均值': eligible['城市小时均值'].mean()})
    data = pd.DataFrame(records)
    keys = ['分组维度', '指标']
    data['等权减池化'] = data['城市等权均值'] - data['小时池化均值']
    for metric, rank in [('小时池化均值', '池化排名'), ('城市等权均值', '等权排名')]:
        data[rank] = data.groupby(keys)[metric].rank(ascending=False, method='min').astype('Int64')
    data['排序改变'] = data['池化排名'].ne(data['等权排名'])
    data.to_csv(table_dir / 'J4_城市等权与小时池化.csv', index=False, encoding='utf-8-sig')
    pd.concat(cells).to_csv(table_dir / 'J4_城市等权覆盖核对.csv', index=False, encoding='utf-8-sig')
    shown = data.loc[data['分组维度'].eq('区域') & data['指标'].eq('aqi')].set_index('分组')
    ax = shown[['小时池化均值', '城市等权均值']].plot.bar(figsize=(9, 4.5), rot=0,
        color=['#336B87', '#D19357'], title='31城样本：四大区域AQI的两种平均方式')
    ax.set_ylabel('AQI 均值')
    ax.get_figure().savefig(fig_dir / 'J4_城市等权区域AQI.png', bbox_inches='tight')
    plt.show()
    return data.round(3)


def historical_snapshot(hist, fig_dir, table_dir):
    window = hist.loc[hist.observation_time.dt.month.isin([10, 11])].copy()
    window['年份'] = window.observation_time.dt.year
    result = (window.groupby(['年份', 'standard_period']).agg(
        快照数=('aqi', 'size'), AQI有效数=('aqi', 'count'), PM25有效数=('pm25', 'count'),
        城市数=('city_code', 'nunique'), AQI均值=('aqi', 'mean'),
        AQI中位数=('aqi', 'median'), PM25均值=('pm25', 'mean')).reset_index())
    result.round(2).to_csv(table_dir / 'J4_历史同期年度.csv', index=False, encoding='utf-8-sig')
    fig, ax = plt.subplots(figsize=(9, 4.8))
    for _, group in result.groupby('standard_period', sort=False):
        ax.plot(group['年份'], group['AQI均值'], 'o-', color='#336B87',
                label='均值' if len(group) > 1 else '新版均值（独立点）')
        ax.plot(group['年份'], group['AQI中位数'], 's--', color='#D19357',
                label='中位数' if len(group) > 1 else '新版中位数（独立点）')
    ax.set(title='各年10—11月隔日23时AQI快照', ylabel='发布 AQI', xlabel='观测年份')
    ax.legend(frameon=False)
    fig.savefig(fig_dir / 'J4_历史同期年际对比.png', bbox_inches='tight')
    plt.show()
    return result.round(2)
