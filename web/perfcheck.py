# -*- coding: utf-8 -*-
r"""接口性能记录：对每个接口重复请求，输出 P50 / P95 与响应体积。

用法（先启动服务）：
    D:\shujuwajue\python.exe perfcheck.py [次数]
"""
import json
import math
import os
import statistics
from pathlib import Path
import sys
import time
import urllib.request

BASE = os.environ.get('AQ_TEST_BASE', 'http://127.0.0.1:5000').rstrip('/')
ENDPOINTS = [
    ("/api/meta", "元信息（批次、行数、模型）"),
    ("/api/overview", "31 城最新观测"),
    ("/api/provinces", "省级聚合"),
    ("/api/regions", "四大区域/南北/城市群聚合"),
    ("/api/city/110000", "单城 1,545 条小时序列"),
    ('/api/episodes?threshold=100&limit=2000&scope=city', '城市污染过程 337 段'),
    ('/api/episodes?threshold=100&limit=2000&scope=station', '站点污染过程 940 段'),
    ('/api/report', '官方月报、加权对比、防控案例'),
    ("/api/clusters", "聚类中心与分布"),
    ("/", "总览页 HTML"),
    ("/region", "区域对比页 HTML"),
]


def timed(path):
    start = time.perf_counter()
    with urllib.request.urlopen(BASE + path, timeout=60) as resp:
        body = resp.read()
        code = resp.status
    return (time.perf_counter() - start) * 1000, len(body), code


def main():
    rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    print("请求轮数：%d（首轮为冷启动，单独标注）\n" % rounds)
    print("%-34s %8s %8s %8s %8s %10s" % ("接口", "P50(ms)", "P95(ms)", "最大(ms)", "状态", "响应(KB)"))
    print("-" * 84)
    worst_p95 = 0.0
    rows = []
    for path, desc in ENDPOINTS:
        cold, _, _ = timed(path)          # 冷启动
        samples = []
        size = 0
        code = 200
        for _ in range(rounds):
            ms, size, code = timed(path)
            samples.append(ms)
        samples.sort()
        p50 = statistics.median(samples)
        p95 = samples[math.ceil(len(samples) * 0.95) - 1]
        mx = samples[-1]
        worst_p95 = max(worst_p95, p95)
        rows.append({"path": path, "desc": desc, "cold_ms": round(cold, 1),
                     "p50": round(p50, 1), "p95": round(p95, 1), "max": round(mx, 1),
                     "status": code, "kb": round(size / 1024, 1)})
        print("%-34s %8.1f %8.1f %8.1f %8d %10.1f" % (path, p50, p95, mx, code, size / 1024))
    print("-" * 84)
    print("最慢接口的 P95：%.1f ms；全部接口 P95 < 5000 ms：%s" %
          (worst_p95, "是" if worst_p95 < 5000 else "否"))
    out = Path(__file__).resolve().parent / "perf_result.json"
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"rounds": rounds, "rows": rows}, f, ensure_ascii=False, indent=1)
    print("已写出 %s" % out)


if __name__ == "__main__":
    main()
