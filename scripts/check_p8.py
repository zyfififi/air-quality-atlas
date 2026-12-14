#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""P8 read-only check: clustering results written back into MySQL air_quality_ml."""
from __future__ import print_function
import sys, os, io, json, hashlib
from vm_mysql import mysql

PROJECT = "/home/hadoop/air_quality_course"
P8_DIR = os.path.join(PROJECT, "export", "p8")
METRICS = os.path.join(P8_DIR, "模型指标.json")
DB_ML = "air_quality_ml"
DB_APP = "air_quality_app"


def q(sql):
    rc, out, _ = mysql(sql, admin=True)
    if rc:
        raise SystemExit("MySQL query failed; check VM credential settings.")
    return [l for l in out.splitlines() if l.strip()]


def section_schema():
    ok = True
    tables = q("select table_name from information_schema.tables where table_schema='%s' order by table_name;" % DB_ML)
    print("TABLES=%s" % ",".join(tables))
    ok = ok and set(tables) >= {"ml_model_version", "ml_cluster_center", "ml_cluster_label"}
    ver = q("select model_version,n_clusters,n_model_rows,silhouette,ari_mean from %s.ml_model_version;" % DB_ML)
    print("MODEL_VERSION=%s" % (",".join(ver) if ver else "none"))
    ok = ok and bool(ver)
    cent = q("select cluster_id,samples,aqi_mean from %s.ml_cluster_center order by cluster_id;" % DB_ML)
    print("CENTER_ROWS=%d" % len(cent))
    for line in cent:
        print("  " + line)
    ok = ok and len(cent) == 4
    print("P8_SCHEMA_CHECK=%s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


def section_labels():
    ok = True
    rows = q("select count(*), count(distinct city_code), count(distinct cluster_id) from %s.ml_cluster_label;" % DB_ML)[0].split("\t")
    print("LABEL_ROWS=%s CITIES=%s CLUSTERS=%s" % tuple(rows))
    metrics = json.load(io.open(METRICS, encoding="utf-8"))
    ok = ok and int(rows[0]) == metrics["n_model_rows"]
    ok = ok and int(rows[1]) == 31 and int(rows[2]) == metrics["n_clusters"]
    per = q("select cluster_id,count(*) from %s.ml_cluster_label group by cluster_id order by cluster_id;" % DB_ML)
    got = dict()
    for line in per:
        cid, n = line.split("\t")
        got[int(cid)] = int(n)
        print("  cluster %s: %d" % (cid, int(n)))
    expect = dict((int(k), v) for k, v in metrics["cluster_sizes"].items())
    ok = ok and got == expect
    print("SIZE_MATCH=%s" % ("YES" if got == expect else "NO"))
    print("P8_LABEL_CHECK=%s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


def section_join():
    ok = True
    unmatched = q("select count(*) from %s.ml_cluster_label l left join %s.ads_city_hour f "
                  "on l.city_code=f.city_code and l.observation_time=f.observation_time "
                  "where f.city_code is null;" % (DB_ML, DB_APP))[0]
    print("UNMATCHED_FACT_ROWS=%s" % unmatched)
    ok = ok and unmatched == "0"
    sample = q("select l.city_code,l.observation_time,l.cluster_id,l.cluster_name "
               "from %s.ml_cluster_label l order by l.observation_time limit 3;" % DB_ML)
    print("-- sample labels --")
    for line in sample:
        sys.stdout.write("  " + line.encode("utf-8", "replace") + "\n")
    overlap = q("select count(*) from %s.ml_cluster_label where observation_time between '2026-10-01' and '2026-12-04 23:00:00';" % DB_ML)[0]
    print("IN_WINDOW=%s" % overlap)
    ok = ok and int(overlap) == 47766
    print("P8_JOIN_CHECK=%s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    if len(sys.argv) >= 3:
        sec = sys.argv[2]
        if sec == "schema":
            sys.exit(section_schema())
        if sec == "labels":
            sys.exit(section_labels())
        if sec == "join":
            sys.exit(section_join())
    print("usage: check_p8.py --section {schema,labels,join}")
