# 清气图谱 · Air Quality Atlas

全国空气质量多维分析与污染防控可视化（课程设计 · 项目二十九）。从 Hadoop/Hive 分层建模与 Azkaban 调度出发，经 DataX 同步 MySQL、Jupyter 分析，再用 Flask 和 ECharts 将分析结果做成可交互的五页图谱。

**[打开线上演示](https://zhaiyifei.xin/projects/air-quality/)** · [Web 源码与配置](web/README.md) · [数仓与调度](scripts/README.md) · [Notebook 与分析](analysis/README.md)

## 克隆后预览

仓库附带已经发布的静态演示包。需要 Python 3，无需安装项目依赖，也无需启动虚拟机、MySQL 或配置模型密钥。在仓库根目录执行：

```sh
python -m http.server 8781 --bind 127.0.0.1 --directory demo
```

然后打开 <http://127.0.0.1:8781/projects/air-quality/>。使用 HTTP 地址，不要用文件浏览器直接双击 HTML。按 `Ctrl+C` 停止服务。

| 页面 | 可体验功能 |
|---|---|
| 总览 | 31 城点位、观测 AQI 滚动排行、全国 339 城口径的官方 PM₂.₅ 月报趋势 |
| 城市 | 污染物与气象时间轴、AQI 等级、同城两站对照、样例 CSV |
| 防控 | 城市或站点污染过程、AQI 阈值与时间范围筛选、北京预警前中后对照 |
| 聚类 | 特征雷达、小时热力图、按城市的类型构成 |
| 区域 | 四大区域、南北、城市群切换，城市等权与小时池化对比 |

五页均带“小清”：可拖动桌宠、捕捉图鉴、文字问答，并在鼠标悬停或点「讲图」时解释当前图表。语音使用设备可用的本地中文音色；没有可用音色时可继续阅读文字。

## 目录与数据范围

| 目录 | 内容 |
|---|---|
| [`demo/`](demo/) | 已上线静态演示；城市和站点逐时样例仅保留末 3 天，其他保留对应批次汇总 |
| [`web/`](web/) | Flask、模板、前端资源、静态导出和测试源码 |
| [`scripts/`](scripts/) | 数据准备、ODS/DWD/DWS/ADS、DataX 同步、Azkaban 作业、验收脚本 |
| [`analysis/`](analysis/) | 五个去除执行输出的 Notebook、扩展分析和本机复现入口 |
| [`config/`](config/) | 数据契约、质量规则、区域划分和气象点位配置 |
| [`说明文档/03_设计与脚本/`](说明文档/03_设计与脚本/) | 数仓设计、历史施工 SQL 与 VM7 实施口径 |

**完整课程环境与本仓库的演示是两套运行方式。** Flask 完整版和 Notebook 复现需要原课程环境的冻结输入。源码仓库不分发完整观测明细、行政区底图、原始 PDF、模型标签明细、现场证据、课程原件、报告、个人截图或凭据。公开演示用的是独立静态 JSON，不会连接原虚拟机，也不使用 DeepSeek。

## 分析边界

近期小时分析基于 31 个省级行政中心，每城两个固定站点；省会点位不能代表整个省。历史隔日 23 时快照不是日均 AQI，不能据此计算优良天数或官方达标率。全国月报是独立的官方汇总序列，标准切换前后分别展示；事件前后对照不单独归因于政策，聚类只描述观测特征，不识别污染源。

## 核验与署名

```sh
python -B scripts/verify_demo.py
python -B scripts/check_doc_links.py
node web/tests/test_chart_guide.js
node web/tests/test_field_ui.js
```

数据来源与第三方资源许可见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。第三方组件仍各依其原许可。本仓库未替课程项目源码添加通用开源许可。
