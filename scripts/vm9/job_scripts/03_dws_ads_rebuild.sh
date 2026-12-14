#!/bin/bash
# VM9 job 03: rebuild one small ADS table into an isolated job-test Hive database
set -o pipefail
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:$PATH
source /etc/profile >/dev/null 2>&1
BATCH=${1:-aq_core_v2_20261210_e1f0f808c0ad}
TAG=${2:-03}
PROJ=/home/hadoop/air_quality_course
LOGDIR=$PROJ/runs/vm9_jobs
STAGE=$LOGDIR/stage/ads_city_latest_t
mkdir -p "$LOGDIR"
log(){ echo "[$(date '+%F %T')] [$TAG] $*" | tee -a "$LOGDIR/pipeline.log"; }

rm -rf "$LOGDIR/stage"
mkdir -p "$LOGDIR/stage"
log "rebuild ads_city_latest projection into air_quality_course_jobtest"
hive -e "
create database if not exists air_quality_course_jobtest;
drop table if exists air_quality_course_jobtest.ads_city_latest_t;
create table air_quality_course_jobtest.ads_city_latest_t stored as orc as
select city_code, observation_time, aqi, pm25, pm10, source_record_number, batch_id, run_id
from air_quality_course.ads_city_latest where batch_id='$BATCH';
insert overwrite local directory '$STAGE'
row format delimited fields terminated by '\t'
select city_code, observation_time, aqi, pm25, pm10, source_record_number, batch_id, run_id
from air_quality_course_jobtest.ads_city_latest_t;
" >>"$LOGDIR/hive_$TAG.log" 2>&1
rc=$?
if [ $rc -ne 0 ]; then log "FAIL hive rebuild rc=$rc"; tail -5 "$LOGDIR/hive_$TAG.log" | tee -a "$LOGDIR/pipeline.log"; exit 1; fi

files=$(ls "$STAGE" 2>/dev/null | wc -l)
lines=$(awk 'END{print NR}' "$STAGE"/* 2>/dev/null)
log "rebuilt staged_files=$files rows=$lines"
if [ "$lines" != "31" ]; then log "FAIL expected 31 rows got '$lines'"; exit 1; fi
log "dws/ads rebuild PASS"