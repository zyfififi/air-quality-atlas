#!/bin/bash
# VM9 controlled failure: independent test input, fails on purpose to prove downstream blocking
set -o pipefail
BATCH=${1:-aq_core_v2_20261210_e1f0f808c0ad}
TAG=${2:-02fail}
PROJ=/home/hadoop/air_quality_course
LOGDIR=$PROJ/runs/vm9_jobs
mkdir -p "$LOGDIR"
log(){ echo "[$(date '+%F %T')] [$TAG] $*" | tee -a "$LOGDIR/pipeline.log"; }
log "CONTROLLED FAILURE injected for demonstration; no data was modified"
log "expected rows 47895, simulated actual rows 0 (test-only input)"
exit 1