# scripts —— 施工与检查脚本

数据准备、虚拟机施工和本机验收的**可复跑入口**。本机和虚拟机脚本按用途区分；此目录不作为数据副本。

## 按阶段分组

| 阶段 | 脚本 | 作用 |
|---|---|---|
| 数据准备 | `prepare_core_data.py`、`verify_core_data.py`、`verify_ods_fetch.py`、`draw_data_structure.py` | 从原始表生成 11 张正式 CSV、逐值复核、画数据结构图 |
| VM1—2 | `inspect_vm_environment.py`、`prepare_vm_step2.py`、`check_vm_step2.py` | 现场检查、设计落地、部署后校验 |
| VM3—4 | `run_vm_step34.py`、`vm34_cluster_prepare.py`、`vm34_ingest.py`、`vm34_prepare_smoke.py`、`check_vm_step34.py`、`vm34_*.sh` | 建 ODS 库表、上传、全量导入、冒烟与验收 |
| VM5—6 | `vm56_build.py`、`vm56_profile.py`、`vm56_verify.py`、`check_vm_step56.py`、`vm56_*.sh` | 5 张 DWD、13 张辅助表、3 张视图，逐值验收 |
| VM7 | `vm7_spec.py`、`vm7_build.py`、`vm7_verify.py`、`vm7_resume.py`、`check_vm_step7.py`、`vm7_*.sh` | 10 张 DWS/ADS，独立复算与串行施工 |
| VM8 | `vm8_ddl.py`、`vm8_export.py`、`vm8_load.py`、`vm8_verify.py`、`check_vm_step8.py` | 建 MySQL 表、DataX 同步、导出 gzip CSV、三方对账 |
| VM9 | `check_vm_step9.py`、`vm9/jobs/*.job`、`vm9/job_scripts/*.sh` | Azkaban 两条流程、三种执行场景 |
| 补充月度作业 | [`monthly_job/`](monthly_job/) | 70 期官方月报的独立 DWD/DWS 作业 |
| P8 | `check_p8.py` | 聚类结果回写 MySQL 的三段核对（schema / labels / join） |
| P10 | [check_p10_frozen.py](check_p10_frozen.py)、[check_p10_browser.py](check_p10_browser.py)、[check_doc_links.py](check_doc_links.py) | 固定批次溯源、可选 JS 冒烟、Chrome 与 Notebook 截图、文档链接。浏览器取证默认仅本机；`--supplement` 附加已存在的 Azkaban 执行历史及本机性能测试，不重跑作业。 |

## 用法示例

```sh
# 已配置原批次及账号的 VM master 上执行
python scripts/check_vm_step8.py
```

`check_vm_step*.py` 与 `check_p8.py` 是**只读检查**，不改数据；`prepare_*`/`run_*`/`vm*_build.py` 会实际建表或写入。

## 注意

- 算法、表名和调度顺序保留原课设实现。运行需要匹配的 Hadoop、Hive、DataX、MySQL 和 Azkaban 环境、原始输入及批次证据；不把静态样例作为 ETL 的替代输入。脚本中的 `/home/hadoop/air_quality_course` 与节点名是课设部署布局，换环境先适配。
- MySQL 同步／查库使用 `AQ_DB_USER`、`AQ_DB_PASS`，管理操作使用 `AQ_MYSQL_ADMIN_USER`、`AQ_MYSQL_ADMIN_PASS`。将值保存在运行进程的私有配置中；DataX 需要的临时 JSON 由脚本生成，不放进项目。VM Python 脚本和 [vm_mysql.py](vm_mysql.py) 一并部署。
- Azkaban 从 `vm9/jobs/` 取 `.job`，从 `vm9/job_scripts/` 取脚本并按 `.job` 路径放到 `scripts/` 下再打包；账号配置注入 executor 进程环境。不要把包含密码的 JSON、作业日志或原历史 ZIP 放入版本库。
- P10 的可选执行历史核对从进程环境读取 `AQ_AZKABAN_URL`、`AQ_AZKABAN_USER`、`AQ_AZKABAN_PASS`，只查已有批次；静态演示不使用这些配置。
