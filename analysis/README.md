# Jupyter 分析与本机复现

| Notebook | 作用 |
|---|---|
| `00_环境与数仓输入验收.ipynb` | 核对 VM8 冻结导出的哈希和行数 |
| `01_空气质量探索与关联分析.ipynb` | 近期空气质量、同期气象与相关性 |
| `02_污染特征聚类与解释.ipynb` | 分型、稳定性检查与业务解释 |
| `03_分析结果核对与系统交付.ipynb` | 结果对账、生成面向 Web 的交付物 |
| `04_区域对比与防控效果.ipynb` | 官方月报、不同权重的区域对比、污染过程和政策节点 |

本仓库保留单元格源码，不附原运行输出。完整复现使用 Python 3.12 和 [分析依赖](requirements.txt)，并需要原课程环境的冻结输入（`analysis/input/vm8_aq_core_v2_20261211/`、`analysis/input/official_monthly_20261211/` 等）。请不要用静态演示的三天片段替代原输入或重写本来已有的验收结果。

准备好原批次后，可执行 `python -B analysis/reproduce.py`。脚本会先校验 VM8 输入，再在独立运行目录执行 Notebook，不连接虚拟机或覆盖冻结输入。它负责设置 Windows Jupyter 所需的 `JUPYTER_ALLOW_INSECURE_WRITES=1`。参数通过 `python -B analysis/reproduce.py --help` 查看。只想浏览已有结果，请用[静态演示](../README.md#克隆后预览)。
