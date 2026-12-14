# -*- coding: utf-8 -*-
"""把页面用到的接口返回值抓成本地 JSON，供 smoke.js 做离线冒烟测试。

用法（先启动服务）：D:\\shujuwajue\\python.exe web\\tests\\dump_api.py
输出：web/tests/api.json
"""
import json
import os
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.environ.get('AQ_TEST_BASE', 'http://127.0.0.1:5000').rstrip('/')
PATHS = [
    "/api/overview",
    "/api/provinces",
    "/api/regions",
    "/api/clusters",
    "/api/meta",
    "/api/city/110000",
    '/api/report',
] + [f'/api/episodes?threshold={n}&limit=2000&scope={scope}' for scope in ('city', 'station') for n in (100, 200)]


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main():
    data = {p: get(p) for p in PATHS}
    data["default"] = {}
    out = os.path.join(HERE, "api.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    print("已写出 %s，共 %d 个接口" % (out, len(PATHS)))


if __name__ == "__main__":
    main()
