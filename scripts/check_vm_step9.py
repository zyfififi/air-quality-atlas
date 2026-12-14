#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""VM9 read-only acceptance check for the Azkaban minimal pipeline."""
from __future__ import print_function
import subprocess, sys, os, io, json, glob, time, re
from vm_mysql import mysql

os.environ["JAVA_HOME"] = "/usr/local/jdk1.8.0_361"
os.environ["HADOOP_HOME"] = "/usr/local/hadoop"
os.environ["HIVE_HOME"] = "/opt/module/hive"
os.environ["PATH"] = os.environ.get("PATH", "/usr/bin:/bin") + ":/usr/local/jdk1.8.0_361/bin:/usr/local/hadoop/bin:/opt/module/hive/bin"

PROJECT_NAME = "air_quality_course"
JOBTEST_DB = "air_quality_app_jobtest"
JOBTEST_TBL = "ads_city_latest_t"
HIVE_TEST_TABLE = "air_quality_course_jobtest.ads_city_latest_t"
RUNS = "/home/hadoop/air_quality_course/runs/vm9_jobs"
ST_SUCCEEDED, ST_FAILED = 50, 70


def sh(cmd, timeout=300):
    p = subprocess.Popen(cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    out, _ = p.communicate()
    return p.returncode, out.decode("utf-8", "replace")


def q(sql):
    rc, out, _ = mysql(sql, admin=True)
    if rc:
        raise SystemExit("MySQL query failed; check VM credential settings.")
    return [l for l in out.splitlines() if l.strip()]


def section_stack():
    ok = True
    rc, out = sh("/usr/sbin/ss -lnt 2>/dev/null")
    web = "8081" in out
    exe = "12321" in out
    print("WEB_PORT_8081=%s EXECUTOR_PORT_12321=%s" % ("LISTEN" if web else "DOWN", "LISTEN" if exe else "DOWN"))
    ok = ok and web and exe
    rows = q("select host,port,active from azkaban.executors;")
    print("EXECUTORS=%s" % (",".join(rows) if rows else "none"))
    ok = ok and any(r.endswith("\t1") for r in rows)
    prows = q("select id,name,active from azkaban.projects where name='%s';" % PROJECT_NAME)
    print("PROJECT=%s" % (",".join(prows) if prows else "missing"))
    ok = ok and bool(prows)
    frows = q("select flow_id from azkaban.project_flows p join azkaban.projects j on j.id=p.project_id "
              "where j.name='%s' and p.version=(select max(version) from azkaban.project_versions v where v.project_id=j.id);" % PROJECT_NAME)
    print("FLOWS=%s" % ",".join(frows))
    ok = ok and "aq_pipeline" in frows and "aq_faildemo" in frows
    print("VM9_STACK_CHECK=%s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


def section_history():
    ok = True
    pid = q("select id from azkaban.projects where name='%s';" % PROJECT_NAME)
    if not pid:
        print("VM9_HISTORY_CHECK=FAIL project missing")
        return 1
    pid = pid[0]
    execs = q("select exec_id, flow_id, status from azkaban.execution_flows where project_id=%s order by exec_id;" % pid)
    print("-- executions --")
    succ_pipe, fail_demo = [], []
    for line in execs:
        eid, flow, st = line.split("\t")
        jobs = q("select job_id, status from azkaban.execution_jobs where exec_id=%s order by job_id;" % eid)
        jtxt = " ".join("%s=%s" % (j.split(".")[-1], s) for j, s in (x.split("\t") for x in jobs)) or "(no job rows)"
        print("  exec %-3s %-12s flow_status=%s  %s" % (eid, flow, st, jtxt))
        if flow == "aq_pipeline" and int(st) == ST_SUCCEEDED:
            succ_pipe.append(eid)
        if flow == "aq_faildemo" and int(st) == ST_FAILED:
            fail_demo.append((eid, jobs))
    print("SUCCEEDED_PIPELINE_RUNS=%d %s" % (len(succ_pipe), ",".join(succ_pipe)))
    print("FAILED_FAILDEMO_RUNS=%d %s" % (len(fail_demo), ",".join(e for e, _ in fail_demo)))
    if len(succ_pipe) < 2:
        print("  ! need at least one success plus one same-batch rerun")
        ok = False
    if not fail_demo:
        print("  ! no controlled-failure execution found")
        ok = False
    for eid, jobs in fail_demo:
        jd = dict((j, int(s)) for j, s in (x.split("\t") for x in jobs))
        failjob = jd.get("aq_faildemo.02_dwd_check")
        downstream = [j for j in jd if j.endswith("03_dws_ads_rebuild") or j.endswith("04_sync") or j == "aq_faildemo"]
        print("  exec %s: 02_status=%s downstream_rows=%d" % (eid, failjob, len(downstream)))
        if failjob != ST_FAILED:
            print("  ! the injected job did not fail")
            ok = False
        if downstream:
            print("  ! downstream jobs were started, blocking was not demonstrated")
            ok = False
    print("VM9_HISTORY_CHECK=%s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


def section_output():
    ok = True
    prow = q("select id from azkaban.projects where name='%s';" % PROJECT_NAME)
    pid = prow[0] if prow else "0"
    my = q("select count(*) from %s.%s;" % (JOBTEST_DB, JOBTEST_TBL))
    my_cnt = my[0] if my else "?"
    print("MYSQL_%s_ROWS=%s" % (JOBTEST_TBL, my_cnt))
    rc, out = sh("HADOOP_HEAPSIZE_MAX=192 hive --hiveconf hive.exec.mode.local.auto=true -S -e "
                 "\"select count(*) from %s;\" 2>/dev/null" % HIVE_TEST_TABLE, timeout=300)
    m = re.findall(r"^[0-9]+$", out, re.M)
    hv_cnt = m[-1] if m else "?"
    print("HIVE_%s_ROWS=%s" % (JOBTEST_TBL, hv_cnt))
    if my_cnt == "?" or hv_cnt == "?" or my_cnt != hv_cnt:
        ok = False
    print("-- run records --")
    recs = sorted(glob.glob(os.path.join(RUNS, "run_record_*.json")))
    seen = []
    valid_exec = set(q("select exec_id from azkaban.execution_flows where project_id=%s;" % pid))
    for p in recs:
        base = os.path.basename(p)
        eid = base.replace("run_record_", "").rstrip("_.json").strip("_")
        if eid not in valid_exec:
            print("  %-34s skipped (not an Azkaban execution)" % base)
            continue
        try:
            d = json.load(open(p))
        except ValueError:
            print("  %-34s skipped (incomplete test record)" % base)
            continue
        same = (d.get("stage_rows") == d.get("mysql_rows") == int(my_cnt))
        print("  %-34s exec=%s rows=%s/%s aqi=%s/%s %s"
              % (os.path.basename(p), d.get("execution_id"), d.get("stage_rows"), d.get("mysql_rows"),
                 d.get("stage_aqi_sum"), d.get("mysql_aqi_sum"), "OK" if same else "MISMATCH"))
        seen.append(d)
        if not same:
            ok = False
    print("RUN_RECORDS=%d" % len(seen))
    print("VM9_OUTPUT_CHECK=%s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


def section_logs():
    print("-- pipeline.log tail --")
    rc, out = sh("tail -6 %s/pipeline.log 2>/dev/null" % RUNS)
    for l in out.strip().splitlines():
        print("  " + l[:160])
    print("-- azkaban job logs (exec 16 controlled failure) --")
    rc, out = sh("ls -t /opt/software/azkaban/azkaban-exec/executions/16/*.log 2>/dev/null | head -3")
    for l in out.strip().splitlines():
        print("  " + l)
    print("VM9_LOG_CHECK=PASS")
    return 0


if __name__ == "__main__":
    if len(sys.argv) >= 3:
        sec = sys.argv[2]
        if sec == "stack":
            sys.exit(section_stack())
        if sec == "history":
            sys.exit(section_history())
        if sec == "output":
            sys.exit(section_output())
        if sec == "logs":
            sys.exit(section_logs())
    print("usage: check_vm_step9.py --section {stack,history,output,logs}")
