# -*- coding: utf-8 -*-
"""区域对比与省份聚合：区域映射来自 config/region_mapping.json。"""
import json
import time
from pathlib import Path

import db

PROJ = Path(__file__).resolve().parent.parent
INPUT = PROJ / "analysis" / "input" / "vm8_aq_core_v2_20261211"
REGION_CONF = PROJ / "config" / "region_mapping.json"

_CACHE = {}
_TTL = 60


def _cached(key, builder):
    now = time.time()
    hit = _CACHE.get(key)
    if hit and now - hit[0] < _TTL:
        return hit[1]
    val = builder()
    _CACHE[key] = (now, val)
    return val


def _num(v):
    if v is None or v == "":
        return None
    try:
        f = float(v)
        return int(f) if f.is_integer() else f
    except (TypeError, ValueError):
        return v


def region_map():
    return json.loads(REGION_CONF.read_text(encoding="utf-8"))["provinces"]


def _aggregate(rows):
    """rows: [{province, cities, n, aqi, pm25, pm10, o3, over100}] → 三个维度 + 省份明细"""
    mapping = region_map()
    dims = {"zone4": {}, "north_south": {}, "cluster": {}}
    provinces = []
    for r in rows:
        prov = r["province"]
        provinces.append({
            "province": prov, "cities": int(r["cities"]), "rows": int(r["n"]),
            "aqi": round(float(r["aqi"]), 2), "pm25": round(float(r["pm25"]), 2),
            "pm10": round(float(r["pm10"]), 2), "o3": round(float(r["o3"]), 2),
            "over100": round(float(r["over100"]), 2),
        })
        m = mapping.get(prov)
        if not m:
            continue
        for dim in dims:
            key = m[dim]
            acc = dims[dim].setdefault(key, {"rows": 0, "provinces": set(),
                                             "aqi": 0.0, "pm25": 0.0, "pm10": 0.0,
                                             "o3": 0.0, "over100": 0.0})
            n = int(r["n"])
            acc["rows"] += n
            acc["provinces"].add(prov)
            acc["aqi"] += float(r["aqi"]) * n
            acc["pm25"] += float(r["pm25"]) * n
            acc["pm10"] += float(r["pm10"]) * n
            acc["o3"] += float(r["o3"]) * n
            acc["over100"] += float(r["over100"]) * n
    out = {}
    for dim, buckets in dims.items():
        items = []
        for key, acc in buckets.items():
            n = acc["rows"] or 1
            items.append({
                "group": key, "provinces": len(acc["provinces"]), "rows": acc["rows"],
                "aqi": round(acc["aqi"] / n, 2), "pm25": round(acc["pm25"] / n, 2),
                "pm10": round(acc["pm10"] / n, 2), "o3": round(acc["o3"] / n, 2),
                "over100": round(acc["over100"] / n, 2),
            })
        out[dim] = sorted(items, key=lambda x: -x["aqi"])
    out["provinces"] = sorted(provinces, key=lambda x: -x["aqi"])
    out["mapping_index"] = {prov: mapping[prov] for prov in mapping if prov in {x["province"] for x in provinces}}
    out["mapping_note"] = {
        "zone4": "国家统计局四大区域划分（东部/中部/西部/东北）",
        "north_south": "秦岭—淮河一线；西藏按西南归入南方，此归并有争议",
        "cluster": "国务院五大城市群，仅按省会所在省归类，不代表城市群完整范围",
    }
    return out


def _regions_mysql():
    rows = db.fetch(
        "SELECT province_name AS province, COUNT(DISTINCT city_name) AS cities, COUNT(*) AS n, "
        "AVG(aqi) AS aqi, AVG(pm25) AS pm25, AVG(pm10) AS pm10, AVG(o3) AS o3, "
        "SUM(CASE WHEN aqi > 100 THEN 1 ELSE 0 END) / COUNT(*) * 100 AS over100 "
        "FROM air_quality_app.ads_city_hour WHERE aqi IS NOT NULL GROUP BY province_name;")
    return _aggregate(rows)


def _regions_file():
    import pandas as pd
    df = pd.read_csv(INPUT / "csv" / "ads_city_hour.csv.gz", dtype={"city_code": str})
    df = df[df["aqi"].notna()]
    rows = []
    for prov, g in df.groupby("province_name"):
        rows.append({
            "province": prov, "cities": g["city_name"].nunique(), "n": len(g),
            "aqi": g["aqi"].mean(), "pm25": g["pm25"].mean(), "pm10": g["pm10"].mean(),
            "o3": g["o3"].mean(), "over100": (g["aqi"] > 100).mean() * 100,
        })
    return _aggregate(rows)


def regions():
    def build():
        try:
            data = _regions_mysql()
            data["source"] = "mysql"
        except Exception as exc:
            data = _regions_file()
            data["source"] = "file"
            data["db_error"] = str(exc)[:200]
        return data
    return _cached("regions", build)


def _provinces_mysql():
    rows = db.fetch(
        "SELECT province_name AS province, COUNT(*) AS cities, AVG(aqi) AS aqi, "
        "MAX(aqi) AS aqi_max, MIN(aqi) AS aqi_min, MAX(observation_time) AS t "
        "FROM air_quality_app.ads_city_latest GROUP BY province_name;")
    cities = db.fetch("SELECT province_name AS province, city_code, city_name, aqi "
                      "FROM air_quality_app.ads_city_latest ORDER BY province_name, aqi DESC;")
    by_prov = {}
    for c in cities:
        by_prov.setdefault(c["province"], []).append(
            {"code": c["city_code"], "name": c["city_name"], "aqi": _num(c["aqi"])})
    out = []
    for r in rows:
        out.append({
            "province": r["province"], "cities": int(r["cities"]),
            "aqi": _num(r["aqi"]), "aqi_max": _num(r["aqi_max"]), "aqi_min": _num(r["aqi_min"]),
            "time": str(r["t"]), "city_list": by_prov.get(r["province"], []),
        })
    return sorted(out, key=lambda x: -x["aqi"])


def _provinces_file():
    import pandas as pd
    df = pd.read_csv(INPUT / "csv" / "ads_city_latest.csv.gz", dtype={"city_code": str})
    out = []
    for prov, g in df.groupby("province_name"):
        out.append({
            "province": prov, "cities": len(g), "aqi": float(g["aqi"].mean()),
            "aqi_max": float(g["aqi"].max()), "aqi_min": float(g["aqi"].min()),
            "time": str(g["observation_time"].max()),
            "city_list": [{"code": r["city_code"], "name": r["city_name"], "aqi": float(r["aqi"])}
                          for _, r in g.sort_values("aqi", ascending=False).iterrows()],
        })
    return sorted(out, key=lambda x: -x["aqi"])


def provinces():
    def build():
        try:
            return {"source": "mysql", "provinces": _provinces_mysql()}
        except Exception as exc:
            return {"source": "file", "provinces": _provinces_file(), "db_error": str(exc)[:200]}
    return _cached("provinces", build)
