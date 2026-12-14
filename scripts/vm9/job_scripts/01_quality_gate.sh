#!/bin/bash
# VM9 job 01: quality gate on the accepted VM5 evidence
set -o pipefail
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:$PATH
source /etc/profile >/dev/null 2>&1
BATCH=${1:-aq_core_v2_20261210_e1f0f808c0ad}
TAG=${2:-01}
PROJ=/home/hadoop/air_quality_course
LOGDIR=$PROJ/runs/vm9_jobs
mkdir -p "$LOGDIR"
log(){ echo "[$(date '+%F %T')] [$TAG] $*" | tee -a "$LOGDIR/pipeline.log"; }

hscalar(){ hive -S -e "$1" 2>>"$LOGDIR/hive_$TAG.err" | grep -E '^[0-9]+$' | tail -1; }

log "quality gate start batch=$BATCH"
rec=$(hscalar "select count(*) from air_quality_course.dq_record_issue;")
mis=$(hscalar "select count(*) from air_quality_course.dq_missing_observation;")
log "record_issue_rows=$rec missing_observation_keys=$mis"
if [ "$rec" != "32502" ]; then log "FAIL record_issue_rows expected 32502 got '$rec'"; exit 1; fi
if [ "$mis" != "775" ]; then log "FAIL missing_observation_keys expected 775 got '$mis'"; exit 1; fi
log "quality gate PASS"