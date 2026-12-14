# -*- coding: utf-8 -*-
"""P10 验收取证：本机离线 HTTP 和 Chrome，不运行 Notebook 单元格或写数据库。"""

import argparse
import base64
import csv
from datetime import datetime, timedelta, timezone
from functools import partial
import hashlib
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
from urllib.request import urlopen

import nbformat
from nbconvert import HTMLExporter
import websocket
from werkzeug.serving import make_server


ROOT = Path(__file__).resolve().parents[1]
CHROME = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
PAGES = {
    "01_总览": ("/", ["mapChart", "monthlyChart"]),
    "02_北京城市详情": ("/city?code=110000", ["seriesChart", "levelChart", "weatherChart"]),
    "03_污染与防控": ("/episodes", ["timelineChart", "peakChart", "episodeHoursChart", "responseChart"]),
    "04_污染特征聚类": ("/clusters", ["radarChart", "sizeChart", "cityChart", "hourChart"]),
    "05_区域对比": ("/region", ["balanceChart", "zoneChart", "structChart", "nsChart", "clusterChart"]),
}


class Chrome:
    def __init__(self, sock, output):
        self.sock, self.output = sock, output
        self.counter, self.events = 0, []
        for domain in ('Page', 'Runtime', 'Log', 'Network'):
            self.call(f'{domain}.enable')

    def call(self, method, **params):
        self.counter += 1
        self.sock.send(json.dumps({'id': self.counter, 'method': method, 'params': params}))
        while True:
            reply = json.loads(self.sock.recv())
            if reply.get('id') == self.counter:
                if 'error' in reply:
                    raise RuntimeError(f'{method}: {reply["error"]}')
                return reply['result']
            if 'method' in reply:
                self.events.append(reply)

    def js(self, expr):
        result = self.call('Runtime.evaluate', expression=expr, returnByValue=True, awaitPromise=True)
        if 'exceptionDetails' in result:
            raise RuntimeError(result['result'].get('description', result['exceptionDetails']))
        return result['result'].get('value')

    def wait(self, expression, description, timeout=20):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                if self.js(expression):
                    return
            except RuntimeError as exc:
                if not any(s in str(exc) for s in ('context', 'navigated')):
                    raise
            time.sleep(.15)
        raise AssertionError(f'等待超时：{description}')

    def resize(self, width, height, mobile=False):
        self.call('Emulation.setDeviceMetricsOverride', width=width, height=height,
                  deviceScaleFactor=1, mobile=mobile, screenWidth=width, screenHeight=height)
        self.call('Emulation.setTouchEmulationEnabled', enabled=mobile)

    def go(self, url):
        self.events.clear()
        outcome = self.call('Page.navigate', url=url)
        assert 'errorText' not in outcome, outcome
        self.wait(f'location.href === {json.dumps(url)} && document.readyState === "complete"', url)

    def select(self, ident, value):
        val = json.dumps(value)
        self.wait(f'[...document.getElementById("{ident}").options].some(o=>o.value==={val})', ident)
        self.js(f'{{const el=document.getElementById("{ident}"); el.value={val}; el.dispatchEvent(new Event("change",{{bubbles:true}}));}}')

    def click(self, selector):
        self.wait(f'!!document.querySelector({json.dumps(selector)})', selector)
        # Chrome points and clicks a visible control; tests use change events to set select values.
        pos = self.js(f'''(()=>{{const e=document.querySelector({json.dumps(selector)});
            e.scrollIntoView({{block:'center', behavior:'instant'}});
            const r=e.getBoundingClientRect(), x=r.x+r.width/2, y=r.y+r.height/2;
            if (!e.contains(document.elementFromPoint(x,y))) throw Error('控制项被遮挡：'+e.id);
            return {{x,y}}}})()''')
        self.call('Input.dispatchMouseEvent', type='mousePressed', button='left', clickCount=1, **pos)
        self.call('Input.dispatchMouseEvent', type='mouseReleased', button='left', clickCount=1, **pos)

    def charts(self, ids):
        self.wait(f'''{json.dumps(ids)}.every(id=>{{const dom=document.getElementById(id);
            const chart=window.echarts?.getInstanceByDom(dom);
            return dom.offsetWidth>0 && chart?.getOption()?.series?.length>0 && !!dom.querySelector('canvas,svg');}})''', ids)

    def capture(self, name, section=None):
        self.js('document.activeElement?.blur(); document.fonts.ready')
        if section:
            self.js(f'document.querySelector({json.dumps(section)}).scrollIntoView({{block:"start"}})')
        else:
            self.js('window.scrollTo(0,0)')
        # Leave time for ECharts' first animation and canvas paints after interactions.
        time.sleep(1.05)
        self.call('Input.dispatchMouseEvent', type='mouseMoved', x=1, y=1)
        result = self.call('Page.captureScreenshot', format='png', fromSurface=True)
        (self.output / (name + '.png')).write_bytes(base64.b64decode(result['data']))

    def page_errors(self):
        self.js('true')
        problems = []
        for event in self.events:
            data = event.get('params', {})
            if event['method'] == 'Runtime.exceptionThrown':
                detail = data['exceptionDetails']
                problems.append(detail.get('exception', {}).get('description', detail['text']))
            if event['method'] == 'Runtime.consoleAPICalled' and data['type'] == 'error':
                problems.append(str(data['args']))
            if event['method'] == 'Log.entryAdded' and data['entry']['level'] == 'error':
                if not data['entry'].get('url', '').endswith('/favicon.ico'):
                    problems.append(data['entry']['text'])
            if event['method'] == 'Network.responseReceived' and data['response']['status'] >= 400:
                problems.append(f'{data["response"]["status"]} {data["response"]["url"]}')
        return list(dict.fromkeys(p for p in problems if not p.endswith('/favicon.ico')))


def check_export(browser, url, temp):
    folder = temp / 'downloads'
    folder.mkdir()
    browser.call('Browser.setDownloadBehavior', behavior='allow', downloadPath=str(folder))
    browser.click('#btnExport')
    end = time.monotonic() + 15
    while time.monotonic() < end:
        files = list(folder.glob('*.csv'))
        if files:
            with files[0].open(encoding='utf-8-sig', newline='') as exported:
                rows = list(csv.DictReader(exported))
            assert len(rows) == 1545 and rows[0]['aqi'] in ('12.0', '12'), rows[:1]
            with urlopen(url + '/api/export/city/110000.csv', timeout=10) as res:
                assert 'attachment' in res.headers['Content-Disposition']
            return {'rows': len(rows), 'first': rows[0]}
        time.sleep(.15)
    raise AssertionError('浏览器未完成北京 CSV 下载')


def check_web(b, url, temp):
    result = {'desktop': {}, 'narrow': {}, 'assertions': {}}
    for width, height, mobile, group in ((1440, 1024, False, 'desktop'), (320, 900, True, 'narrow')):
        b.resize(width, height, mobile)
        for name, (path, charts) in PAGES.items():
            b.go(url + path)
            b.wait('document.querySelector("#statusText").textContent === "本地快照"', '离线状态栏')
            b.charts(charts)
            b.capture(f'{group}_{name}')
            if group == 'desktop':
                if path == '/':
                    b.wait('''!!document.querySelector('#rankTable a[href$="110000"]')''', '北京排名')
                    rank = b.js('''[...document.querySelector('#rankTable a[href$="110000"]').closest('tr').cells].map(e=>e.innerText)''')
                    assert rank[2] == '83' and rank[4].split() == ['2026-12-04', '23:00'], rank
                    b.wait('document.querySelector("#rankScroll").scrollTop > 0', '排名自动滚动', 6)
                    b.click('#rankToggle')
                    b.wait('document.querySelector("#rankToggle").textContent === "继续滚动"', '排名暂停')
                    paused = b.js('document.querySelector("#rankScroll").scrollTop')
                    time.sleep(2.15)
                    assert b.js('document.querySelector("#rankScroll").scrollTop') == paused
                    before = b.js('document.querySelector("#monthlyLink").href')
                    b.select('monthSource', '2023-10')
                    after = b.js('document.querySelector("#monthlyLink").href')
                    assert before != after and after.startswith('https://'), (before, after)
                    b.capture('desktop_06_全国月报来源', '#national')
                    b.click('#btnProv')
                    b.select('provinceSelect', '北京市')
                    b.wait('document.querySelector("#rankTable tbody").rows.length === 1 && document.querySelector("#rankTable tbody a").innerText === "北京"', '省份筛选')
                    result['assertions']['overview'] = {'beijing_rank': rank, 'rank_auto_scroll_and_pause': True,
                        'month_count': b.js('document.querySelector("#monthSource").options.length'),
                        'month_source_changed': True, 'province_filter': '北京市'}
                    assert result['assertions']['overview']['month_count'] == 70
                elif path.startswith('/city'):
                    b.click('#metricButtons [data-key="pm25"]')
                    b.wait('document.querySelector("#metricButtons .primary").dataset.key === "pm25"', '北京指标切换')
                    stations = b.js('[...document.querySelector("#stationTable tbody").rows].map(r=>[...r.cells].map(c=>c.textContent))')
                    assert {r[0]: r[-1] for r in stations} == {'1003A': '59.3', '1004A': '57.7'}, stations
                    b.capture('desktop_07_北京两站', '#stationTable')
                    result['assertions']['city'] = {'stations': stations, 'download': check_export(b, url, temp)}
                elif path == '/episodes':
                    b.click('#btn200')
                    b.wait('document.getElementById("cSeg").textContent === "37"', '>200 城市小时')
                    b.capture('desktop_08_大于200城市小时')
                    b.select('epiScope', 'station')
                    b.wait('document.getElementById("cSeg").textContent === "77"', '>200 站点小时')
                    b.capture('desktop_09_大于200站点小时')
                    b.select('cityFilter', '410100')
                    b.wait('document.getElementById("responseContent").hidden && document.getElementById("responseStatus").textContent.includes("暂无郑州")', '郑州无案例')
                    b.wait('document.getElementById("cSeg").textContent !== "77"', '郑州过程已更新')
                    b.capture('desktop_10_郑州无案例', '#response')
                    b.select('cityFilter', '110000')
                    b.wait('!document.getElementById("responseContent").hidden', '北京案例恢复')
                    b.wait('document.querySelector("#epiMeta").textContent.includes("当前") && [...document.querySelector("#epiTable tbody").rows].every(r=>r.cells[0].textContent==="北京" || r.cells.length===1)', '北京过程已更新')
                    windows = b.js('[...document.querySelector("#responseTable tbody").rows].map(r=>r.cells[2].textContent)')
                    assert windows == ['17.66', '72.88', '36.68'], windows
                    b.capture('desktop_11_北京预警时段对照', '#response')
                    result['assertions']['episodes'] = {'threshold': 200, 'city_segments': 37,
                        'station_segments': 77, 'zhengzhou_hidden_and_beijing_restored': True, 'beijing_pm25': windows}
                elif path == '/clusters':
                    assert '47,766' in b.js('document.querySelector("main").innerText')
                    result['assertions']['clusters'] = {'charts': len(charts), 'samples': 47766}
                elif path == '/region':
                    row = b.js('[...document.querySelector("#balanceTable tbody").rows].find(r=>r.cells[0].textContent==="东北").innerText')
                    assert row.split() == ['东北', '3', '4,632', '60.87', '60.87'], row
                    b.select('balanceDim', '南北')
                    b.select('balanceMetric', 'pm25')
                    b.wait('document.querySelector("#balanceTable tbody").rows.length === 2 && echarts.getInstanceByDom(document.getElementById("balanceChart")).getOption().yAxis[0].name.includes("PM₂.₅")', '南北 × PM2.5')
                    b.capture('desktop_12_南北PM25双权重')
                    result['assertions']['region'] = {'northeast': row.split(), 'switches': ['南北', 'PM₂.₅']}
            measurements = b.js('''({width:innerWidth,viewport:document.documentElement.clientWidth,
              content:document.documentElement.scrollWidth,
              tables:[...document.querySelectorAll('.table-scroll')].length})''')
            errors = b.page_errors()
            assert measurements['width'] == width and measurements['content'] <= measurements['viewport'], (name, measurements)
            assert not errors, (name, errors)
            result[group][name] = {'charts': len(charts), 'layout': measurements, 'browser_errors': errors}
            print(f'PASS {group} {name}, {len(charts)} charts', flush=True)
    return result


def check_notebooks(browser, temp, html_server):
    notebooks = sorted((ROOT / 'analysis/notebooks').glob('0[0-3]_*.ipynb'))
    notebooks.append(ROOT / 'analysis/输出结果补充/验收/J4_防控复现_已执行.ipynb')
    assert len(notebooks) == 5
    selected = ((8, 20), (12,), (11, 15), (4, 16), (11, 13))
    exporter = HTMLExporter(template_name='lab')
    exporter.exclude_input = True
    exporter.exclude_input_prompt = True
    exporter.exclude_output_prompt = True
    browser.resize(1440, 1100)
    evidence = []
    for index, (path, indices) in enumerate(zip(notebooks, selected)):
        raw = path.read_bytes()
        nb = nbformat.reads(raw.decode('utf-8-sig'), as_version=4)
        assert not [n for c in nb.cells for n in c.get('outputs', []) if n.output_type == 'error'], path
        for cell in indices:
            stored = nb.cells[cell]
            assert stored.execution_count is not None and stored.outputs, (path, cell)
            name = f'notebook_J{index}_cell{cell:02}'
            subset = nbformat.v4.new_notebook(metadata=nb.metadata, cells=[nbformat.v4.new_markdown_cell(
                f'## J{index}：{path.stem}\n保存输出 · 零基单元格 {cell} · 执行计数 {stored.execution_count} · 本轮未执行单元格'), stored])
            html, _ = exporter.from_notebook_node(subset)
            # Prevent optional notebook assets from making external requests.
            policy = "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:;\">"
            (temp / (name + '.html')).write_text(html.replace('<head>', '<head>' + policy, 1), encoding='utf-8')
            browser.go(f'http://127.0.0.1:{html_server.server_port}/{name}.html')
            browser.wait('!!document.querySelector(".jp-OutputArea-output") && [...document.images].every(i=>i.complete && i.naturalWidth>0)', name)
            browser.capture(name)
            evidence.append({'screenshot': name + '.png', 'source': path.relative_to(ROOT).as_posix(), 'sha256': hashlib.sha256(raw).hexdigest(),
                'cell_index': cell, 'execution_count': stored.execution_count, 'outputs': len(stored.outputs)})
        print(f'PASS notebook J{index} saved cell outputs {indices}', flush=True)
    return evidence


def check_performance(base):
    from perfcheck import ENDPOINTS
    rows = []
    rounds = 25
    for path, description in ENDPOINTS + [
        ('/api/episodes?threshold=200&limit=2000&scope=city', '城市 >200'),
        ('/api/episodes?threshold=200&limit=2000&scope=station', '站点 >200'),
    ]:
        times = []
        for _ in range(rounds + 1):
            start = time.perf_counter()
            with urlopen(base + path, timeout=8) as response:
                size = len(response.read())
                assert response.status == 200, path
            times.append((time.perf_counter() - start) * 1000)
        first, *samples = times
        rows.append({'path': path, 'description': description, 'first_ms': round(first, 1),
            'median_ms': round(statistics.median(samples), 1),
            'p95_ms': round(sorted(samples)[math.ceil(rounds * .95) - 1], 1),
            'max_ms': round(max(samples), 1), 'response_bytes': size, 'status': 200,
            'all_requests_under_5s': max(times) <= 5000})
    return {'backend': 'AQ_OFFLINE=1', 'host': '127.0.0.1', 'concurrency': 1,
        'rounds_after_first_request': rounds, 'rows': rows,
        'all_requests_under_5s': all(r['all_requests_under_5s'] for r in rows)}


def check_azkaban(browser):
    # Only query the course VM's existing history. Credentials and cookies stay in memory.
    import requests
    base = os.environ.get('AQ_AZKABAN_URL', 'http://master:8081').rstrip('/')
    user = os.environ.get('AQ_AZKABAN_USER')
    password = os.environ.get('AQ_AZKABAN_PASS')
    if not user or password is None:
        raise ValueError('Set AQ_AZKABAN_USER and AQ_AZKABAN_PASS before checking execution history.')
    sess = requests.Session()
    try:
        login = sess.post(base + '/?action=login', data={'username': user, 'password': password}, timeout=8)
        login.raise_for_status()
        endpoint = base + '/executor?ajax=fetchexecflow&execid=19'
        page = sess.get(endpoint, timeout=8)
        page.raise_for_status()
        live = page.json()
        frozen = json.loads((ROOT / 'analysis/input/official_monthly_20261211/azkaban_exec_19.json').read_text(encoding='utf-8-sig'))
        keys = ('execid', 'projectId', 'project', 'flow', 'status', 'startTime', 'endTime')
        fields = {k: live[k] for k in keys}
        assert fields == {k: frozen[k] for k in keys} and live['status'] == 'SUCCEEDED', fields
        jobs = [{k: n[k] for k in ('id', 'status')} for n in live['nodes']]
        assert jobs == [{'id': 'aq_official_monthly', 'status': 'SUCCEEDED'}], jobs
        browser.resize(1440, 950)
        for cookie in sess.cookies:
            if cookie.name in ('azkaban.browser.session.id', 'JSESSIONID'):
                assert browser.call('Network.setCookie', name=cookie.name, value=cookie.value,
                                    url=base, path=cookie.path)['success']
        browser.go(base + '/executor?execid=19')
        browser.wait('document.querySelector("#flowStatus")?.textContent.trim().toUpperCase()==="SUCCEEDED"', '执行 19 页面状态')
        assert browser.js('document.body.innerText.includes("aq_official_monthly")')
        browser.capture('azkaban_exec19_历史详情')
    finally:
        sess.close()
    return {'queried_at_cst': datetime.now(timezone(timedelta(hours=8))).isoformat(timespec='seconds'),
        'result': fields, 'job_nodes': jobs, 'frozen_fields_matched': list(keys),
        'screenshot': 'azkaban_exec19_历史详情.png', 'scope': '已存在的 Azkaban 执行历史；未执行作业或查询 Hive 表'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='全新截图归档目录，禁止覆盖既有证据')
    parser.add_argument('--chrome', type=Path, default=CHROME)
    parser.add_argument('--supplement', action='store_true', help='仅采集离线性能和课程 VM 已有的执行 19 历史')
    args = parser.parse_args()
    output = args.output.resolve()
    if ROOT not in output.parents or output.exists():
        parser.error('输出路径必须是工作区内尚不存在的目录')
    if not args.chrome.is_file():
        parser.error('找不到 Chrome')
    os.environ['AQ_OFFLINE'] = '1'
    sys.path.insert(0, str(ROOT / 'web'))
    from app import app

    with TemporaryDirectory(prefix='aq_p10_', ignore_cleanup_errors=True) as scratch:
        temp = Path(scratch).resolve()
        capture_dir = temp / 'evidence'
        capture_dir.mkdir()
        flask = make_server('127.0.0.1', 0, app, threaded=True)
        html = ThreadingHTTPServer(('127.0.0.1', 0), partial(SimpleHTTPRequestHandler, directory=temp))
        for server in (flask, html):
            threading.Thread(target=server.serve_forever, daemon=True).start()
        profile = temp / 'chrome-profile'
        proc = None
        try:
            with (temp / 'chrome.log').open('wb') as log:
                proc = subprocess.Popen([str(args.chrome), '--headless=new', '--no-first-run',
                    '--no-default-browser-check', '--disable-background-networking', '--disable-extensions',
                    '--remote-debugging-port=0', f'--user-data-dir={profile}', 'about:blank'],
                    stdout=log, stderr=log, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                port_file = profile / 'DevToolsActivePort'
                end = time.monotonic() + 20
                while not port_file.is_file():
                    if time.monotonic() > end or proc.poll() is not None:
                        raise RuntimeError('Chrome 无法启动：' + (temp / 'chrome.log').read_text(errors='replace')[-1600:])
                    time.sleep(.15)
                debug_url = 'http://127.0.0.1:' + port_file.read_text().splitlines()[0]
                with urlopen(debug_url + '/json/version', timeout=10) as res:
                    version = json.load(res)['Browser']
                with urlopen(debug_url + '/json/list', timeout=10) as res:
                    ws = next(t['webSocketDebuggerUrl'] for t in json.load(res) if t['type'] == 'page')
                sock = websocket.create_connection(ws, timeout=20, suppress_origin=True)
                try:
                    browser = Chrome(sock, capture_dir)
                    record = {'time_cst': datetime.now(timezone(timedelta(hours=8))).isoformat(timespec='seconds'),
                        'browser': version, 'data_backend': 'AQ_OFFLINE=1, 127.0.0.1 only'}
                    base = f'http://127.0.0.1:{flask.server_port}'
                    if args.supplement:
                        record['azkaban_history'] = check_azkaban(browser)
                        record['performance'] = check_performance(base)
                    else:
                        record['web'] = check_web(browser, base, temp)
                        record['notebooks'] = check_notebooks(browser, temp, html)
                finally:
                    if 'browser' in locals():
                        try:
                            browser.call('Browser.close')
                        except (OSError, websocket.WebSocketException):
                            pass
                    sock.close()
        finally:
            for server in (flask, html):
                server.shutdown()
                server.server_close()
            if proc is not None:
                try:
                    proc.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    proc.terminate()
                    proc.wait(timeout=10)
        record['local_test_servers_closed'] = True
        record['png_sha256'] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(capture_dir.glob('*.png'))}
        (capture_dir / '验收记录.json').write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        shutil.copytree(capture_dir, output)
        if args.supplement:
            print(f'P10_SUPPLEMENT=PASS azkaban_exec=19 http_paths={len(record["performance"]["rows"])}')
        else:
            print(f'P10_BROWSER=PASS desktop=5 narrow=5 notebooks=5 png={len(record["png_sha256"])}')


if __name__ == '__main__':
    main()
