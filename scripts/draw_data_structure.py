"""Draw the actual CSV relationships as editable SVG and report-ready PNG (Pillow)."""
from html import escape
import json
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "说明文档" / "01_数据准备"
W, H, SCALE = 1900, 1640, 2
image = Image.new("RGB", (W*SCALE, H*SCALE), "#f6f8fc")
draw = ImageDraw.Draw(image)
svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
       '<rect width="100%" height="100%" fill="#f6f8fc"/>']
font_path = "C:/Windows/Fonts/msyh.ttc"
fonts = {}


def text(x, y, value, size=22, color="#28384e"):
    if size not in fonts:
        fonts[size] = ImageFont.truetype(font_path, size*SCALE)
    draw.text((x*SCALE, y*SCALE), value, font=fonts[size], fill=color)
    svg.append(f'<text x="{x}" y="{y+size}" font-family="Microsoft YaHei, sans-serif" font-size="{size}" fill="{color}">{escape(value)}</text>')


def line(points, color="#8394ad", width=2):
    draw.line([(x*SCALE, y*SCALE) for x, y in points], fill=color, width=width*SCALE)
    coords = " ".join(f"{x},{y}" for x, y in points)
    svg.append(f'<polyline points="{coords}" fill="none" stroke="{color}" stroke-width="{width}"/>')


def box(x, y, width, height, title, body, accent="#2067a4"):
    draw.rounded_rectangle((x*SCALE, y*SCALE, (x+width)*SCALE, (y+height)*SCALE), radius=14*SCALE,
                           fill="white", outline="#cbd5e3", width=2*SCALE)
    svg.append(f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="14" fill="white" stroke="#cbd5e3" stroke-width="2"/>')
    text(x+22, y+18, title, 25, accent)
    for i, value in enumerate(body):
        text(x+22, y+62+i*31, value, 20)


def main():
    manifest = json.loads((ROOT/"data_finally/manifest.json").read_text(encoding="utf-8"))
    counts = {t["file"]: t["rows"] for t in manifest["tables"]}
    text(50, 28, "全国空气质量项目 数据结构图", 38, "#173454")
    text(50, 87, "实线表示关联键；本图展示已交付 CSV。底部数仓流程为后续虚拟机实验设计。", 23)
    # Relationships are drawn first so cards and labels remain readable.
    line([(450, 265), (510, 265)], "#3e82b5", 3)
    line([(510, 245), (510, 1125)], "#3e82b5", 3)
    for y in (245, 465, 905, 1125):
        line([(510, y), (580, y)], "#3e82b5", 3)
    line([(450, 505), (550, 505), (550, 685), (580, 685)], "#3e82b5", 3)
    line([(450, 555), (480, 555), (480, 310), (450, 310)], "#3e82b5", 3)
    line([(1300, 245), (1370, 245), (1370, 1130)], "#8970aa", 3)
    for y in (465, 685, 905, 1125):
        line([(1300, y), (1370, y)], "#8970aa", 3)
    line([(1370, 290), (1450, 290)], "#8970aa", 3)
    line([(1650, 420), (1650, 485)], "#8970aa", 3)
    box(50, 155, 400, 225, "city_info.csv  城市维表", ["31 行 · PK city_code", "city_name / province_name", "气象请求近似中心经纬度", "1 城市 → 多条空气/气象记录"])
    box(50, 435, 400, 240, "station_info.csv  站点维表", ["62 行 · PK station_code", "FK city_code / 元数据来源ID", "站名、经纬度、选站依据", "每城固定 2 站", "1 站点 → 多条站点小时记录"])
    box(50, 750, 400, 235, "sample_calendar.csv  采样日历", [f'{counts["sample_calendar.csv"]:,} 行 · PK sample_date', "近期城市 / 站点 / 历史范围标记", "历史固定 hour = 23", "通过 observation_time 的日期匹配", "日历范围不等于源数据无缺口"])
    box(50, 1060, 400, 190, "field_dictionary.csv  字段字典", [f'{counts["field_dictionary.csv"]} 行', "表名 + 字段名为联合主键", "类型、单位、含义、空值说明"])
    cards = [
        ("air_city_recent_hour.csv", "城市近期小时空气", "2026-10-01 至 12-04 · 31 城", "PK city_code + observation_time", "AQI + 六污染物 + 3 个滚动指标"),
        ("weather_city_recent_hour.csv", "城市近期小时气象", "同上 65 天 · 31 个 ERA5 网格", "PK city_code + observation_time", "温度、湿度、风速、风向、降水"),
        ("air_station_recent_hour.csv", "站点近期小时空气", "2026-11-03 至 12-04 · 62 站", "PK station_code + observation_time", "FK city_code；同城同小时关联气象"),
        ("air_city_history_snapshot.csv", "城市历史发布快照", "2021-01-01 起隔日 23 时 · 至 2026 年", "PK city_code + observation_time", "AQI + 六污染物 + 必要滚动字段"),
        ("weather_city_history_snapshot.csv", "城市历史同小时气象", "与历史快照同日同小时 · 31 网格", "PK city_code + observation_time", "5 个气象变量；保留实际网格坐标"),
    ]
    for i, (name, title, scope, key, fields) in enumerate(cards):
        box(580, 155+i*220, 720, 190, f"{title}  {counts[name]:,} 行", [name, scope, key, fields], "#2067a4" if name.startswith("air") else "#277764")
    box(1450, 155, 400, 265, "source_files.csv  来源登记", [f'{counts["source_files.csv"]:,} 行 · PK source_file_id', "来源 URL / 获取时间", "原内容与采集存储 SHA-256", "原路径及是否保留原件", "空气：列号定位原单元格", "气象：数组索引定位原值"], "#74578c")
    box(1450, 485, 400, 220, "source_issues.csv  来源问题", [f'{counts["source_issues.csv"]} 行 · PK issue_id', "FK source_file_id", "原行号 / 缺小时 / 列数异常", "记录源端问题，不代表已经清洗"], "#74578c")
    box(1450, 775, 400, 220, "manifest.json  文件校验", ["11 张 CSV 的行数、列数和哈希", "配置与生成脚本哈希", "空值计数和适用边界", "独立验收记录在 data/manifests"], "#74578c")
    box(1450, 1060, 400, 190, "关联注意", ["近期与历史空气有 23 时重叠", "同实体同小时合并时必须去重", "2 个站点均值不等于发布城市值"], "#975f26")
    text(50, 1305, "后续虚拟机数仓流程（尚未执行）", 29, "#173454")
    stages = [("HDFS / ODS", "输入CSV和来源留存"), ("DIM / DWD", "类型、质量、维度关联"),
              ("DWS / ADS", "合规统计与分析汇总"), ("MySQL / 本机", "Jupyter + ECharts")]
    for i, (title, detail) in enumerate(stages):
        x = 50 + 465*i
        box(x, 1365, 400, 115, title, [detail])
        if i < 3:
            line([(x+410, 1420), (x+450, 1420)], "#3e82b5", 4)
    text(50, 1510, "Azkaban 调度已经验证的处理步骤；Hadoop / Hive 实验、关键检验与截图由双方按编号分工。", 23)
    text(50, 1554, "边界：31 城教学样本；历史快照不是日均 AQI。ERA5 为网格再分析，不是站点实测气象。", 23, "#815b33")
    svg.append("</svg>")
    OUT.mkdir(exist_ok=True)
    (OUT/"数据结构图.svg").write_text("\n".join(svg), encoding="utf-8")
    image.save(OUT/"数据结构图.png", dpi=(200, 200))
    print("Created 说明文档/01_数据准备/数据结构图.svg and 数据结构图.png")


if __name__ == "__main__":
    main()
