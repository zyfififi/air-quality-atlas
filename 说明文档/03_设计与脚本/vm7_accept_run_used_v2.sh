#!/bin/bash
# Run only after the candidate's independent all-cell validation passed.
set -eo pipefail
source /etc/profile >/dev/null 2>&1
export TZ=Asia/Shanghai HADOOP_HEAPSIZE=256 HADOOP_HEAPSIZE_MAX=256
export HADOOP_CLIENT_OPTS='-Xmx256m -Duser.timezone=Asia/Shanghai'
project_root=/home/hadoop/air_quality_course
cd "$project_root"
run_root=$(python -c "import json;print(json.load(open('$project_root/metadata/vm7_candidate.json'))['run_root'])")
test -f "$run_root/validation.json"
if [[ -e "$run_root/logs/acceptance.out" ]]; then echo 'Preserve previous acceptance log'; exit 2; fi
exec >"$run_root/logs/acceptance.out" 2>&1
echo "VM7_ACCEPTANCE_START $(date -Is)"
python scripts/check_vm_step7.py --section publish
for section in contract evidence hdfs; do
  echo "CHECK_START=$section $(date -Is)"
  python scripts/check_vm_step7.py --section "$section"
  echo "CHECK_EXIT=$section:0 $(date -Is)"
done
for section in schema metrics lineage; do
  echo "CHECK_START=$section $(date -Is)"
  bash scripts/vm7_catalog.sh "$section"
  echo "CHECK_EXIT=$section:0 $(date -Is)"
done
echo "VM7_ACCEPTANCE_ALL=PASS $(date -Is)"
