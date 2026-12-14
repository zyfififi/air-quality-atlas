# -*- coding: utf-8 -*-
"""空气质量多维分析与污染防控可视化 —— Flask 后端。

页面只做展示，数据来自 data_service：优先 MySQL，连不上自动回退到导出文件。
"""
import csv
import io
from urllib.parse import quote, urlsplit, urlunsplit

from flask import Flask, Response, jsonify, render_template, request, url_for

import data_service as ds
import db
import project_guide as guide
import regions as rg
from report_data import report_data
from stations import METRICS as STATION_METRICS, station_detail

app = Flask(__name__, static_folder="static", template_folder="templates")
app.config["JSON_AS_ASCII"] = False
app.config['PUBLIC_SHOWCASE'] = False


@app.template_global()
def page_href(route):
    if not app.config['PUBLIC_SHOWCASE']:
        return route
    url = urlsplit(route)
    page = url.path.strip('/')
    return urlunsplit(('', '', url_for('index') + (page + '/' if page else ''), url.query, url.fragment))


@app.route("/")
def index():
    return render_template("index.html", page="index")


@app.route("/city")
def city_page():
    return render_template("city.html", page="city")


@app.route("/episodes")
def episodes_page():
    return render_template("episodes.html", page="episodes")


@app.route("/clusters")
def clusters_page():
    return render_template("clusters.html", page="clusters")


@app.route("/region")
def region_page():
    return render_template("region.html", page="region")


@app.route("/api/health")
def api_health():
    return jsonify(db.status())


@app.route("/api/meta")
def api_meta():
    return jsonify(ds.meta())


@app.route("/api/overview")
def api_overview():
    return jsonify(ds.overview())


@app.route("/api/city/<code>")
def api_city(code):
    data = ds.city_detail(code)
    if not data:
        return jsonify({"error": "城市不存在"}), 404
    return jsonify(data)


@app.get('/api/city/<code>/stations')
def api_city_stations(code):
    try:
        data = station_detail(code)
    except (OSError, ValueError, KeyError):
        return jsonify({'error': '站点快照暂时无法读取。'}), 503
    if not data:
        return jsonify({'error': '该城市没有收录固定站点。'}), 404
    return jsonify(data)


@app.route("/api/episodes")
def api_episodes():
    scope = request.args.get('scope', 'city')
    try:
        threshold = int(request.args.get("threshold", 100))
        limit = int(request.args.get("limit", 200))
    except ValueError:
        return jsonify({'error': '阈值和返回条数必须为整数'}), 400
    if threshold not in (100, 200) or scope not in ('city', 'station') or not 1 <= limit <= 2000:
        return jsonify({'error': '支持的阈值为 100 和 200，范围为 city 或 station，条数为 1–2000'}), 400
    return jsonify(ds.episodes(threshold, limit, scope))


@app.route('/api/report')
def api_report():
    return jsonify(report_data())


def _assistant_on_loopback():
    return (request.remote_addr in ('127.0.0.1', '::1')
            and request.host.split(':', 1)[0] in ('127.0.0.1', 'localhost'))


@app.get('/api/assistant/status')
def assistant_status():
    return jsonify({'cloud_available': _assistant_on_loopback() and guide.cloud_available()}), 200, {'Cache-Control': 'no-store'}


@app.post('/api/assistant')
def assistant_ask():
    origin = request.headers.get('Origin')
    if request.headers.get('Sec-Fetch-Site') == 'cross-site' or (origin and origin != f'{request.scheme}://{request.host}'):
        return jsonify({'error': '仅支持在本项目页面内提问。'}), 403
    if request.content_length is None or request.content_length > 4096:
        return jsonify({'error': '请求过长。'}), 413
    body = request.get_json(silent=True)
    question = body.get('question') if isinstance(body, dict) else None
    if not isinstance(question, str) or not 1 <= len(question.strip()) <= 360:
        return jsonify({'error': '请输入 1–360 个字的项目问题。'}), 400
    raw = body.get('context') if isinstance(body.get('context'), dict) else {}
    page = raw.get('page')
    code = raw.get('city_code')
    scope = raw.get('scope')
    threshold = raw.get('threshold')
    station = raw.get('station')
    station_metric = raw.get('station_metric')
    dimension = raw.get('balance_dim')
    metric = raw.get('balance_metric')
    context = {'page': page if isinstance(page, str) and page in guide.PAGES else 'index',
               'city_code': code if isinstance(code, str) and len(code) == 6 and code.isascii() and code.isdecimal() else None,
               'scope': scope if scope in ('city', 'station') else 'city',
               'threshold': threshold if type(threshold) is int and threshold in (100, 200) else 100,
               'station': station if isinstance(station, str) and len(station) <= 12 and station.isascii() and station.isalnum() else None,
               'station_metric': station_metric if station_metric in STATION_METRICS else None,
               'station_from': guide.safe_day(raw.get('station_from')),
               'station_to': guide.safe_day(raw.get('station_to')),
               'balance_dim': dimension if dimension in ('区域', '南北', '城市群') else None,
               'balance_metric': metric if metric in ('aqi', 'pm25') else None}
    question = question.strip()
    try:
        reply = guide.answer_question(question, context)
    except (OSError, ValueError, KeyError, TypeError):
        app.logger.warning('Project guide could not read its source data')
        return jsonify({'error': '项目资料暂时读取失败，请稍后再试。'}), 503
    reply['cloud'] = 'off'
    if body.get('cloud') is True:
        if _assistant_on_loopback() and reply['grounded'] and guide.cloud_available():
            reply['note'] = guide.deepseek_note(question, reply['answer'])
            reply['cloud'] = 'used' if reply['note'] else 'fallback'
        else:
            reply['cloud'] = 'local-only'
    return jsonify(reply), 200, {'Cache-Control': 'no-store'}


@app.route("/api/clusters")
def api_clusters():
    return jsonify(ds.clusters())


@app.route("/api/regions")
def api_regions():
    return jsonify(rg.regions())


@app.route("/api/provinces")
def api_provinces():
    return jsonify(rg.provinces())


@app.route("/api/export/city/<code>.csv")
def api_export_city(code):
    data = ds.city_detail(code)
    if not data:
        return jsonify({"error": "城市不存在"}), 404
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["obs_time", "aqi", "pm25", "pm10", "so2", "no2", "o3", "co",
                     "temperature_c", "humidity_pct", "wind_speed_ms", "precipitation_mm", "aqi_level"])
    for s in data["series"]:
        writer.writerow([s["t"], s["aqi"], s["pm25"], s["pm10"], s["so2"], s["no2"], s["o3"], s["co"],
                         s["temp"], s["rh"], s["ws"], s["precip"], s["level"]])
    name = data["city"].get("city_name", code)
    # HTTP 头必须是 ASCII，中文文件名要 URL 编码
    filename = quote("%s_%s_观测小时.csv" % (code, name))
    body = "\ufeff" + buf.getvalue()
    return Response(body, mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename*=UTF-8''%s" % filename})


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="启动空气质量可视化系统")
    parser.add_argument("port", nargs="?", type=int, default=5000)
    parser.add_argument("--host", default="127.0.0.1", help="监听地址；默认仅本机，可指定电脑的局域网 IP 供手机演示")
    args = parser.parse_args()
    print("空气质量可视化系统启动：http://%s:%d" % (args.host, args.port))
    print("数据库后端：", db.status())
    app.run(host=args.host, port=args.port, debug=False)
