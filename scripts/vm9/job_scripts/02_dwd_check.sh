#!/bin/bash
# VM9 job 02: DWD row count and unique-key check
set -o pipefail
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:$PATH
source /etc/profile >/dev/null 2>&1
BATCH=${1:-aq_core_v2_20261210_e1f0f808c0ad}
TAG=${2:-02}
PROJ=/home/hadoop/air_quality_course
LOGDIR=$PROJ/runs/vm9_jobs
mkdir -p "$LOGDIR"
log(){ echo "[$(date '+%F %T')] [$TAG] $*" | tee -a "$LOGDIR/pipeline.log"; }

hscalar(){ hive -S -e "$1" 2>>"$LOGDIR/hive_$TAG.err" | grep -E '^[0-9]+$' | tail -1; }

log "dwd check start"
rows=$(hscalar "select count(*) from air_quality_course.dwd_air_city_recent_hour where batch_id='$BATCH';")
dup=$(hscalar "select count(*) from (select city_code, observation_time from air_quality_course.dwd_air_city_recent_hour where batch_id='$BATCH' group by city_code, observation_time having count(*)>1) t;")
log "dwd_city_recent_rows=$rows duplicate_keys=$dup"
if [ "$rows" != "47895" ]; then log "FAIL expected 47895 got '$rows'"; exit 1; fi
if [ "$dup" != "0" ]; then log "FAIL duplicate keys '$dup'"; exit 1; fi
log "dwd check PASS"