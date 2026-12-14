# -*- coding: utf-8 -*-
r"""Web 端自检：不启动服务，直接检查数据层与静态资源。

用法：
    D:\shujuwajue\python.exe selfcheck.py
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import data_service as ds  # noqa: E402
from app import app  # noqa: E402

OK = []
BAD = []


def check(name, cond, detail=""):
    (OK if cond else BAD).append((name, detail))
    print(("  [通过] " if cond else "  [失败] ") + name + ("  " + detail if detail else ""))


def main():
    print("== 1 静态资源 ==")
    check("ECharts 库存在", (HERE / "static/js/echarts.min.js").is_file())
    check("中国地图 GeoJSON 存在", (HERE / "static/geo/china.json").is_file())
    for t in ["base.html", "index.html", "city.html", "episodes.html", "clusters.html", "region.html"]:
        check("模板 " + t, (HERE / "templates" / t).is_file())

    print("== 2 元信息 ==")
    meta = ds.meta()
    print("    数据来源：%s（后端 %s）" % (meta["source"], meta.get("backend")))
    check("城市数 = 31", meta["cities"] == 31, str(meta["cities"]))
    check("近期城市小时 = 47,895", meta["recent"]["rows"] == 47895, str(meta["recent"]["rows"]))
    check("历史快照 = 33,232", meta["history"]["rows"] == 33232, str(meta["history"]["rows"]))
    check("模型版本存在", bool((meta.get("model") or {}).get("model_version")))

    print("== 3 总览 ==")
    ov = ds.overview()
    check("总览城市数 = 31", len(ov["cities"]) == 31, str(len(ov["cities"])))
    check("总览有 AQI 数值", all(c["aqi"] is not None for c in ov["cities"]))

    print("== 4 城市详情（北京 110000）==")
    city = ds.city_detail("110000")
    check("城市存在", city is not None)
    check("小时序列 = 1,545", len(city["series"]) == 1545, str(len(city["series"])))
    check("等级分档非空", len(city["levels"]) >= 3, str(len(city["levels"])))
    check("同城两站", len(city["stations"]) == 2, str(len(city["stations"])))
    check("首行时间在窗口内", city["series"][0]["t"].startswith("2026-10-01"))

    print("== 5 污染过程 ==")
    client = app.test_client()
    for scope, threshold, count, hours in [('city', 100, 337, 3198), ('city', 200, 37, 218),
                                           ('station', 100, 940, 7667), ('station', 200, 77, 384)]:
        response = client.get(f'/api/episodes?threshold={threshold}&scope={scope}&limit=2000')
        data = response.get_json()
        items = data['items']
        check(f'{scope} AQI>{threshold} 精确分组、段和小时', response.status_code == 200
              and data['total'] == count == len(items) and sum(r['hours'] for r in items) == hours
              and all(r['threshold'] == threshold and r['peak'] > threshold
                      and bool(r['station']) == (scope == 'station') for r in items), data['source'])
    check('非法过程参数返回 400', all(client.get('/api/episodes?' + p).status_code == 400
          for p in ('scope=x', 'threshold=150', 'limit=0', 'limit=a')))

    print("== 6 聚类 ==")
    cl = ds.clusters()
    check("簇数 = 4", len(cl["centers"]) == 4, str(len(cl["centers"])))
    check("样本合计 = 47,766", sum(c["samples"] for c in cl["centers"]) == 47766)
    check("簇名唯一", len(set(c["name"] for c in cl["centers"])) == 4)
    check('聚类元数据、按城市和按时段的样本一致', cl['model']['model_version'] == meta['model']['model_version']
          and all(sum(r['n'] for r in cl[d]) == 47766 for d in ('by_city', 'by_hour')))

    print("== 7 区域与省份 ==")
    import regions as rg
    reg = rg.regions()
    check("四大区域齐全", len(reg["zone4"]) == 4, str([z["group"] for z in reg["zone4"]]))
    check("南北齐全", len(reg["north_south"]) == 2)
    check("城市群 6 组", len(reg["cluster"]) == 6, str(len(reg["cluster"])))
    check("区域城市数合计 = 31", sum(z["provinces"] for z in reg["zone4"]) == 31,
          str(sum(z["provinces"] for z in reg["zone4"])))
    check("省份明细 = 31", len(reg["provinces"]) == 31, str(len(reg["provinces"])))
    prov = rg.provinces()
    check("省级聚合 = 31", len(prov["provinces"]) == 31, str(len(prov["provinces"])))
    check("省份带城市明细", all("city_list" in p for p in prov["provinces"]))
    print("    区域 AQI 均值：%s" % {z["group"]: z["aqi"] for z in reg["zone4"]})

    print('== 8 HTTP 页面与导出 ==')
    for page in ('/', '/city', '/episodes', '/clusters', '/region'):
        check('页面 ' + page, client.get(page).status_code == 200)
    resp = client.get('/api/export/city/110000.csv')
    check('导出 CSV 含 BOM，1,546 行', resp.status_code == 200 and resp.data.startswith(b'\xef\xbb\xbf')
          and len(resp.data.splitlines()) == 1546)

    print('== 9 分析补充接口 ==')
    data = client.get('/api/report').get_json()
    month = data['monthly']
    check('官方月报连续 70 月，60 旧版 + 10 新版，跨版本同比为空',
          [r['month'] for r in month] == [f'{y:04d}-{m:02d}' for y in range(2021, 2027)
                                        for m in range(1, 13) if y < 2026 or m <= 10]
          and all(r['cities'] == 339 and r['url'].startswith('https://www.mee.gov.cn/') for r in month)
          and all(r['standard'] == ('GB3095_2012' if i < 60 else 'GB3095_2026')
                  and (i < 60 or r['yoy'] is None) for i, r in enumerate(month)))
    check('等权三种分组、两指标各覆盖 31 城', all(
        sum(r['cities'] for r in data['balanced'] if r['dimension'] == dim and r['metric'] == m) == 31
        for dim in ('区域', '南北', '城市群') for m in ('aqi', 'pm25')))
    case = data['response']
    check('案例三段各 96 小时，逐小时序列 288 行', len(case['windows']) == 3 and len(case['hourly']) == 288
          and all(r['pm25_n'] == r['expected_hours'] == 96 for r in case['windows']) and len(case['sources']) == 3)

    print("\n结果：通过 %d 项，失败 %d 项" % (len(OK), len(BAD)))
    if BAD:
        print("失败项：", [b[0] for b in BAD])
        return 1
    print("WEB_SELFCHECK=PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
