# 清气图谱 · Web 源码

Flask + ECharts，五页共用响应式布局和“小清”桌宠。**只想预览时，请用[静态演示](../README.md#克隆后预览)**：不用数据库，不会开启动调度，也无需模型密钥。

## 两种运行方式

| 方式 | 数据与功能 |
|---|---|
| 静态演示 | [`demo/`](../demo/) 里已发布的 HTML、脚本和样例 JSON；保留页面交互、小清本地问答、设备语音 |
| Flask 完整版 | 原环境的冻结文件和 GeoJSON；可选 MySQL 与仅本机可选 DeepSeek，支持完整小时曲线和 CSV |

Flask 完整版需要 Python 3.12、[Web 依赖](../requirements.txt)和原课程环境提供的文件：`analysis/input/vm8_aq_core_v2_20261211/`、`analysis/input/official_monthly_20261211/`、`analysis/输出结果/`、`analysis/输出结果补充/`、`web/static/geo/china.json`。先准备原批次，再从仓库根目录运行：

```powershell
python -m pip install -r requirements.txt
$env:AQ_OFFLINE = '1'
python -B web/app.py 5001
```

打开 <http://127.0.0.1:5001/>。正常模式先清除 `AQ_OFFLINE`，设置 `AQ_DB_HOST`、`AQ_DB_PORT`、`AQ_DB_USER`、`AQ_DB_PASS`，再运行 `python -B web/app.py 5000`。默认仅监听回环地址；若使用 MySQL CLI，可通过 `AQ_MYSQL_EXE` 指定路径，也可在自己的环境安装 PyMySQL。没有数据库时应用回退到本地冻结文件。数据库参数必须来自你自己的实例，权限以只读查询为宜。

## 小清与可选 DeepSeek

桌面悬停或点「讲图」，手机点「讲图」，可读对应指标、图例和统计口径；仅点击播报后才用设备可用的本地中文音色。问答以现有数据为依据。Flask 可选 DeepSeek 仅用于明确选择的补充解读，仅本机访问可用；静态演示不会发送到模型服务。

如确实需要启用，可仅在当前 PowerShell 进程中安全地录入，然后终止服务并清除环境变量。不要在源码、`.bat`、提交历史或网页中填写真实密钥。

```powershell
$aqSecret = Read-Host '输入 DeepSeek API Key（不回显）' -AsSecureString
$env:DEEPSEEK_API_KEY = [System.Net.NetworkCredential]::new('', $aqSecret).Password
try {
    python -B web/app.py 5001
} finally {
    Remove-Item Env:DEEPSEEK_API_KEY -ErrorAction SilentlyContinue
}
```

## 导出与检查

[export_pages.py](export_pages.py) 从完整环境只读提取展示范围，在一个新目录生成发布包。运行 `python -B web/export_pages.py <新目录>`，让产物位于静态站的 `projects/air-quality/` 下。静态演示无需再导出或重新计算。演示检查见[仓库首页](../README.md#核验与署名)；具备完整冻结快照时，可用下列命令复核 Flask：

```powershell
$env:AQ_OFFLINE = '1'
python -B web/selfcheck.py
python -B -m unittest discover -s web/tests -p 'test_*.py'
```
