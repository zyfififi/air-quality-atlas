"""Export the accepted analysis as a bounded, serverless portfolio showcase."""
import argparse
import json
import os
import re
from datetime import date, timedelta
from pathlib import Path
from shutil import copyfile


WEB = Path(__file__).resolve().parent
PAGES_ROOT = '/projects/air-quality/'
PAGES = ('/', '/city', '/episodes', '/clusters', '/region')
SAMPLE_DAYS = 3
ASSETS = {
    'css': ('app', 'assistant', 'atlas', 'chart-guide', 'field'),
    'img': ('atmosphere', 'brand', 'xiaoqing', 'xiaoqing-pet'),
    'js': ('assistant', 'chart-guide', 'common', 'desk-pet', 'echarts.min', 'field-guide', 'guide-voice',
           'page-city', 'page-clusters', 'page-episodes', 'page-index', 'page-region', 'page-report',
           'public-assistant', 'station-explorer'),
}


def public_files(output):
    if output.exists():
        raise FileExistsError(f'Choose a new output directory: {output}')
    # Do not load MySQL, third-party model credentials or configuration during export.
    os.environ['AQ_OFFLINE'] = '1'
    from app import app

    clean_keys = {'db_error', 'server_time', 'quality_flags'}

    def public(data):
        if isinstance(data, dict):
            return {k: public(v) for k, v in data.items() if k not in clean_keys}
        if isinstance(data, list):
            return [public(v) for v in data]
        return data

    def save(relative, content):
        path = output / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8', newline='\n')

    def snapshot(relative, data):
        save(f'snapshot/{relative}.json', json.dumps(public(data), ensure_ascii=False, separators=(',', ':'),
                                                     allow_nan=False) + '\n')

    def tail(series):
        last = date.fromisoformat(series[-1]['t'][:10])
        cutoff = (last - timedelta(days=SAMPLE_DAYS - 1)).isoformat()
        return [point for point in series if point['t'][:10] >= cutoff]

    app.config.update(PUBLIC_SHOWCASE=True)
    try:
        with app.test_client() as client:
            def read(route):
                response = client.get(route)
                if response.status_code != 200:
                    raise RuntimeError(f'{route}: {response.status_code}')
                return response

            def data(resource):
                return read('/api/' + resource).get_json()

            output.mkdir(parents=True, exist_ok=False)
            for route in PAGES:
                response = client.get(route, environ_overrides={'SCRIPT_NAME': PAGES_ROOT.rstrip('/')})
                if response.status_code != 200:
                    raise RuntimeError(f'{route}: {response.status_code}')
                html = response.get_data(as_text=True)
                if f'data-atlas-root="{PAGES_ROOT}"' not in html:
                    raise RuntimeError(f'{route} has no deployment prefix')
                save(Path(route.lstrip('/')) / 'index.html', '\n'.join(line.rstrip() for line in html.splitlines()) + '\n')

            for name in ('meta', 'overview', 'provinces', 'regions', 'clusters', 'report'):
                entry = data(name)
                if name == 'meta':
                    if entry['source'] != 'file':
                        raise RuntimeError('Expected the accepted file snapshot')
                    entry = {key: entry[key] for key in ('source', 'batch_id', 'cities', 'stations', 'recent', 'history', 'model')}
                snapshot(name, entry)
            for scope in ('city', 'station'):
                for threshold in (100, 200):
                    events = data(f'episodes?scope={scope}&threshold={threshold}&limit=2000')
                    if len(events['items']) != events['total']:
                        raise RuntimeError(f'Truncated process list for {scope} {threshold}')
                    snapshot(f'episodes/{scope}-{threshold}', events)

            cities = data('overview')['cities']
            for city in cities:
                code = city['code']
                if not re.fullmatch(r'[0-9]{6}', code):
                    raise ValueError('Invalid city code in the accepted data')
                detail = data('city/' + code)
                valid = [p['aqi'] for p in detail['series'] if p['aqi'] is not None]
                detail['aqi_summary'] = {'valid': len(valid), 'mean': sum(valid) / len(valid) if valid else None,
                                         'max': max(valid, default=None), 'over100': sum(n > 100 for n in valid)}
                snapshot('city/' + code, {**detail, 'series': tail(detail['series'])})
                detail = data(f'city/{code}/stations')
                stations = [{**s, 'series': tail(s['series'])} for s in detail['stations']]
                snapshot(f'city/{code}/stations', {**detail, 'stations': stations,
                         'start': min(s['series'][0]['t'] for s in stations), 'end': max(s['series'][-1]['t'] for s in stations)})
    finally:
        app.config.update(PUBLIC_SHOWCASE=False)

    for kind, names in ASSETS.items():
        folder = output / 'static' / kind
        folder.mkdir(parents=True)
        for name in names:
            file = f'{name}.{kind if kind != "img" else "svg"}'
            copyfile(WEB / 'static' / kind / file, folder / file)
    folder = output / 'static' / 'licenses'
    (folder / 'licenses').mkdir(parents=True)
    for name in ('echarts-LICENSE.txt', 'echarts-NOTICE.txt'):
        copyfile(WEB / 'licenses' / name, folder / name)
    copyfile(WEB / 'licenses' / 'LICENSE-d3', folder / 'licenses' / 'LICENSE-d3')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='A new directory to be served under /projects/air-quality/')
    target = parser.parse_args().output.resolve()
    public_files(target)
    outputs = [p for p in target.rglob('*') if p.is_file()]
    print(f'PAGES_EXPORT=OK; {len(outputs)} files; {sum(p.stat().st_size for p in outputs):,} bytes')
