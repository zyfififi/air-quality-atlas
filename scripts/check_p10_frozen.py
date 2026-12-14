# -*- coding: utf-8 -*-
"""P10：用 Flask 测试客户端从冻结产物取数，再以独立读取和计算复核。"""
import argparse
import csv
import gzip
import hashlib
import json
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from math import isclose
from pathlib import Path
from tempfile import TemporaryDirectory
from subprocess import run

ROOT = Path(__file__).resolve().parents[1]
VM8 = ROOT / 'analysis/input/vm8_aq_core_v2_20261211'
MONTH = ROOT / 'analysis/input/official_monthly_20261211'
FORMAL = ROOT / 'data_finally'
SUP = ROOT / 'analysis/输出结果补充/表格'
MODEL = ROOT / 'analysis/输出结果/模型_v1'
WEB = ROOT / 'web'
ONE_HOUR = timedelta(hours=1)


def rows(path):
    stream = gzip.open(path, 'rt', encoding='utf-8-sig', newline='') if path.suffix == '.gz' else path.open(encoding='utf-8-sig', newline='')
    with stream:
        return list(csv.DictReader(stream, delimiter='\t' if path.suffix == '.tsv' else ','))


def vm8(table):
    return rows(VM8 / f'csv/{table}.csv.gz')


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def hash_file(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def require(condition, label):
    if not condition:
        raise ValueError(label)


def rounded_mean(values, digits):
    values = [Decimal(x) for x in values if x != '']
    return float((sum(values) / len(values)).quantize(Decimal(10) ** -digits, rounding=ROUND_HALF_UP)) if values else None


def get(client, path):
    resp = client.get(path)
    require(resp.status_code == 200, path)
    return resp.get_json()


def main(smoke=False):
    os.environ['AQ_OFFLINE'] = '1'
    sys.path.insert(0, str(WEB))
    from app import app

    client = app.test_client()
    hashes = [line.split(maxsplit=1) for line in (VM8 / 'SHA256SUMS').read_text().splitlines() if line.strip()]
    require(len(hashes) == 16 and all(hash_file(VM8 / p) == sha for sha, p in hashes), 'VM8 SHA-256')
    print('VM8_INPUT_SHA256=PASS 16/16')

    api = {p: get(client, p) for p in ('/api/meta', '/api/overview', '/api/provinces', '/api/city/110000',
                                      '/api/clusters', '/api/regions', '/api/report')}
    require(all(d.get('source') == 'file' for p, d in api.items() if p != '/api/report'), '强制离线后端')
    sources = {r['source_file_id']: r for r in rows(FORMAL / 'source_files.csv')}
    dim_sources = {r['source_file_id']: r for r in vm8('dim_source_file')}
    formal_city = rows(FORMAL / 'air_city_recent_hour.csv')
    city_all = vm8('ads_city_hour')
    station_all = vm8('ads_station_hour')
    city_key = {(r['city_code'], r['observation_time']): r for r in city_all}

    def city_source(hit):
        number, file_id = int(hit['source_record_number']), hit['source_file_id']
        original = formal_city[number - 1]
        require(all(hit[k] == original[k] for k in ('city_code', 'observation_time', 'source_file_id', 'source_column_number'))
                and all(Decimal(hit[k]) == Decimal(original[k]) for k in ('aqi', 'pm25')), f'正式 CSV 记录 {number}')
        source = sources[file_id]
        require(source['source_url'] == dim_sources[file_id]['source_url'] and
                source['sha256_original'] == dim_sources[file_id]['sha256_original'], f'来源维表 {file_id}')
        return f"record={number} file={file_id} col={original['source_column_number']} retained={source['original_retained']} url={source['source_url']}"

    ov = next(r for r in api['/api/overview']['cities'] if r['code'] == '110000')
    latest = next(r for r in vm8('ads_city_latest') if r['city_code'] == '110000')
    detail = city_key[('110000', ov['time'])]
    bj = [r for r in city_all if r['city_code'] == '110000']
    require(latest == detail and ov['time'] == max(r['observation_time'] for r in bj if r['aqi']) and
            ov['aqi'] == float(detail['aqi']) == 83 and ov['time'] == '2026-12-04 23:00:00', '总览最新 AQI')
    print(f"总览 北京 AQI={ov['aqi']} time={ov['time']} {city_source(detail)}")

    city = api['/api/city/110000']
    first = city['series'][0]
    evidence = city_key[('110000', first['t'])]
    require((first['t'], first['aqi'], first['pm25']) == ('2026-10-01 00:00:00', 12, 3) and
            (first['aqi'], first['pm25']) == (float(evidence['aqi']), float(evidence['pm25'])), '北京首小时')
    export = client.get('/api/export/city/110000.csv')
    exported = list(csv.DictReader(export.data.decode('utf-8-sig').splitlines()))
    require(export.status_code == 200 and export.data.startswith(b'\xef\xbb\xbf') and len(exported) == len(city['series']) == len(bj) == 1545 and
            (exported[0]['obs_time'], float(exported[0]['aqi']), float(exported[0]['pm25'])) == (first['t'], 12, 3), '城市导出')
    print(f"城市 北京 AQI=12 PM2.5=3 time={first['t']} export_rows={len(exported)} {city_source(evidence)}")

    stations = defaultdict(list)
    for r in station_all:
        if r['city_code'] == '110000':
            stations[r['station_code']].append(r)
    for row in city['stations']:
        sample = stations[row['code']]
        valid = [r['aqi'] for r in sample if r['aqi']]
        require((row['rows'], row['aqi']) == (len(sample), rounded_mean(valid, 1)), f'站点 {row["code"]}')
        print(f"两站对照 {row['code']} {row['name']} rows={len(sample)} valid={len(valid)} mean={row['aqi']}")
    require({r['code'] for r in city['stations']} == set(stations) and len(stations) == 2, '北京两个站')

    dws = vm8('dws_pollution_episode')
    expected_counts = {('city', 100): (337, 3198), ('city', 200): (37, 218),
                       ('station', 100): (940, 7667), ('station', 200): (77, 384)}
    for scope, facts, id_field in (('city', city_all, 'city_code'), ('station', station_all, 'station_code')):
        for threshold in (100, 200):
            path = f'/api/episodes?threshold={threshold}&limit=2000&scope={scope}'
            data = api[path] = get(client, path)
            indexes = defaultdict(list)
            for r in facts:
                if r['aqi'] and Decimal(r['aqi']) > threshold:
                    indexes[r[id_field]].append((datetime.fromisoformat(r['observation_time']), float(r['aqi'])))
            by_run = set()
            for entity, hours in indexes.items():
                start = end = None
                for when, aqi in sorted(hours):
                    if end is None or when - end != ONE_HOUR:
                        if end is not None:
                            by_run.add((entity, start, end, count, peak))
                        start, count, peak = when, 0, aqi
                    end, count, peak = when, count + 1, max(peak, aqi)
                by_run.add((entity, start, end, count, peak))
            frozen = [r for r in dws if r['statistical_scope'] == f'recent_{scope}_hour' and int(r['aqi_threshold']) == threshold]
            from_dws = {(r[id_field], datetime.fromisoformat(r['episode_start']), datetime.fromisoformat(r['episode_end']),
                         int(r['observed_hours']), float(r['aqi_peak'])) for r in frozen}
            from_items = {(r['code'] if scope == 'city' else r['station'], datetime.fromisoformat(r['start']),
                           datetime.fromisoformat(r['end']), r['hours'], r['peak']) for r in data['items']}
            counts = (len(by_run), sum(r[3] for r in by_run))
            require(by_run == from_dws == from_items and len(frozen) == len(data['items']) == data['total'] == counts[0] and
                    counts == expected_counts[(scope, threshold)] and data['source'] == 'file', f'过程 {scope}/{threshold}')
            print(f'污染过程 {scope} AQI>{threshold} segments={counts[0]} hours={counts[1]}')
    episode = next(r for r in dws if r['statistical_scope'] == 'recent_city_hour' and r['aqi_threshold'] == '200'
                   and r['city_code'] == '140100' and r['episode_start'] == '2026-11-01 05:00:00')
    for side in ('start', 'end'):
        hit = city_key[(episode['city_code'], episode[f'episode_{side}'])]
        require(hit['source_record_number'] == episode[f'{side}_source_record_number'], f'过程端点 {side}')
        print(f"太原 AQI>200 {side} {hit['observation_time']} AQI={hit['aqi']} {city_source(hit)}")

    clusters = api['/api/clusters']
    labels = rows(MODEL / '聚类标签_城市小时.csv.gz')
    metrics = read_json(MODEL / '模型指标.json')
    counts = Counter(int(r['cluster_id']) for r in labels)
    centers = {int(r['']): r for r in rows(MODEL / '簇中心_原尺度.csv')}
    require(len(labels) == metrics['n_model_rows'] == 47766 and
            {r['model_version'] for r in labels} == {metrics['model_version']} == {clusters['model']['model_version']} and
            {(r['city_code'], r['observation_time']) for r in labels} ==
            {(r['city_code'], r['observation_time']) for r in city_all if all(r[k] for k in metrics['features'])}, '聚类标签与样本键')
    for r in clusters['centers']:
        ident = r['cluster_id']
        require(r['samples'] == counts[ident] == int(centers[ident]['样本数']) and r['name'] == centers[ident]['簇名称'] and
                r['o3'] == float(centers[ident]['o3']), f'聚类中心 {ident}')
        print(f"聚类 {ident} {r['name']} samples={r['samples']} O3={r['o3']}")

    report = api['/api/report']
    mapping = read_json(ROOT / 'config/region_mapping.json')['provinces']
    north_east = [r for r in city_all if r['aqi'] and mapping[r['province_name']]['zone4'] == '东北']
    by_city = defaultdict(list)
    for r in north_east:
        by_city[r['city_code']].append(float(r['aqi']))
    pooled = sum(float(r['aqi']) for r in north_east) / len(north_east)
    equal = sum(sum(v) / len(v) for v in by_city.values()) / len(by_city)
    group = next(r for r in report['balanced'] if (r['dimension'], r['group'], r['metric']) == ('区域', '东北', 'aqi'))
    published = next(r for r in rows(SUP / 'J4_城市等权与小时池化.csv') if (r['分组维度'], r['分组'], r['指标']) == ('区域', '东北', 'aqi'))
    zone = next(r for r in api['/api/regions']['zone4'] if r['group'] == '东北')
    require(all(len(v) >= 1248 for v in by_city.values()) and len(by_city) == group['cities'] == int(published['纳入城市数']) == 3 and
            len(north_east) == group['hours'] == int(published['纳入城市有效小时数']) == 4632 and
            all(isclose(a, b) for a, b in ((equal, group['balanced']), (pooled, group['pooled']),
                                          (equal, float(published['城市等权均值'])), (pooled, float(published['同批城市池化均值'])))) and
            zone['aqi'] == round(pooled, 2), '东北分组等权')
    print(f"东北 AQI city_hours={sorted((k, len(v)) for k,v in by_city.items())} pooled={pooled:.2f} equal={equal:.2f}")

    monthly = rows(MONTH / 'official_pm25_monthly.tsv')
    monthly_source = {r['month']: r for r in monthly}
    with (MONTH / 'dws_official_pm25_monthly.tsv').open(encoding='utf-8', newline='') as stream:
        monthly_dws = {r[0]: r for r in csv.reader(stream, delimiter='\t')}
    month_api = {r['month']: r for r in report['monthly']}
    require(len(monthly) == len(monthly_source) == len(monthly_dws) == len(month_api) == 70 and month_api.keys() == monthly_dws.keys() == monthly_source.keys(), '全国月报键')
    require(all((float(r['pm25_ug_m3']), int(r['city_count']), r['standard_period'], r['source_url']) ==
                (float(monthly_dws[m][2]), int(monthly_dws[m][1]), monthly_dws[m][3], monthly_dws[m][8]) ==
                (month_api[m]['pm25'], month_api[m]['cities'], month_api[m]['standard'], month_api[m]['url'])
                for m, r in monthly_source.items()), '全国月报 API/DWS/输入逐月一致')
    statuses = Counter(r[7] for r in monthly_dws.values())
    require(statuses == {'comparable_report_fields': 48, 'no_prior_year': 12, 'different_reporting_standard': 10}, '月报同比状态')
    exec19 = ROOT / 'analysis/input/official_monthly_20261211/azkaban_exec_19.log'
    require(re.search(re.escape(hash_file(MONTH / 'dws_official_pm25_monthly.tsv')), exec19.read_text(encoding='utf-8')), '月度 DWS 导出与日志 SHA-256')
    for m, pm25, page, standard in (('2023-10', 28, 2, 'GB3095_2012'), ('2026-02', 39.3, 3, 'GB3095_2026')):
        rec = monthly_source[m]
        require((month_api[m]['pm25'], int(rec['pdf_page']), rec['standard_period'], month_api[m]['cities']) ==
                (pm25, page, standard, 339) and hash_file(MONTH / f'sources/{m}.pdf') == rec['pdf_sha256'], f'月报原件 {m}')
        print(f"全国月报 {m} PM2.5={pm25} cities=339 standard={standard} pdf_page={page} pdf_sha={rec['pdf_sha256']} yoy={month_api[m]['yoy']}")
    require((float(monthly_source['2022-10']['pm25_ug_m3']), float(monthly_dws['2023-10'][5]), month_api['2023-10']['yoy'],
             month_api['2026-02']['yoy']) == (27, 1, 1, None), '月报同比差值与跨标准留空')

    case = report['response']
    policy = read_json(ROOT / 'data/reference/policies/beijing_orange_202611.json')
    require(all(case[k] == policy[k] for k in ('city_code', 'start', 'end_exclusive', 'timezone', 'sources')) and
            len(case['windows']) == 3 and case['windows'][1]['start'] == policy['start'] and
            case['windows'][1]['end_exclusive'] == policy['end_exclusive'], '预警来源索引与窗口')
    hourly = rows(SUP / 'J4_北京预警逐小时.csv')
    require(len(hourly) == len(case['hourly']) == 288, '预警逐小时记录数')
    for a, b in zip(hourly, case['hourly']):
        ads = city_key[('110000', b['time'])]
        require(a['time'] == b['time'] and all((float(a[k]) if a[k] else None) == b[k] == (float(ads[v]) if ads[v] else None)
                 for k, v in (('pm25', 'pm25'), ('wind_ms', 'wind_speed_10m'), ('humidity_pct', 'relative_humidity_2m'),
                              ('precip_mm', 'precipitation'))), f"预警小时 {b['time']}")
    for api_window, frozen, pm25 in zip(case['windows'], rows(SUP / 'J4_北京预警三窗口对比.csv'), (17.66, 72.88, 36.68), strict=True):
        start, end = api_window['start'], api_window['end_exclusive']
        window = [r for r in hourly if start <= r['time'] < end]
        require([datetime.fromisoformat(r['time']) for r in window] == [datetime.fromisoformat(start) + ONE_HOUR * i for i in range(96)] and
                datetime.fromisoformat(end) - datetime.fromisoformat(start) == ONE_HOUR * 96 and
                rounded_mean([r['pm25'] for r in window], 2) == api_window['pm25_mean'] == float(frozen['pm25_mean']) == pm25 and
                sum(bool(r['pm25']) for r in window) == api_window['pm25_n'] == int(frozen['pm25_n']) == 96 and
                all(api_window[k] == frozen[k] for k in ('phase', 'start', 'end_exclusive')), '预警 96 小时窗口复算')
        print(f"北京预警 {api_window['phase']} {start}~{end} PM2.5={pm25} n=96")

    if smoke:
        with TemporaryDirectory(prefix='aq-p10-smoke-') as tmp:
            fixture = Path(tmp) / 'api.json'
            fixture.write_text(json.dumps({**api, 'default': {}}, ensure_ascii=False), encoding='utf-8')
            js = WEB / 'static/js'
            for page in ('index', 'city', 'episodes', 'clusters', 'region'):
                run(['node', str(WEB / 'tests/smoke.js'), page, str(fixture), str(js / f'page-{page}.js'),
                     str(js / 'common.js'), str(js / 'page-report.js')], check=True)
    print(f'P10_FROZEN=PASS smoke={"5/5" if smoke else "not_run"}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--smoke', action='store_true', help='基于本次接口响应执行五页 JS 冒烟，需要 Node')
    main(parser.parse_args().smoke)
