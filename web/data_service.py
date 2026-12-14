# -*- coding: utf-8 -*-
"""数据服务层：优先读 MySQL，不可用时回退到 analysis 下的导出文件。

每个函数都返回可直接 JSON 化的 dict，并带 source 字段说明这次数据来自哪里。
"""
import json
import time
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import db

PROJ = Path(__file__).resolve().parent.parent
INPUT = PROJ / "analysis" / "input" / "vm8_aq_core_v2_20261211"
WEB_EXPORT = PROJ / "analysis" / "输出结果" / "给Web"
MODEL_DIR = PROJ / "analysis" / "输出结果" / "模型_v1"

_CACHE = {}
_TTL = {"meta": 30, "overview": 30, "clusters": 60, "episodes": 60, "city": 120}


def _cached(key, builder):
    now = time.time()
    hit = _CACHE.get(key)
    if hit and now - hit[0] < _TTL.get(key.split(":")[0], 30):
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


def _pick(d, *keys):
    for k in keys:
        if k in d:
            return d[k]
    return None


# ---------------------------------------------------------------- 元信息

def _meta_mysql():
    cities = db.fetch("SELECT COUNT(*) AS n FROM air_quality_app.dim_city;")[0]["n"]
    stations = db.fetch("SELECT COUNT(*) AS n FROM air_quality_app.dim_station;")[0]["n"]
    recent = db.fetch("SELECT MIN(observation_time) AS a, MAX(observation_time) AS b, "
                      "COUNT(*) AS n FROM air_quality_app.ads_city_hour;")[0]
    hist = db.fetch("SELECT MIN(observation_time) AS a, MAX(observation_time) AS b, "
                    "COUNT(*) AS n FROM air_quality_app.ads_history_23h_detail;")[0]
    model = db.fetch("SELECT model_version, n_clusters, n_model_rows, silhouette, ari_mean "
                     "FROM air_quality_ml.ml_model_version ORDER BY created_at DESC LIMIT 1;")
    batch = db.fetch("SELECT DISTINCT batch_id FROM air_quality_app.ads_city_hour LIMIT 1;")[0]["batch_id"]
    tables = {}
    for t in ["ads_city_hour", "ads_station_hour", "ads_city_latest",
              "dws_city_day_sample", "dws_pollution_episode", "ads_history_23h_detail"]:
        tables[t] = int(db.fetch("SELECT COUNT(*) AS n FROM air_quality_app.%s;" % t)[0]["n"])
    return {
        "source": "mysql",
        "backend": db.backend_name(),
        "batch_id": batch,
        "cities": int(cities),
        "stations": int(stations),
        "recent": {"start": str(recent["a"]), "end": str(recent["b"]), "rows": int(recent["n"])},
        "history": {"start": str(hist["a"]), "end": str(hist["b"]), "rows": int(hist["n"])},
        "model": ({k: _num(v) for k, v in model[0].items()} if model else None),
        "tables": tables,
        "server_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def _meta_file():
    man = json.loads((INPUT / "manifest.json").read_text(encoding="utf-8"))
    rows = {t["table"]: t["rows"] for t in man["tables"]}
    metrics = json.loads((MODEL_DIR / "模型指标.json").read_text(encoding="utf-8"))
    return {
        "source": "file",
        "backend": "离线文件",
        "batch_id": man["export_batch_id"],
        "cities": rows.get("dim_city", 31),
        "stations": rows.get("dim_station", 62),
        "recent": {"start": "2026-10-01 00:00:00", "end": "2026-12-04 23:00:00",
                   "rows": rows.get("ads_city_hour", 0)},
        "history": {"start": "2021-01-01 23:00:00", "end": "2026-12-03 23:00:00",
                    "rows": rows.get("ads_history_23h_detail", 0)},
        "model": {"model_version": metrics["model_version"], "n_clusters": metrics["n_clusters"],
                  "n_model_rows": metrics["n_model_rows"], "silhouette": metrics["final_silhouette"],
                  "ari_mean": metrics["final_ari_mean"]},
        "tables": rows,
        "server_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def meta():
    def build():
        try:
            return _meta_mysql()
        except Exception as exc:
            data = _meta_file()
            data["db_error"] = str(exc)[:200]
            return data
    return _cached("meta", build)


# ---------------------------------------------------------------- 总览

LEVEL_TEXT = {1: "优", 2: "良", 3: "轻度污染", 4: "中度污染", 5: "重度污染", 6: "严重污染"}


def _overview_mysql():
    rows = db.fetch(
        "SELECT city_code, city_name, province_name, latitude, longitude, aqi, "
        "aqi_sample_level, observation_time, quality_flags "
        "FROM air_quality_app.ads_city_latest ORDER BY aqi DESC;")
    out = []
    for r in rows:
        lvl = _num(r["aqi_sample_level"])
        out.append({
            "code": r["city_code"], "name": r["city_name"], "province": r["province_name"],
            "lat": _num(r["latitude"]), "lon": _num(r["longitude"]),
            "aqi": _num(r["aqi"]), "level": lvl,
            "level_text": LEVEL_TEXT.get(int(lvl), "无数据") if lvl else "无数据",
            "time": str(r["observation_time"]),
            "quality_flags": r["quality_flags"],
        })
    return {"source": "mysql", "cities": out, "updated": out[0]["time"] if out else None}


def _overview_file():
    import pandas as pd
    df = pd.read_csv(INPUT / "csv" / "ads_city_latest.csv.gz", dtype={"city_code": str})
    out = []
    for _, r in df.sort_values("aqi", ascending=False).iterrows():
        lvl = None if pd.isna(r["aqi_sample_level"]) else int(r["aqi_sample_level"])
        out.append({
            "code": r["city_code"], "name": r["city_name"], "province": r["province_name"],
            "lat": float(r["latitude"]), "lon": float(r["longitude"]),
            "aqi": None if pd.isna(r["aqi"]) else float(r["aqi"]),
            "level": lvl, "level_text": LEVEL_TEXT.get(lvl, "无数据"),
            "time": str(r["observation_time"]),
            "quality_flags": "" if pd.isna(r["quality_flags"]) else r["quality_flags"],
        })
    return {"source": "file", "cities": out, "updated": out[0]["time"] if out else None}


def overview():
    def build():
        try:
            return _overview_mysql()
        except Exception as exc:
            data = _overview_file()
            data["db_error"] = str(exc)[:200]
            return data
    return _cached("overview", build)


# ---------------------------------------------------------------- 城市详情

def _city_mysql(code):
    info = db.fetch("SELECT city_code, city_name, province_name FROM air_quality_app.dim_city "
                    "WHERE city_code='%s';" % code)
    if not info:
        return None
    rows = db.fetch(
        "SELECT observation_time, aqi, pm25, pm10, so2, no2, o3, co, "
        "temperature_2m, relative_humidity_2m, wind_speed_10m, wind_direction_10m, "
        "precipitation, aqi_sample_level, quality_flags "
        "FROM air_quality_app.ads_city_hour WHERE city_code='%s' ORDER BY observation_time;" % code)
    series = []
    for r in rows:
        series.append({
            "t": str(r["observation_time"]),
            "aqi": _num(r["aqi"]), "pm25": _num(r["pm25"]), "pm10": _num(r["pm10"]),
            "so2": _num(r["so2"]), "no2": _num(r["no2"]), "o3": _num(r["o3"]), "co": _num(r["co"]),
            "temp": _num(r["temperature_2m"]), "rh": _num(r["relative_humidity_2m"]),
            "ws": _num(r["wind_speed_10m"]), "wd": _num(r["wind_direction_10m"]),
            "precip": _num(r["precipitation"]),
            "level": _num(r["aqi_sample_level"]),
        })
    lv = db.fetch("SELECT aqi_sample_level AS l, COUNT(*) AS n FROM air_quality_app.ads_city_hour "
                  "WHERE city_code='%s' GROUP BY 1 ORDER BY 1;" % code)
    stations = db.fetch(
        "SELECT station_code, station_name, COUNT(*) AS n, ROUND(AVG(aqi),1) AS aqi "
        "FROM air_quality_app.ads_station_hour WHERE city_code='%s' "
        "GROUP BY station_code, station_name ORDER BY station_code;" % code)
    return {
        "source": "mysql",
        "city": dict(info[0]),
        "series": series,
        "levels": [{"level": _num(x["l"]), "count": int(x["n"]),
                    "text": LEVEL_TEXT.get(int(_num(x["l"])), "无数据")} for x in lv if _num(x["l"])],
        "stations": [{"code": s["station_code"], "name": s["station_name"],
                      "rows": int(s["n"]), "aqi": _num(s["aqi"])} for s in stations],
    }


def _city_file(code):
    import pandas as pd
    city = pd.read_csv(INPUT / "csv" / "ads_city_hour.csv.gz", dtype={"city_code": str})
    sub = city[city["city_code"] == code].sort_values("observation_time")
    if sub.empty:
        return None
    stations = pd.read_csv(INPUT / "csv" / "ads_station_hour.csv.gz", dtype={"city_code": str, "station_code": str})
    st = stations[stations["city_code"] == code]
    series = []
    for _, r in sub.iterrows():
        series.append({
            "t": str(r["observation_time"]),
            "aqi": None if pd.isna(r["aqi"]) else float(r["aqi"]),
            "pm25": None if pd.isna(r["pm25"]) else float(r["pm25"]),
            "pm10": None if pd.isna(r["pm10"]) else float(r["pm10"]),
            "so2": None if pd.isna(r["so2"]) else float(r["so2"]),
            "no2": None if pd.isna(r["no2"]) else float(r["no2"]),
            "o3": None if pd.isna(r["o3"]) else float(r["o3"]),
            "co": None if pd.isna(r["co"]) else float(r["co"]),
            "temp": None if pd.isna(r["temperature_2m"]) else float(r["temperature_2m"]),
            "rh": None if pd.isna(r["relative_humidity_2m"]) else float(r["relative_humidity_2m"]),
            "ws": None if pd.isna(r["wind_speed_10m"]) else float(r["wind_speed_10m"]),
            "wd": None if pd.isna(r["wind_direction_10m"]) else float(r["wind_direction_10m"]),
            "precip": None if pd.isna(r["precipitation"]) else float(r["precipitation"]),
            "level": None if pd.isna(r["aqi_sample_level"]) else int(r["aqi_sample_level"]),
        })
    lv = sub["aqi_sample_level"].dropna().astype(int).value_counts().sort_index()
    station_summary = []
    for (code_st, name), group in st.groupby(["station_code", "station_name"], sort=True):
        valid = [Decimal(str(v)) for v in group["aqi"].dropna()]
        mean = (sum(valid) / len(valid)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP) if valid else None
        station_summary.append({"code": code_st, "name": name, "rows": len(group),
                                "aqi": float(mean) if mean is not None else None})
    return {
        "source": "file",
        "city": {"city_code": code, "city_name": sub["city_name"].iloc[0],
                 "province_name": sub["province_name"].iloc[0]},
        "series": series,
        "levels": [{"level": int(k), "count": int(v), "text": LEVEL_TEXT.get(int(k), "")} for k, v in lv.items()],
        "stations": station_summary,
    }


def city_detail(code):
    def build():
        try:
            data = _city_mysql(code)
            if data:
                return data
        except Exception as exc:
            data = _city_file(code)
            if data:
                data["db_error"] = str(exc)[:200]
                return data
            raise
        return _city_file(code)
    return _cached("city:%s" % code, build)


# ---------------------------------------------------------------- 污染过程

_EPISODE_SCOPES = {'city': 'recent_city_hour', 'station': 'recent_station_hour'}


def _episodes_mysql(threshold, limit, scope):
    where = "e.aqi_threshold = %d AND e.statistical_scope = '%s'" % (threshold, _EPISODE_SCOPES[scope])
    rows = db.fetch(
        "SELECT e.city_code, c.city_name, e.station_code, e.aqi_threshold, e.episode_start, "
        "e.episode_end, e.observed_hours, e.aqi_peak, e.left_censored, e.right_censored "
        "FROM air_quality_app.dws_pollution_episode e "
        "LEFT JOIN air_quality_app.dim_city c ON c.city_code = e.city_code "
        "WHERE %s ORDER BY e.aqi_peak DESC, e.observed_hours DESC, e.city_code, e.station_code, e.episode_start LIMIT %d;"
        % (where, limit))
    items = []
    for r in rows:
        items.append({
            "city": r["city_name"], "code": str(r["city_code"]), "station": r["station_code"] or None,
            "threshold": _num(r["aqi_threshold"]), "start": str(r["episode_start"]),
            "end": str(r["episode_end"]), "hours": int(r["observed_hours"]),
            "peak": _num(r["aqi_peak"]),
            "left_censored": _num(r["left_censored"]), "right_censored": _num(r["right_censored"]),
        })
    total = db.fetch("SELECT COUNT(*) AS n FROM air_quality_app.dws_pollution_episode e "
                     "WHERE %s;" % where)[0]["n"]
    return {"source": "mysql", "scope": scope, "threshold": threshold, "total": int(total), "items": items}


def _episodes_file(threshold, limit, scope):
    import pandas as pd
    df = pd.read_csv(INPUT / "csv" / "dws_pollution_episode.csv.gz", dtype={"city_code": str, "station_code": str})
    df = df[df.aqi_threshold.eq(threshold) & df.statistical_scope.eq(_EPISODE_SCOPES[scope])].sort_values(
        ['aqi_peak', 'observed_hours', 'city_code', 'station_code', 'episode_start'],
        ascending=[False, False, True, True, True])
    dim = pd.read_csv(INPUT / "csv" / "dim_city.csv.gz", dtype={"city_code": str})
    name = dict(zip(dim["city_code"], dim["city_name"]))
    items = []
    for _, r in df.head(limit).iterrows():
        items.append({
            "city": name.get(r["city_code"], r["city_code"]), "code": r["city_code"],
            "station": None if pd.isna(r["station_code"]) else r["station_code"], "threshold": int(r["aqi_threshold"]),
            "start": str(r["episode_start"]), "end": str(r["episode_end"]),
            "hours": int(r["observed_hours"]), "peak": float(r["aqi_peak"]),
            "left_censored": int(r["left_censored"]), "right_censored": int(r["right_censored"]),
        })
    return {"source": "file", "scope": scope, "threshold": threshold, "total": int(len(df)), "items": items}


def episodes(threshold=100, limit=200, scope='city'):
    def build():
        try:
            return _episodes_mysql(threshold, limit, scope)
        except Exception as exc:
            data = _episodes_file(threshold, limit, scope)
            data["db_error"] = str(exc)[:200]
            return data
    return _cached("episodes:%d:%d:%s" % (threshold, limit, scope), build)


# ---------------------------------------------------------------- 聚类

def _clusters_mysql():
    model = db.fetch("SELECT model_version, n_clusters, n_model_rows, dropped_rows, "
                     "silhouette, ari_mean FROM air_quality_ml.ml_model_version "
                     "ORDER BY created_at DESC LIMIT 1;")[0]
    version = str(model['model_version'])
    if not version or len(version) > 128 or not all(c.isascii() and (c.isalnum() or c in '._-') for c in version):
        raise ValueError('invalid model version')
    centers = db.fetch("SELECT cluster_id, cluster_name, samples, aqi_mean, pm25, pm10, so2, no2, o3, co "
                       "FROM air_quality_ml.ml_cluster_center WHERE model_version='%s' ORDER BY cluster_id;" % version)
    by_city = db.fetch("SELECT l.cluster_id, c.city_name, COUNT(*) AS n "
                       "FROM air_quality_ml.ml_cluster_label l "
                       "LEFT JOIN air_quality_app.dim_city c ON c.city_code = l.city_code "
                       "WHERE l.model_version='%s' GROUP BY 1,2;" % version)
    by_hour = db.fetch("SELECT cluster_id, HOUR(observation_time) AS h, COUNT(*) AS n "
                        "FROM air_quality_ml.ml_cluster_label WHERE model_version='%s' GROUP BY 1,2;" % version)
    if len(centers) != int(model['n_clusters']) or any(
        sum(int(r[column]) for r in rows) != int(model['n_model_rows'])
        for rows, column in ((centers, 'samples'), (by_city, 'n'), (by_hour, 'n'))
    ):
        raise ValueError('模型版本的中心、城市与时段统计未对齐')
    return {
        "source": "mysql",
        "model": {k: _num(v) for k, v in model.items()},
        "centers": [{
            "cluster_id": int(c["cluster_id"]), "name": c["cluster_name"],
            "samples": int(c["samples"]), "aqi": _num(c["aqi_mean"]),
            "pm25": _num(c["pm25"]), "pm10": _num(c["pm10"]), "so2": _num(c["so2"]),
            "no2": _num(c["no2"]), "o3": _num(c["o3"]), "co": _num(c["co"]),
        } for c in centers],
        "by_city": [{"cluster_id": int(r["cluster_id"]), "city": r["city_name"], "n": int(r["n"])}
                    for r in by_city],
        "by_hour": [{"cluster_id": int(r["cluster_id"]), "hour": int(r["h"]), "n": int(r["n"])}
                    for r in by_hour],
    }


def _clusters_file():
    summary = json.loads((WEB_EXPORT / "簇汇总.json").read_text(encoding="utf-8"))
    import pandas as pd
    labels = pd.read_csv(WEB_EXPORT / "聚类标签_城市小时.csv.gz", dtype={"city_code": str})
    dim = pd.read_csv(INPUT / "csv" / "dim_city.csv.gz", dtype={"city_code": str})
    name = dict(zip(dim["city_code"], dim["city_name"]))
    labels["city"] = labels["city_code"].map(name)
    labels["hour"] = pd.to_datetime(labels["observation_time"]).dt.hour
    centers = []
    for c in summary["clusters"]:
        centers.append({
            "cluster_id": c["cluster_id"], "name": c["name"], "samples": c["samples"],
            "aqi": c["aqi_mean"], **{k: c["centers"].get(k) for k in
                                     ["pm25", "pm10", "so2", "no2", "o3", "co"]},
        })
    by_city = (labels.groupby(["cluster_id", "city"]).size().reset_index(name="n"))
    by_hour = (labels.groupby(["cluster_id", "hour"]).size().reset_index(name="n"))
    return {
        "source": "file",
        "model": {"model_version": summary["model_version"], "n_clusters": summary["n_clusters"],
                  "n_model_rows": int(len(labels))},
        "centers": centers,
        "by_city": [{"cluster_id": int(r["cluster_id"]), "city": r["city"], "n": int(r["n"])}
                    for _, r in by_city.iterrows()],
        "by_hour": [{"cluster_id": int(r["cluster_id"]), "hour": int(r["hour"]), "n": int(r["n"])}
                    for _, r in by_hour.iterrows()],
    }


def clusters():
    def build():
        try:
            return _clusters_mysql()
        except Exception as exc:
            data = _clusters_file()
            data["db_error"] = str(exc)[:200]
            return data
    return _cached("clusters", build)
