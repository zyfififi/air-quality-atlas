"""Reconcile hourly episodes and describe a documented local response window."""
import json
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

CASE_FILE = Path(__file__).resolve().parents[1] / 'data/reference/policies/beijing_orange_202611.json'
WEATHER = {'wind_speed_10m': 'wind_ms', 'relative_humidity_2m': 'humidity_pct',
           'precipitation': 'precip_mm'}


def describe(frame):
    result = {'hours': len(frame), 'cities': int(frame.city_code.nunique())}
    for column, key in {'aqi': 'aqi', 'pm25': 'pm25', **WEATHER}.items():
        values = frame[column].dropna()
        result[f'{key}_n'] = len(values)
        result[f'{key}_mean'] = round(float(values.mean()), 2) if len(values) else None
    return result


def describe_episodes(city, episodes, table_dir, fig_dir):
    valid = city.loc[city.aqi.notna()].copy()
    frame = episodes.loc[episodes.statistical_scope.eq('recent_city_hour')].copy()
    frame[['episode_start', 'episode_end']] = frame[['episode_start', 'episode_end']].apply(pd.to_datetime)
    metrics, summary, hours, by_city = [], [], [], []
    keys = ['city_code', 'observation_time']
    assert not valid.duplicated(keys).any()
    for threshold in (100, 200):
        selected = frame.loc[frame.aqi_threshold.eq(threshold)]
        inside = valid.loc[valid.aqi.gt(threshold)].copy()
        expanded = pd.MultiIndex.from_tuples(
            [(row.city_code, ts) for row in selected.itertuples()
             for ts in pd.date_range(row.episode_start, row.episode_end, freq='h')], names=keys)
        expected = inside.set_index(keys).index
        assert expanded.is_unique and len(expanded) == len(expected) == selected.observed_hours.sum()
        assert not len(expanded.difference(expected))
        summary.append({'threshold': threshold, 'episodes': len(selected), 'hours': len(inside),
                        'cities': int(inside.city_code.nunique()), 'valid_aqi_hours': len(valid)})
        for label, part in [('inside', inside), ('outside', valid.loc[valid.aqi.le(threshold)])]:
            metrics.append({'threshold': threshold, 'group': label, **describe(part)})
        hour_counts = inside.groupby(inside.observation_time.dt.hour).size()
        denominators = valid.groupby(valid.observation_time.dt.hour).size()
        for h in range(24):
            hours.append({'threshold': threshold, 'hour': h, 'hours': int(hour_counts.get(h, 0)),
                          'valid_aqi_hours': int(denominators.get(h, 0))})
        for code, part in inside.groupby('city_code'):
            by_city.append({'threshold': threshold, 'code': code, 'city': part.city_name.iloc[0],
                            'region': part['区域'].iloc[0], 'hours': len(part),
                            'valid_aqi_hours': int(valid.city_code.eq(code).sum()),
                            'episodes': int(selected.city_code.eq(code).sum())})
    for name, data in [('过程汇总', summary), ('过程气象对比', metrics), ('过程时段分布', hours), ('过程城市分布', by_city)]:
        pd.DataFrame(data).to_csv(table_dir / f'J4_{name}.csv', index=False, encoding='utf-8-sig')

    fig, axes = plt.subplots(1, 2, figsize=(12, 4))
    for key, title, ax in [('wind_ms_mean', '平均风速（m/s）', axes[0]),
                           ('humidity_pct_mean', '平均相对湿度（%）', axes[1])]:
        for offset, group, label in [(-.17, 'outside', '阈值外'), (.17, 'inside', '阈值内')]:
            ax.bar([offset, 1 + offset], [r[key] for r in metrics if r['group'] == group], .32, label=label)
        ax.set(xticks=[0, 1], xticklabels=['AQI > 100', 'AQI > 200'], ylabel=title)
        ax.legend(frameon=False)
    fig.suptitle('城市小时过程与气象：两个阈值分别统计')
    fig.tight_layout()
    fig.savefig(fig_dir / 'J4_分阈值污染过程与气象.png')
    plt.show()
    return {'summary': summary, 'weather': metrics, 'by_hour': hours, 'by_city': by_city}


def describe_response(city, table_dir, fig_dir):
    case = json.loads(CASE_FILE.read_text(encoding='utf-8'))
    start, end = map(pd.Timestamp, (case['start'], case['end_exclusive']))
    duration = end - start
    bj = city.loc[city.city_code.eq(case['city_code'])].set_index('observation_time').sort_index()
    assert bj.index.is_unique
    span = pd.date_range(start - duration, end + duration, freq='h', inclusive='left')
    series = bj.reindex(span)
    assert span.min() >= bj.index.min() and span.max() <= bj.index.max()
    records = []
    for label, left, right in [('预警前', start - duration, start), ('预警期间', start, end),
                               ('解除后', end, end + duration)]:
        part = bj.loc[(bj.index >= left) & (bj.index < right)]
        expected = int((right - left) / pd.Timedelta(hours=1))
        stats = describe(part)
        stats.pop('cities')
        assert stats['pm25_n'] >= .8 * expected, f'{label}: insufficient PM2.5 coverage'
        records.append({'phase': label, 'start': str(left), 'end_exclusive': str(right),
                        'expected_hours': expected, **stats,
                        'aqi_over100_hours': int(part.aqi.gt(100).sum()),
                        'aqi_over200_hours': int(part.aqi.gt(200).sum()),
                        'precip_mm_sum': round(float(part.precipitation.sum()), 2)
                        if stats['precip_mm_n'] else None})
    pd.DataFrame(records).to_csv(table_dir / 'J4_北京预警三窗口对比.csv', index=False, encoding='utf-8-sig')
    clean = series[['pm25', *WEATHER]].rename(columns=WEATHER).rename_axis('time')
    clean.to_csv(table_dir / 'J4_北京预警逐小时.csv', encoding='utf-8-sig')
    fig, axes = plt.subplots(2, 1, figsize=(11, 6), sharex=True)
    axes[0].plot(series.index, series.pm25, color='#245f83')
    axes[0].set_ylabel('PM2.5（μg/m³）')
    axes[0].set_title('北京城市小时样本与橙色预警窗口（本地时间）')
    axes[1].plot(series.index, series.wind_speed_10m, color='#247e70')
    axes[1].set_ylabel('风速（m/s）')
    for ax in axes:
        ax.axvspan(start, end, color='#ec9c37', alpha=.22, label='预警窗口')
        ax.legend(frameon=False)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(fig_dir / 'J4_北京预警窗口.png')
    plt.show()
    series_rows = clean.reset_index().assign(time=lambda f: f.time.astype(str))
    return {**case, 'windows': records, 'hourly': json.loads(series_rows.round(2).to_json(orient='records'))}


def response_report(city, episodes, fig_dir, table_dir):
    result = {'episodes': describe_episodes(city, episodes, table_dir, fig_dir),
              'response': describe_response(city, table_dir, fig_dir)}
    (table_dir.parent / 'J4_防控分析.json').write_text(
        json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    return pd.DataFrame(result['episodes']['summary']), pd.DataFrame(result['response']['windows'])
