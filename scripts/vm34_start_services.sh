#!/bin/bash
# Per-node, bounded teaching-cluster heaps. Does not format or initialize metadata.
# Run on each node with 'base', then slave1/master 'namenode', then 'yarn'.
set -eo pipefail
source /etc/profile >/dev/null 2>&1
node=$(hostname | tr '[:upper:]' '[:lower:]')
hdfs=/usr/local/hadoop/bin/hdfs
yarn=/usr/local/hadoop/bin/yarn
case "${1:-}" in
  base)
    ZK_SERVER_HEAP=64 /usr/local/zookeeper-3.8.0/bin/zkServer.sh start
    HDFS_JOURNALNODE_OPTS='-Xms32m -Xmx64m -Duser.timezone=Asia/Shanghai' HADOOP_HEAPSIZE_MAX=64 "$hdfs" --daemon start journalnode
    ;;
  namenode)
    if [[ "$node" == master || "$node" == slave1 ]]; then
      HDFS_NAMENODE_OPTS='-Xms64m -Xmx128m -Duser.timezone=Asia/Shanghai' HADOOP_HEAPSIZE_MAX=128 "$hdfs" --daemon start namenode
      HDFS_ZKFC_OPTS='-Xms16m -Xmx48m -Duser.timezone=Asia/Shanghai' HADOOP_HEAPSIZE_MAX=48 "$hdfs" --daemon start zkfc
    fi
    ;;
  datanode)
    if [[ "$node" == slave1 || "$node" == slave2 ]]; then
      HDFS_DATANODE_OPTS='-Xms32m -Xmx96m -Duser.timezone=Asia/Shanghai' HADOOP_HEAPSIZE_MAX=96 "$hdfs" --daemon start datanode
    fi
    ;;
  yarn)
    if [[ "$node" == master || "$node" == slave1 ]]; then
      YARN_RESOURCEMANAGER_OPTS='-Xms32m -Xmx96m -Duser.timezone=Asia/Shanghai' YARN_HEAPSIZE=96 "$yarn" --daemon start resourcemanager
    fi
    if [[ "$node" == slave1 || "$node" == slave2 ]]; then
      YARN_NODEMANAGER_OPTS='-Xms32m -Xmx96m -Duser.timezone=Asia/Shanghai' YARN_HEAPSIZE=96 "$yarn" --daemon start nodemanager
    fi
    ;;
  *) echo 'Usage: bash vm34_start_services.sh base|namenode|datanode|yarn'; exit 2;;
esac
