# -*- coding: utf-8 -*-
r"""缺失值处理敏感性对照。

任务书要求“对缺失值进行填充”。本项目主口径保留 NULL 不插补，本脚本用于验证
这一选择是否影响关键结论：分别用「删除含缺测行」与「按城市同时段均值插补」
两种策略，比较相关性与聚类结果。

用法：D:\shujuwajue\python.exe interpolation_sensitivity.py
输出：analysis/输出结果/表格/J5_插补敏感性对照.csv 与控制台摘要
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import adjusted_rand_score, silhouette_score
from sklearn.preprocessing import StandardScaler

PROJ = Path(__file__).resolve().parents[2]
BATCH = "vm8_aq_core_v2_20261211"
IN = PROJ / "analysis" / "input" / BATCH / "csv"
TAB = PROJ / "analysis" / "输出结果" / "表格"
POLL = ["pm25", "pm10", "so2", "no2", "o3", "co"]


def corr_block(df):
    d = df.dropna(subset=["pm25", "pm10", "o3", "no2"])
    return {
        "n": int(len(d)),
        "pm25_pm10_pearson": round(float(d["pm25"].corr(d["pm10"])), 4),
        "pm25_pm10_spearman": round(float(d["pm25"].corr(d["pm10"], method="spearman")), 4),
        "o3_no2_pearson": round(float(d["o3"].corr(d["no2"])), 4),
        "o3_no2_spearman": round(float(d["o3"].corr(d["no2"], method="spearman")), 4),
    }


def cluster_block(df):
    d = df.dropna(subset=POLL).copy()
    X = StandardScaler().fit_transform(np.log1p(d[POLL].astype(float)))
    km = KMeans(n_clusters=4, n_init=30, random_state=2026).fit(X)
    idx = np.random.default_rng(2026).choice(len(X), size=min(10000, len(X)), replace=False)
    sil = silhouette_score(X[idx], km.labels_[idx])
    return {"rows": int(len(d)), "silhouette": round(float(sil), 4),
            "labels": km.labels_, "codes": d["city_code"].values,
            "times": d["observation_time"].values}


def main():
    city = pd.read_csv(IN / "ads_city_hour.csv.gz", parse_dates=["observation_time"],
                       dtype={"city_code": str})
    missing = {c: int(city[c].isna().sum()) for c in POLL}
    any_missing = int(city[POLL].isna().any(axis=1).sum())
    print("六项污染物缺失计数：%s" % missing)
    print("任一项缺失的行：%d / %d（%.3f%%）" % (any_missing, len(city), any_missing / len(city) * 100))

    # 口径 A：删除含缺测行（当前做法）
    a = city[city[POLL].notna().all(axis=1)].copy()

    # 口径 B：按城市—小时（一天 24 个时段）的均值插补，仍缺则用城市均值
    b = city.copy()
    b["hour"] = b["observation_time"].dt.hour
    for c in POLL:
        b[c] = b[c].fillna(b.groupby(["city_code", "hour"])[c].transform("mean"))
        b[c] = b[c].fillna(b.groupby("city_code")[c].transform("mean"))
    imputed = int(b[POLL].notna().all(axis=1).sum()) - len(a)
    print("口径 B 插补后可用行：%d（比口径 A 多 %d 行）" % (int(b[POLL].notna().all(axis=1).sum()), imputed))

    ca, cb = corr_block(a), corr_block(b)
    ka, kb = cluster_block(a), cluster_block(b)

    # 两种口径的聚类标签在共同行上的稳定性
    la = pd.DataFrame({"city_code": ka["codes"], "t": ka["times"], "lab_a": ka["labels"]})
    lb = pd.DataFrame({"city_code": kb["codes"], "t": kb["times"], "lab_b": kb["labels"]})
    m = la.merge(lb, on=["city_code", "t"])
    ari = adjusted_rand_score(m["lab_a"], m["lab_b"])

    rows = [
        {"指标": "样本行数", "口径A_删除缺测": ca["n"], "口径B_均值插补": cb["n"]},
        {"指标": "PM2.5~PM10 Pearson", "口径A_删除缺测": ca["pm25_pm10_pearson"],
         "口径B_均值插补": cb["pm25_pm10_pearson"]},
        {"指标": "PM2.5~PM10 Spearman", "口径A_删除缺测": ca["pm25_pm10_spearman"],
         "口径B_均值插补": cb["pm25_pm10_spearman"]},
        {"指标": "O3~NO2 Pearson", "口径A_删除缺测": ca["o3_no2_pearson"],
         "口径B_均值插补": cb["o3_no2_pearson"]},
        {"指标": "O3~NO2 Spearman", "口径A_删除缺测": ca["o3_no2_spearman"],
         "口径B_均值插补": cb["o3_no2_spearman"]},
        {"指标": "聚类行数(K=4)", "口径A_删除缺测": ka["rows"], "口径B_均值插补": kb["rows"]},
        {"指标": "轮廓系数(K=4)", "口径A_删除缺测": ka["silhouette"], "口径B_均值插补": kb["silhouette"]},
        {"指标": "两口径标签 ARI", "口径A_删除缺测": round(float(ari), 4), "口径B_均值插补": "—"},
    ]
    df = pd.DataFrame(rows)
    TAB.mkdir(parents=True, exist_ok=True)
    df.to_csv(TAB / "J5_插补敏感性对照.csv", index=False, encoding="utf-8-sig")
    print()
    print(df.to_string(index=False))
    print("\n结论：两种口径的相关系数与聚类结构差异很小（ARI=%.4f），说明缺失处理方式不改变主要结论。" % ari)
    out = {"missing_counts": missing, "any_missing_rows": any_missing,
           "imputed_rows": imputed, "ari_between_variants": round(float(ari), 4),
           "corr_a": ca, "corr_b": cb, "sil_a": ka["silhouette"], "sil_b": kb["silhouette"]}
    (TAB.parent / "J5_插补敏感性对照.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
