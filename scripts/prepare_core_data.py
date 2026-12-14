"""Select final CSV inputs; no imputation, daily aggregation or AQI calculation.

Run: D:\\shujuwajue\\python.exe scripts/prepare_core_data.py
Existing originals are read first; after cleanup public GETs repeat the selection.
Only Python standard library is required. Times are Asia/Shanghai.
"""
from collections import Counter, defaultdict
import base64
import csv
import datetime as dt
import gzip
import hashlib
import io
import json
import math
from pathlib import Path
import sys
import time
import urllib.request

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data_finally"
CFG = ROOT / "config/final_dataset.json"
CN = dt.timezone(dt.timedelta(hours=8))
SOURCES = {}
ISSUES = []


def now():
    return dt.datetime.now(CN).isoformat(timespec="seconds")


def sha(content):
    return hashlib.sha256(content).hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def dates(start, end, step=1):
    value = dt.date.fromisoformat(start)
    stop = dt.date.fromisoformat(end)
    while value <= stop:
        yield value.isoformat()
        value += dt.timedelta(days=step)


def acquire(source_id, old_path, url):
    path = ROOT / old_path
    if path.exists():
        stored = path.read_bytes()
        content = gzip.decompress(stored) if path.suffix == ".gz" else stored
        meta = read_json(Path(str(path) + ".meta.json"))
        assert sha(content) == meta["sha256_original"], path
        if meta.get("sha256_stored"):
            assert sha(stored) == meta["sha256_stored"], path
        url = meta.get("source_url", url)
    else:
        for attempt in range(4):
            try:
                request = urllib.request.Request(url, headers={"User-Agent": "AirQualityCourse/2.0 academic research"})
                with urllib.request.urlopen(request, timeout=50) as response:
                    content = response.read()
                    url = response.url
                break
            except Exception:
                if attempt == 3:
                    raise
                time.sleep(2 ** attempt)
        if source_id == "STATION_DICTIONARY":
            blob = json.loads(content)
            assert blob["sha"] == "50d43a4e5ef758303c5cf6970490782ebde9329b"
            content = base64.b64decode(blob["content"])
        meta = {"retrieved_at": now(), "sha256_original": sha(content), "sha256_stored": sha(content)}
    SOURCES[source_id] = {
        "source_file_id": source_id, "source_url": url, "retrieved_at": meta["retrieved_at"],
        "sha256_original": sha(content), "sha256_stored_at_acquisition": meta.get("sha256_stored", ""),
        "original_bytes": len(content), "original_project_path": old_path,
        "original_retained": "0", "github_blob_sha": meta.get("github_blob_sha", ""),
    }
    return content


def air(kind, day):
    stamp = day.replace("-", "")
    source_id = f"AIR_{kind.upper()}_{stamp}"
    url = f"https://quotsoft.net/air/data/china_{kind}_{stamp}.csv"
    content = acquire(source_id, f"data/raw/air_quality/{kind}/{day[:4]}/china_{kind}_{stamp}.csv.gz", url)
    reader = csv.reader(io.StringIO(content.decode("utf-8-sig")))
    header = next(reader)
    assert header[:3] == ["date", "hour", "type"]
    values, short = {}, set()
    for line, row in enumerate(reader, 2):
        assert row[0] == stamp and 0 <= int(row[1]) <= 23
        key = (int(row[1]), row[2])
        assert key not in values, (source_id, key)
        values[key] = row
        if len(row) != len(header):
            short.add(int(row[1]))
            ISSUES.append({"source_file_id": source_id, "issue_type": "source_row_width",
                           "source_line": line, "details": f"hour={row[1]};type={row[2]};expected={len(header)};actual={len(row)}"})
    hours = sorted({h for h, _ in values})
    missing = sorted(set(range(24)) - set(hours))
    if missing:
        ISSUES.append({"source_file_id": source_id, "issue_type": "source_hours_absent",
                       "source_line": "", "details": ";".join(map(str, missing))})
    duplicates = {k for k, v in Counter(header[3:]).items() if v > 1}
    if duplicates:
        ISSUES.append({"source_file_id": source_id, "issue_type": "duplicate_header_not_selected",
                       "source_line": 1, "details": ";".join(sorted(duplicates))})
    return source_id, header, values, hours, short, duplicates


def extract(data, entity, city_code, hour, fields, day, station=False):
    source_id, header, values, _, short, _ = data
    positions = [i for i, value in enumerate(header) if i >= 3 and value == entity]
    assert len(positions) == 1, (source_id, entity, positions)
    column = positions[0]
    row = {"observation_time": f"{day} {hour:02d}:00:00", "city_code": city_code}
    if station:
        row["station_code"] = entity
    absent = []
    for raw, field in fields.items():
        source_row = values.get((hour, raw))
        if source_row is None:
            absent.append(raw)
        row[field] = source_row[column] if source_row and column < len(source_row) else ""
    row.update(source_file_id=source_id, source_column_number=column + 1,
               absent_source_types=";".join(absent), source_hour_has_short_row=int(hour in short))
    return row


def write_table(name, rows, keys, role, config):
    assert rows and len(rows) <= config["max_rows_per_table"], (name, len(rows))
    columns = list(rows[0])
    assert all(set(row) == set(columns) for row in rows)
    unique = [tuple(row[k] for k in keys) for row in rows]
    assert len(unique) == len(set(unique)), name
    path = OUT / name
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return {"file": name, "rows": len(rows), "columns": len(columns), "primary_key": keys, "role": role,
            "bytes": path.stat().st_size, "sha256": sha(path.read_bytes()),
            "empty_cells": {c: sum(r[c] is None or r[c] == "" for r in rows) for c in columns}}


MEANINGS = {
    "observation_time": ("string", "Asia/Shanghai", "原来源日期与小时；历史表为23时快照，不是日均值"),
    "city_code": ("string", "", "城市关联键；直辖市用省级代码"),
    "station_code": ("string", "", "来源站号，关联固定站点字典"),
    "city_name": ("string", "", "31个省级行政中心城市"),
    "province_name": ("string", "", "静态字典中的省级地区名称"),
    "station_name": ("string", "", "来源静态站名，历史有效性未完全核验"),
    "longitude": ("decimal", "degree", "来源站点经度，未换算坐标系"),
    "latitude": ("decimal", "degree", "来源站点纬度，未换算坐标系"),
    "weather_request_latitude": ("decimal", "degree", "城市近似中心纬度，用于气象请求和选站"),
    "weather_request_longitude": ("decimal", "degree", "城市近似中心经度，用于气象请求和选站"),
    "grid_latitude": ("decimal", "degree", "ERA5返回网格纬度，不是空气站同址气象"),
    "grid_longitude": ("decimal", "degree", "ERA5返回网格经度，不是空气站同址气象"),
    "temperature_2m": ("decimal", "degC", "ERA5 2米气温"),
    "relative_humidity_2m": ("decimal", "%", "ERA5 2米相对湿度"),
    "wind_speed_10m": ("decimal", "m/s", "ERA5 10米风速"),
    "wind_direction_10m": ("decimal", "degree", "ERA5 10米风向，后续使用环形/向量方法"),
    "precipitation": ("decimal", "mm", "ERA5小时降水"),
    "source_file_id": ("string", "", "关联source_files，查URL、获取时间、原内容哈希"),
    "metadata_source_file_id": ("string", "", "站点字典来源ID"),
    "source_column_number": ("int", "", "原CSV一基列号，包含date/hour/type前三列"),
    "source_hour_index": ("int", "", "原JSON hourly.time数组零基索引"),
    "absent_source_types": ("string", "", "本小时整条指标行缺失的type，分号分隔；空不代表所有测量非空"),
    "source_hour_has_short_row": ("int", "", "1表示原小时存在列数异常的指标行；未修复"),
    "selection_core_nonempty_cells": ("int", "", "站点选取窗口中AQI及六污染物的非空单元格计数"),
    "approx_city_distance_km": ("decimal", "km", "站点距近似城市中心的球面距离，仅用于选站，不是精确空间配准"),
    "sample_date": ("date", "", "纳入样本的日期"),
    "recent_city_hour": ("int", "", "1表示该日期纳入近期城市及气象小时范围"),
    "recent_station_hour": ("int", "", "1表示该日期纳入近期站点小时范围"),
    "history_snapshot": ("int", "", "1表示该日期纳入历史固定小时快照范围"),
    "history_hour": ("int", "hour", "历史快照固定小时23；非快照日期留空"),
    "source_url": ("string", "", "原下载URL；空气为第三方Quotsoft，非直接官方审核数据"),
    "retrieved_at": ("datetime", "", "来源实际取得时间，含时区"),
    "sha256_original": ("string", "", "下载原内容SHA256；gzip解压内容的哈希"),
    "sha256_stored_at_acquisition": ("string", "", "采集时存储内容哈希，不是最终CSV哈希"),
    "original_bytes": ("int", "byte", "原响应内容字节数"),
    "original_project_path": ("string", "", "原件曾存放的位置；清理后不保证存在"),
    "original_retained": ("int", "", "0表示完整原件不在最终保留范围；1表示参考字典原件保留"),
    "github_blob_sha": ("string", "", "字典的固定GitHub blob版本，其余不适用为空"),
    "issue_id": ("int", "", "来源问题记录编号"),
    "issue_type": ("string", "", "原始结构问题类别，不代表清洗结果"),
    "source_line": ("int", "", "原文件行号，表头为1；不适用为空"),
    "details": ("string", "", "问题详情，可能涉及未选取实体或指标"),
}


def main():
    config = read_json(CFG)
    locations = read_json(ROOT / "config/weather_locations.json")["locations"]
    OUT.mkdir(exist_ok=True)
    recent = set(dates(config["recent_start"], config["end_date"]))
    station_days = set(dates(config["station_start"], config["end_date"]))
    history = set(dates(config["history_start"], config["end_date"], config["history_step_days"]))
    station_original = "data/raw/stations/national_AQ_stations.api.decoded.csv"
    station_url = "https://api.github.com/repos/acodercat/AQIC-COVID19/git/blobs/50d43a4e5ef758303c5cf6970490782ebde9329b"
    reference_path = ROOT / "data/reference/stations/national_AQ_stations.api.decoded.csv"
    station_content = acquire("STATION_DICTIONARY", station_original if not reference_path.exists()
                              else reference_path.relative_to(ROOT).as_posix(), station_url)
    SOURCES["STATION_DICTIONARY"]["original_retained"] = "1"
    SOURCES["STATION_DICTIONARY"]["github_blob_sha"] = "50d43a4e5ef758303c5cf6970490782ebde9329b"
    stations = list(csv.DictReader(io.StringIO(station_content.decode("utf-8-sig"))))
    site_data = {day: air("sites", day) for day in sorted(station_days)}
    duplicated = set().union(*(data[5] for data in site_data.values()))
    scores = Counter()
    core_types = {"AQI", "PM2.5", "PM10", "SO2", "NO2", "O3", "CO"}
    for _, header, values, _, _, _ in site_data.values():
        for (_, indicator), row in values.items():
            if indicator in core_types:
                for code, value in zip(header[3:], row[3:]):
                    if value.strip():
                        scores[code] += 1
    city_rows, station_rows, selected = [], [], defaultdict(list)
    for loc in locations:
        candidates = [s for s in stations if s["city"] in (loc["city"], loc["city"] + "市")
                      and s["station_code"] not in duplicated and scores[s["station_code"]] > 0]
        best = max(scores[s["station_code"]] for s in candidates)
        eligible = [s for s in candidates if scores[s["station_code"]] >= best * config["station_min_relative_coverage"]]
        def distance(s):
            lat1, lat2 = map(math.radians, (loc["latitude"], float(s["lat"])))
            dl = math.radians(float(s["lon"]) - loc["longitude"])
            a = math.sin((lat2-lat1)/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin(dl/2)**2
            return 6371 * 2 * math.asin(min(1, math.sqrt(a)))
        chosen = sorted(eligible, key=lambda s: (distance(s), -scores[s["station_code"]], s["station_code"]))[:config["stations_per_city"]]
        assert len(chosen) == config["stations_per_city"], loc
        provinces = {s["province"] for s in candidates}
        assert len(provinces) == 1
        city_rows.append({"city_code": loc["adcode"], "city_name": loc["city"], "province_name": chosen[0]["province"],
                          "weather_request_latitude": loc["latitude"], "weather_request_longitude": loc["longitude"]})
        for s in chosen:
            selected[loc["adcode"]].append(s["station_code"])
            station_rows.append({"station_code": s["station_code"], "station_name": s["station_name"],
                                 "city_code": loc["adcode"], "city_name": loc["city"], "province_name": s["province"],
                                 "longitude": s["lon"], "latitude": s["lat"], "metadata_source_file_id": "STATION_DICTIONARY",
                                 "selection_core_nonempty_cells": scores[s["station_code"]],
                                 "approx_city_distance_km": round(distance(s), 3)})
    facts = {name: [] for name in ("air_city_recent_hour", "air_station_recent_hour", "air_city_history_snapshot",
                                  "weather_city_recent_hour", "weather_city_history_snapshot")}
    all_days = sorted(recent | history)
    for index, day in enumerate(all_days, 1):
        data = air("cities", day)
        if day in recent:
            for loc in locations:
                for hour in data[3]:
                    facts["air_city_recent_hour"].append(extract(data, loc["city"], loc["adcode"], hour, config["air_hour_fields"], day))
        if day in history and config["history_hour"] in data[3]:
            for loc in locations:
                facts["air_city_history_snapshot"].append(extract(data, loc["city"], loc["adcode"], config["history_hour"], config["air_history_fields"], day))
        if index % 100 == 0 or index == len(all_days):
            print(f"City source selection {index}/{len(all_days)}", flush=True)
    for day, data in sorted(site_data.items()):
        for loc in locations:
            for code in selected[loc["adcode"]]:
                for hour in data[3]:
                    facts["air_station_recent_hour"].append(extract(data, code, loc["adcode"], hour, config["air_hour_fields"], day, True))
    del site_data
    weather_units = None
    for loc in locations:
        for year in sorted({day[:4] for day in all_days}):
            source_id = f"WEATHER_{year}_{loc['adcode']}"
            fields = ",".join(config["weather_fields"])
            end = config["end_date"] if year == config["end_date"][:4] else year + "-12-31"
            url = (f"https://archive-api.open-meteo.com/v1/archive?latitude={loc['latitude']}&longitude={loc['longitude']}"
                   f"&start_date={year}-01-01&end_date={end}&hourly={fields}&timezone=Asia%2FShanghai&wind_speed_unit=ms&models=era5")
            content = acquire(source_id, f"data/raw/weather/era5/{year}/{loc['adcode']}.json.gz", url)
            body = json.loads(content)
            assert body["timezone"] == "Asia/Shanghai" and body["utc_offset_seconds"] == 28800
            units = {f: body["hourly_units"][f] for f in config["weather_fields"]}
            if weather_units is None:
                weather_units = units
            assert units == weather_units
            hourly = body["hourly"]
            for f in config["weather_fields"]:
                assert len(hourly[f]) == len(hourly["time"])
            for i, stamp in enumerate(hourly["time"]):
                day = stamp[:10]
                targets = []
                if day in recent:
                    targets.append("weather_city_recent_hour")
                if day in history and int(stamp[11:13]) == config["history_hour"]:
                    targets.append("weather_city_history_snapshot")
                if not targets:
                    continue
                row = {"observation_time": stamp.replace("T", " ") + ":00", "city_code": loc["adcode"]}
                row.update({f: hourly[f][i] for f in config["weather_fields"]})
                row.update(grid_latitude=body["latitude"], grid_longitude=body["longitude"], source_file_id=source_id, source_hour_index=i)
                for target in targets:
                    facts[target].append(row.copy())
    tables, dictionary = [], []
    specs = []
    for name, rows in facts.items():
        rows.sort(key=lambda r: (r["observation_time"], r["city_code"], r.get("station_code", "")))
        specs.append((name + ".csv", rows, ["station_code" if "station" in name else "city_code", "observation_time"], "core"))
    calendar = [{"sample_date": day, "recent_city_hour": int(day in recent), "recent_station_hour": int(day in station_days),
                 "history_snapshot": int(day in history), "history_hour": config["history_hour"] if day in history else ""} for day in all_days]
    source_rows = [SOURCES[k] for k in sorted(SOURCES)]
    issue_rows = [{"issue_id": i, **issue} for i, issue in enumerate(ISSUES, 1)]
    specs.extend([("city_info.csv", city_rows, ["city_code"], "dimension"),
                  ("station_info.csv", station_rows, ["station_code"], "dimension"),
                  ("sample_calendar.csv", calendar, ["sample_date"], "sampling"),
                  ("source_files.csv", source_rows, ["source_file_id"], "lineage"),
                  ("source_issues.csv", issue_rows, ["issue_id"], "source_quality")])
    for name, rows, keys, role in specs:
        tables.append(write_table(name, rows, keys, role, config))
        for field in rows[0]:
            if name.startswith("air_") and field in config["air_history_fields"].values():
                raw = next(k for k, v in config["air_history_fields"].items() if v == field)
                unit = "1" if field == "aqi" else "mg/m3" if field in ("co", "co_24h") else "ug/m3"
                meaning = f"来源type={raw}原值；hour为发布小时，24h/8h字段沿用来源统计窗口；未重算，不等同日历日均值"
                value_type = "decimal (source text)"
            else:
                value_type, unit, meaning = MEANINGS[field]
            dictionary.append({"table_name": name, "field_name": field, "suggested_type": value_type, "unit": unit,
                               "meaning": meaning, "empty_meaning": "测量空值保留；整行缺指标查absent_source_types；整小时缺失不造行；其余不适用可空"})
    tables.append(write_table("field_dictionary.csv", dictionary, ["table_name", "field_name"], "dictionary", config))
    manifest = {"dataset_id": config["dataset_id"], "built_at": now(), "config_sha256": sha(CFG.read_bytes()),
                "script_sha256": sha(Path(__file__).read_bytes()), "location_config_sha256": sha((ROOT/"config/weather_locations.json").read_bytes()),
                "max_rows_per_table": config["max_rows_per_table"], "city_count": len(city_rows), "station_count": len(station_rows),
                "history_planned_days": len(history), "recent_planned_days": len(recent), "station_planned_days": len(station_days),
                "measurements_cleaned": False, "selection_and_pivot_performed": True, "daily_aggregation_performed": False,
                "weather_units_from_response": weather_units, "csv_encoding": "UTF-8 BOM", "csv_line_ending": "LF",
                "tables": tables, "csv_total_bytes": sum(t["bytes"] for t in tables),
                "limitations": ["31 selected capitals, 62 availability/centrality-selected fixed stations; not a national probability sample",
                                "History is every second day at 23:00, not calendar-day AQI or continuous hourly history",
                                "No annual compliance/clean-day percentage, causal policy evaluation or national station population inference",
                                "ERA5 grid reanalysis is not colocated station weather; static station historical validity is unverified",
                                "2026-03-01 AQI standards change; published AQI is retained, never silently recomputed",
                                "After authorized cleanup full original measurement files are absent; registry hashes are historical evidence, not an offline copy"]}
    save_json(OUT / "manifest.json", manifest)
    print(json.dumps({"tables": [{"file": t["file"], "rows": t["rows"]} for t in tables], "csv_total_bytes": manifest["csv_total_bytes"]}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
