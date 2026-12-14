"""Verify final tables. --against-original compares every selected measurement before cleanup.

Without that switch this performs an offline final-package integrity and relational check.
"""
import argparse
from collections import Counter, defaultdict
import csv
import datetime as dt
import gzip
import hashlib
import io
import json
from pathlib import Path
import sys

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data_finally"


def digest(content):
    return hashlib.sha256(content).hexdigest()


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--against-original", action="store_true")
    args = parser.parse_args()
    manifest = load(OUT / "manifest.json")
    config = load(ROOT / "config/final_dataset.json")
    assert digest((ROOT / "config/final_dataset.json").read_bytes()) == manifest["config_sha256"]
    assert digest((ROOT / "config/weather_locations.json").read_bytes()) == manifest["location_config_sha256"]
    assert digest((ROOT / "scripts/prepare_core_data.py").read_bytes()) == manifest["script_sha256"]
    tables, checks = {}, []
    for spec in manifest["tables"]:
        path = OUT / spec["file"]
        content = path.read_bytes()
        assert content.startswith(b"\xef\xbb\xbf") and b"\r" not in content, path
        assert digest(content) == spec["sha256"] and len(content) == spec["bytes"], path
        parsed = list(csv.reader(io.StringIO(content.decode("utf-8-sig"))))
        columns = parsed[0]
        assert len(columns) == len(set(columns)) == spec["columns"]
        assert all(len(row) == len(columns) for row in parsed[1:]), path
        rows = [dict(zip(columns, row)) for row in parsed[1:]]
        assert len(rows) == spec["rows"] <= 50000
        keys = [tuple(row[k] for k in spec["primary_key"]) for row in rows]
        assert len(keys) == len(set(keys)) and all(all(v for v in key) for key in keys)
        assert {c: sum(r[c] == "" for r in rows) for c in columns} == spec["empty_cells"]
        tables[spec["file"]] = rows
        checks.append({"file": spec["file"], "rows": len(rows), "sha256": spec["sha256"]})
    actual = {p.name for p in OUT.glob("*.csv")}
    assert actual == set(tables), ("Unexpected obsolete CSVs", actual - set(tables))
    cities = {r["city_code"]: r for r in tables["city_info.csv"]}
    stations = {r["station_code"]: r for r in tables["station_info.csv"]}
    sources = {r["source_file_id"]: r for r in tables["source_files.csv"]}
    calendar = {r["sample_date"]: r for r in tables["sample_calendar.csv"]}
    assert len(cities) == 31 and len(stations) == 62
    assert Counter(r["city_code"] for r in stations.values()) == Counter({c: 2 for c in cities})
    recent_weather = {(r["city_code"], r["observation_time"]) for r in tables["weather_city_recent_hour.csv"]}
    history_weather = {(r["city_code"], r["observation_time"]) for r in tables["weather_city_history_snapshot.csv"]}
    # Planned coverage is derived separately from dates, not copied from fact counts.
    start = dt.date.fromisoformat(config["history_start"])
    stop = dt.date.fromisoformat(config["end_date"])
    expected_history = {str(start + dt.timedelta(days=i)) for i in range(0, (stop-start).days+1, config["history_step_days"])}
    assert {r["sample_date"] for r in calendar.values() if r["history_snapshot"] == "1"} == expected_history
    assert len(recent_weather) == 31 * 65 * 24 and len(history_weather) == 31 * len(expected_history)
    comparisons = Counter()
    grouped = defaultdict(list)
    for name, rows in tables.items():
        if name.startswith(("air_", "weather_")):
            for row in rows:
                stamp = dt.datetime.strptime(row["observation_time"], "%Y-%m-%d %H:%M:%S")
                day = str(stamp.date())
                assert row["city_code"] in cities and row["source_file_id"] in sources and day in calendar
                if "history" in name:
                    assert day in expected_history and stamp.hour == 23
                else:
                    window_start = config["station_start"] if "station" in name else config["recent_start"]
                    assert window_start <= day <= config["end_date"]
                if "station" in name:
                    assert stations[row["station_code"]]["city_code"] == row["city_code"]
                if name.startswith("air_"):
                    weather = history_weather if "history" in name else recent_weather
                    assert (row["city_code"], row["observation_time"]) in weather
                grouped[row["source_file_id"]].append((name, row))
    for row in tables["source_issues.csv"]:
        assert row["source_file_id"] in sources
    for row in stations.values():
        assert row["metadata_source_file_id"] in sources
    dictionary_keys = {(r["table_name"], r["field_name"]) for r in tables["field_dictionary.csv"]}
    for name, rows in tables.items():
        if name != "field_dictionary.csv":
            assert all((name, field) in dictionary_keys for field in rows[0]), name
    if args.against_original:
        for i, (source_id, source) in enumerate(sources.items(), 1):
            references = grouped.get(source_id, [])
            path = ROOT / source["original_project_path"]
            stored = path.read_bytes()
            original = gzip.decompress(stored) if path.suffix == ".gz" else stored
            assert digest(original) == source["sha256_original"]
            if source["sha256_stored_at_acquisition"]:
                assert digest(stored) == source["sha256_stored_at_acquisition"]
            if source_id == "STATION_DICTIONARY":
                original_stations = {s["station_code"]: s for s in csv.DictReader(io.StringIO(original.decode("utf-8-sig")))}
                for code, station in stations.items():
                    original_station = original_stations[code]
                    assert station["station_name"] == original_station["station_name"]
                    assert station["longitude"] == original_station["lon"] and station["latitude"] == original_station["lat"]
                continue
            if source_id.startswith("AIR_"):
                lines = list(csv.reader(io.StringIO(original.decode("utf-8-sig"))))
                header = lines[0]
                source_rows = {(int(row[1]), row[2]): row for row in lines[1:]}
                day_stamp = source_id.rsplit("_", 1)[1]
                source_day = f"{day_stamp[:4]}-{day_stamp[4:6]}-{day_stamp[6:]}"
                source_hours = {h for h, _ in source_rows}
                expected_keys = set()
                if source_id.startswith("AIR_SITES_"):
                    for code in stations:
                        for hour in source_hours:
                            expected_keys.add(("air_station_recent_hour.csv", code, f"{source_day} {hour:02d}:00:00"))
                else:
                    for code in cities:
                        if config["recent_start"] <= source_day <= config["end_date"]:
                            for hour in source_hours:
                                expected_keys.add(("air_city_recent_hour.csv", code, f"{source_day} {hour:02d}:00:00"))
                        if source_day in expected_history and 23 in source_hours:
                            expected_keys.add(("air_city_history_snapshot.csv", code, f"{source_day} 23:00:00"))
                actual_keys = {(name, row.get("station_code") or row["city_code"], row["observation_time"]) for name, row in references}
                assert actual_keys == expected_keys, (source_id, "source coverage mismatch")
                for name, row in references:
                    entity = row.get("station_code") or cities[row["city_code"]]["city_name"]
                    column = int(row["source_column_number"]) - 1
                    assert header[column] == entity and header.count(entity) == 1
                    fields = config["air_history_fields"] if "history" in name else config["air_hour_fields"]
                    hour = int(row["observation_time"][11:13])
                    missing = []
                    for raw, field in fields.items():
                        original_row = source_rows.get((hour, raw))
                        if original_row is None:
                            missing.append(raw)
                        expected = original_row[column] if original_row and column < len(original_row) else ""
                        assert row[field] == expected, (name, entity, row["observation_time"], field)
                        comparisons["air_cells_including_missing"] += 1
                    assert row["absent_source_types"] == ";".join(missing)
                    short = any(len(r) != len(header) for (h, _), r in source_rows.items() if h == hour)
                    assert int(row["source_hour_has_short_row"]) == int(short)
            else:
                body = json.loads(original)
                for name, row in references:
                    index = int(row["source_hour_index"])
                    assert body["hourly"]["time"][index].replace("T", " ") + ":00" == row["observation_time"]
                    for field in config["weather_fields"]:
                        original_value = body["hourly"][field][index]
                        expected = "" if original_value is None else str(original_value)
                        assert row[field] == expected, (name, source_id, index, field)
                        comparisons["weather_cells"] += 1
                    assert row["grid_latitude"] == str(body["latitude"]) and row["grid_longitude"] == str(body["longitude"])
            if i % 200 == 0:
                print(f"Independent source verification {i}/{len(sources)}", flush=True)
    reference_files_verified = 0
    for meta_path in (ROOT / "data/reference").rglob("*.meta.json"):
        reference_path = Path(str(meta_path)[:-len(".meta.json")])
        assert digest(reference_path.read_bytes()) == load(meta_path)["sha256_original"], reference_path
        reference_files_verified += 1
    source_evidence = ROOT / "data/manifests/final_source_validation.json"
    if not args.against_original and source_evidence.exists():
        previous = load(source_evidence)
        assert previous["against_original"] and previous["tables"] == checks, "Source evidence does not match final tables"
    cleanup_path = ROOT / "data/manifests/cleanup_record.json"
    cleanup_verified = False
    if not args.against_original and cleanup_path.exists():
        cleanup = load(cleanup_path)
        assert cleanup["status"] == "completed", "Cleanup is unfinished"
        assert digest((ROOT/cleanup["deleted_file_inventory"]).read_bytes()) == cleanup["deleted_file_inventory_sha256"]
        assert not (ROOT/"data/raw").exists()
        cleanup_verified = True
    report = {"verified_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds"),
              "status": "passed_with_declared_sampling_and_source_limitations", "against_original": args.against_original,
              "tables": checks, "all_tables_under_50000": True, "csv_shape_keys_foreign_keys_hashes": "passed",
              "reference_original_files_verified": reference_files_verified, "cleanup_verified": cleanup_verified,
              "weather_join_coverage": "passed", "source_value_comparisons": dict(comparisons),
              "fact_core_empty_cells": {name: sum(r[f] == "" for r in rows for f in ("aqi", "pm25", "pm10", "so2", "no2", "o3", "co"))
                                        for name, rows in tables.items() if name.startswith("air_")}}
    target = ROOT / "data/manifests" / ("final_source_validation.json" if args.against_original else "final_package_validation.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if not args.against_original:
        inventory_path = ROOT / "data/manifests/project_file_inventory.json"
        entries = []
        for path in sorted(ROOT.rglob("*")):
            if not path.is_file() or path == inventory_path or path.name.startswith("~$") or any(p in (".git", "__pycache__") for p in path.parts):
                continue
            entries.append({"path": path.relative_to(ROOT).as_posix(), "bytes": path.stat().st_size,
                            "sha256": digest(path.read_bytes())})
        inventory = {"generated_at": report["verified_at"], "files": len(entries), "total_bytes_excluding_self": sum(e["bytes"] for e in entries),
                     "excludes": ["this inventory itself", ".git", "__pycache__", "Office temporary locks prefixed ~$"], "entries": entries}
        inventory_path.write_text(json.dumps(inventory, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
