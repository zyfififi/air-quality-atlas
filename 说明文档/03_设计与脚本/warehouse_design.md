# 空气质量项目数仓设计 v1

2026年12月11日增补：本文保留VM2设计时点，原JSON和SHA256SUMS冻结不回写。后续实施按[VM7实施口径](VM7实施口径.md)及实际VM7 schema/SQL执行：完整城市/站点小时、历史23时明细保留，月度和日级概览另表，质量问题明细不是Jupyter默认输入，PM2.5短期预测取消。VM7新增表以实际schema为准，取代下文VM2预拟表名，不把历史“未运行”段落当作现时服务状态。

阶段：VM第2步“本机设计＋虚拟机确认”。本设计对应正式数据air_quality_core_v2，设计冻结不等于数仓已运行。机器可读字段、输入哈希与目录以同目录warehouse_design.json为准，ODS建表草案在ods_ddl_preview.sql，本阶段不执行DDL。

## 1 范围与技术选择

正式输入11张CSV、213,378条记录、18,865,233字节；31个入选城市、62个固定站点。近期城市2026-10-01—12-04，站点11-03—12-04；历史为2021—2026隔日23时快照。每张输入表少于50,000条；汇总表按用途设计，不以拆表规避上限。

主链路：保留输入 → Hadoop HA HDFS → Hive ODS/DIM/DWD/DWS/ADS → DataX/MySQL应用库 → 本机Jupyter与Web/ECharts。Hadoop、Hive、Azkaban为必选；Spark只在有必要且资源验证后用于计算，不为使用组件重复加工相同数据。当前静态CSV不引入伪实时Flume流，也不要求启动Kafka/HBase/Docker承担本项目计算。

Hive CLI使用master的/opt/module/hive/bin/hive，Beeline如需使用则明确/opt/module/hive/bin/beeline。Hive MR作为现有环境首选验证候选，尚未确认轻量SQL、MR作业或ORC可用；不把候选写成运行结果。DataX hdfsreader/mysqlwriter目录已确认存在，ORC／HA适配与NULL精度仍须同步阶段实测，必要时走标准中间导出路径并记录真实采用方式。

本机Anaconda/Jupyter分析和交互系统后续接收经核验的发布数据。本阶段不创建Notebook或前后端空工程。

## 2 独立路径和命名

| 对象 | 固定名称／路径 | VM2状态 |
|---|---|---|
| master项目根 | /home/hadoop/air_quality_course | 建立目录骨架及设计控制文件 |
| Linux设计／代码 | design、scripts、sql | design保存契约／说明／DDL草案；scripts保存验收入口；sql预留执行SQL |
| Linux数据与运行 | input、metadata、stage、quality、export、logs、runs | 建立空目录；未放观测、清单或加工结果 |
| HDFS根 | /user/hadoop/air_quality_course | 仅规划，待HDFS运行验收后创建 |
| HDFS原输入 | raw/{batch_id}/{输入文件名去后缀}/ | 原CSV逐表隔离；元文件不能混入 |
| HDFS数仓 | warehouse/{层}/{表名}/batch_id={batch_id}/ | ODS/DIM/DWD/DWS/ADS隔离；具体分区按DDL定义 |
| HDFS控制／发布 | metadata/{batch_id}/、quality/{batch_id}/{run_id}/、publish/{release_id}/ | 运行记录与输出清单单独保存，发布后冻结 |
| Hive逻辑库 | air_quality_course | 已只读确认无同名库；本阶段未创建 |
| MySQL应用库 | air_quality_app | 已只读确认无同名库；不同于元数据库metastore，本阶段未创建 |
| Azkaban项目 | air_quality_course | 预留名称；web未启动，尚未确认Azkaban项目重名和创建 |

仅master放项目工作目录；slave承载集群角色，不复制业务脚本或凭据。已有myhive、trip_dw等库及所有HDFS旧业务保持隔离。HDFS根是否重名需服务启动后再查，本阶段没有以本地目录不存在代替HDFS检查。

## 3 批次、运行、发布三层标识

dataset_id=air_quality_core_v2；batch_id=aq_core_v2_20261210_e1f0f808c0ad。

按文件名排序，将每个“文件名:CSV SHA256＋换行”串接后计算SHA256，得到完整指纹e1f0f808c0addff7cd25b5db1e3bca2c2d80ac2df54e0907d911da7e1ea46b07。批次号用其前12位辅助识别，验收比较完整指纹及每文件哈希，不仅比短前缀。manifest自身哈希另存，不依赖文件修改时间识别批次。

同一输入与规则重跑保留同一batch_id及rule_version，生成不同run_id（UTC时间＋随机后缀）；release_id引用通过验收的run_id。每次先构建候选运行，验收后切换发布指针，不向已发布结果盲目追加；不得用INSERT OVERWRITE覆盖唯一可用已发布版本后才验证。

日志记录输入、代码／规则哈希、开始结束时间、执行host、退出码、各层计数和输出清单。MySQL先装载带批次／run_id的暂存结果、对账，再事务切换发布记录；Web和Jupyter固定release读取。调度失败阻断下游，不发布半成品，旧发布可继续查看。

## 4 输入到ODS的映射与接入协议

| CSV | ODS表（统一ods_前缀） | 业务键 | 记录数 |
|---|---|---|---:|
| air_city_recent_hour | ods_air_city_recent_hour | city_code＋observation_time | 47,895 |
| air_station_recent_hour | ods_air_station_recent_hour | station_code＋observation_time | 47,616 |
| air_city_history_snapshot | ods_air_city_history_snapshot | city_code＋observation_time | 33,232 |
| weather_city_recent_hour | ods_weather_city_recent_hour | city_code＋observation_time | 48,360 |
| weather_city_history_snapshot | ods_weather_city_history_snapshot | city_code＋observation_time | 33,542 |
| city_info | ods_city_info | city_code | 31 |
| station_info | ods_station_info | station_code | 62 |
| sample_calendar | ods_sample_calendar | sample_date | 1,115 |
| source_files | ods_source_files | source_file_id | 1,334 |
| source_issues | ods_source_issues | issue_id | 82 |
| field_dictionary | ods_field_dictionary | table_name＋field_name | 109 |

步骤：原CSV保留原字节与哈希 → 规范CSV解析 → 写独立stage及转换清单 → HDFS原输入／规范ODS输入分区 → ODS外部表。读取UTF-8 BOM和每文件一行表头，用标准csv模块处理引号、逗号和换行；原输入绝不原地去BOM或改值。

规范ODS输入为UTF-8无BOM、无表头、所有单元格加引号，反斜杠转义，英文逗号分隔。配置csv writer的quotechar='"'、escapechar='\\'、doublequote=False、QUOTE_ALL，使其与OpenCSVSerde保持一致。必须以含逗号、引号、反斜杠、空值、中文的独立小样例往返实测，避免只看行数就认为解析正确。

原字段逐单元格字符串保持；最后追加source_record_number（从1起的CSV逻辑数据记录号，不计表头，不能直接用物理行号代替）。ODS所有字段包括追加记录号均STRING，按batch_id分区。11张源表原始总字段115个；其中field_dictionary记录前10张表的109个字段，自己6字段不在自身字典中。原字段数以契约为准。

Linux现有Python2.7可用标准库csv流式解析字节，初始BOM显式剥离，编码显式处理；本阶段只确认依赖并设计，不宣称适配器已完成。无需把Python3采集脚本照搬到VM。后续适配器须通过真实Hive SerDe读取对照，失败停止，不默默换简单split。

## 5 DIM、DWD、质量和元数据

DIM：dim_city（31行）、dim_station（62行）、dim_sample_calendar（1115计划日期）、dim_source_file（1334来源）、dim_standard_period（按观察时间分pre_20260301／from_20260301，保留标准引用）。为防跨批次串联，维度及关联均带batch_id；城市／站点代码用STRING。区域／城市群分类暂不新增，无来源不按印象分组。

DWD保持五张事实表，名为dwd_加源表名。观察时间TIMESTAMP按Asia/Shanghai解释；测量值候选DECIMAL(20,8)，来源文本仍在ODS。类型转换失败、溢出或精度超限要记录原因，不静默截断。DWD保留批次、规则、输入哈希、source_record_number、源ID、源列号／小时数组索引、标准时期、样本范围和质量标记。

关键键解析失败或主键重复不得继续发布，记录隔离候选及原因；正常输入不因单个测量缺失丢弃整行。DWD载入／隔离／拒绝计数必须对账至ODS，不能写“清洗后减少即正确”。

| 规则 | 行为 | 验收 |
|---|---|---|
| 文件／表头／字段数／批次哈希 | 不符立即失败 | ODS总量和manifest逐表一致 |
| 主键唯一及关键时间／代码 | 重复、不可解析或未匹配维度阻断发布 | 重复0、外键缺失0；隔离不得掩盖错误 |
| 单格空值 | ODS空串保留；DWD数值NULL＋MISSING标记 | 核心七字段空值435／10233／1459格作为基线复核 |
| 非空非数值／溢出 | typed NULL＋PARSE_ERROR，原字符串留存 | 错误明细回查；非预期转换错误阻断发布 |
| 空气负数、湿度不在0—100、风速或降水负数、风向不在0—360 | 标记INVALID_PHYSICAL_RANGE，原解析值保留，分析值NULL | 与MISSING分开计数，不改成0 |
| AQI超500、极端浓度／气温 | 标为REVIEW_RANGE并核查；无依据不删除或截顶 | 原值可查；阈值及分析纳入规则需版本化 |
| 缺小时／缺历史日期 | 用sample_calendar及小时计划核对，不生成假观测 | 缺记录与测量空值分开；记录覆盖分母 |
| 气象关联 | 对应窗口LEFT JOIN，要求0/1匹配且行数不膨胀 | 原空气行数保持；缺匹配标记，意外一对多阻断 |
| 源问题82条 | 作为源文件问题，不计作82条最终坏记录 | 与选中小时／字段是否相关另行关联 |

技术表：meta_ingest_file（文件哈希／行数／stage哈希）、meta_batch_run（批次运行状态）、meta_field_dictionary、meta_source_issue、dq_rule_result（规则计数）、dq_record_issue（记录级异常／原因）。不同技术表不能混入观测事实累计。

## 6 DWS／ADS与页面需求

| 输出 | 粒度与关键指标 | 页面／用途 |
|---|---|---|
| dws_city_day_sample | 城市＋日期：各污染物观测小时均值／最值、有效小时数、计划24小时、缺失数 | 近期趋势、城市对比；明确是样本观测均值 |
| dws_station_day_sample | 站点＋日期：同上，并保留city_code | 同城两站对照，不代替官方城市值 |
| dws_city_month_23h_sample | 城市＋年月＋standard_period：计划／实际／有效快照数、浓度统计、发布AQI样本分布 | 历史年月对比，禁止作为官方年评价 |
| dws_pollution_episode | 城市／站点＋区间：发布AQI>100连续小时的起止、小时数、峰值及缺测截断标记 | 污染过程时间线，历史快照不参与 |
| ads_city_latest | 每城最新有效发布时刻、值、时效／缺测标记 | 入选城市地图及总览，时间不齐显示各自时刻 |
| ads_city_hour／ads_station_hour | 对应实体＋小时、七指标及质量／来源；站点带城市键 | 曲线、污染物切换、城市／站点联动下钻 |
| ads_history_month | 同历史DWS粒度，带计划和有效样本数 | 历史面板、标准时期提示 |
| ads_aqi_hour_distribution | 实体／窗口／时期／等级：小时样本数、有效分母 | 等级分布；名称为小时样本占比 |
| ads_pollution_episode | 已验收区间＋筛选字段 | 污染过程筛选、详情回查 |
| ads_quality_summary | 数据集／表／字段／规则：有效／缺失／异常／覆盖计数 | 数据质量面板，导出解释 |

各DWS/ADS结果也带batch_id、run_id、rule_version。日浓度均值采用有效观测小时，若有效数≥20/24可标记“满足项目展示阈值”，否则“样本不足”；20小时只是项目可比性阈值，**不是官方日统计有效性规定**。各指标各自分母，不用整行完整率代替。

第一版不生成日AQI、年度官方优良率、官方首要污染物或标准浓度达标结论。发布AQI等级按[0,50]、(50,100]、(100,150]、(150,200]、(200,300]、>300标注来源发布等级样本；非数值／负数排除并显示计数，超500保留复核标记。此为对发布AQI的描述，不表示按新旧标准已重算验证。无有效AQI时分布为无数据，分母0不能显示0%达标。

历史、近期保持独立，重叠23时不得重复累计。单次查询必须携带scope。允许以后做合并视图时，需明确近期优先、保存两份来源，验收去重计数后再开放。风向使用sin/cos或风矢量，静风按规则排除并保留样本数；合成向量接近0时方向显示不确定。

地图31城及站点为教学样本；省图只显示“该省入选城市样本”，无城市观测的区域显示无数据。天气是城市中心ERA5网格再分析，站点页面注明不是同址实测；相关性与聚类用于描述，不声称已识别因果或最优减排措施。

Jupyter输入为经质量标记的近期空气－气象关联明细及维表、完整站点小时、完整历史23时明细及历史月度汇总，附单位、过滤、批次和哈希。主任务为统计关联和污染特征聚类；按2026年12月11日用户决定取消预测。质量明细按需回查，默认只读质量标记/摘要。Web模型面板读取正式发布的聚类标签／中心／评价与限制，不直接运行Notebook。

## 7 执行位置、资源与运行前置项

业务命令在master以hadoop运行；数据与任务一次串行一项，初期不同时启动Spark、Hive重客户端和全部Azkaban executor。当前2 GB节点不足以据默认值保证任务运行，VM2不随意修改堆或关闭检查，也不动VMware分配。

后续优先验证HDFS＋Hive MR主链路，依据实际RSS、YARN node-status及宿主机余量确定预算，预算尚未验证前不提交正式MR。Spark driver已有1g默认值，若采用Spark需单独核验资源而非追加并行组件。Azkaban阶段验证master执行约束，不能按当前为空的executor表编造ID，也不直接手工插入登记记录。

任务时区通过TZ=Asia/Shanghai与JVM/Hive会话设置统一，并先以跨日样例校验；系统洛杉矶时区本阶段保留，日志同时记录带偏移时间。标准时期来自观察本地时间，不是任务开始时间。

当前启动前置项：两台NN的JN成员不一致；内存／YARN预算待确定；ZK/HDFS/YARN未运行；Hive执行引擎和SerDe读取未功能验证；Azkaban web／executor未运行且登记0。VM2设计可以独立完成，**VM3观测上传／HDFS接入之前需完成这些相关基础服务的修正和验收，Azkaban启动留到调度阶段**。

JN方案必须先保全既有配置和共享日志，确认权威元数据，再安排一致成员配置和启动；本设计不授权格式化NameNode、清空dfs目录或重初始化现有共享日志。旧非当前角色目录存在不同clusterID不作为删除依据。

## 8 来源回查与边界

页面/API筛选条件＋release → ADS粒度／SQL／rule_version → DWD业务键＋batch_id → ODS的source_record_number＋输入CSV SHA256 → source_file_id及源列号／数组索引 → 来源URL、获取时间、历史源哈希。ADS聚合没有单一source_file_id时保存可复现筛选／SQL哈希，不伪造一个来源ID代表全部记录。

完整全国原件已按用户要求删除，链路可离线回到正式CSV和来源登记，不能保证离线打开全部原全国日文件。需要原件时重新获取并比对哈希；源端修改或失效记录为限制。

本阶段只创建工作目录与设计／验收文件，没有观测上传、HDFS写入、Hive建表、清洗计算、调度或模型结果。执行证明见本机data/manifests中的vm_step2_confirm及vm_step2_deploy记录，最终由用户运行check_vm_step2.py复核设计文件和目录。
