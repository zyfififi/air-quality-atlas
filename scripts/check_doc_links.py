# -*- coding: utf-8 -*-
"""检查仓库内 Markdown 的相对链接是否都能打开。

用法：D:\\shujuwajue\\python.exe scripts\\check_doc_links.py
"""
import re
import sys
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
SKIP_PREFIX = ("http://", "https://", "mailto:", "#", "tel:")


def md_files():
    for p in ROOT.rglob("*.md"):
        if any(part in {".git", ".pages-preview", "node_modules", "__pycache__"} for part in p.parts):
            continue
        yield p


def main():
    total = 0
    broken = []
    for p in md_files():
        text = p.read_text(encoding="utf-8", errors="replace")
        for raw in LINK.findall(text):
            target = raw.strip()
            if target.startswith(SKIP_PREFIX):
                continue
            target = target.split("#", 1)[0].strip()
            if not target:
                continue
            total += 1
            resolved = (p.parent / unquote(target)).resolve()
            if not resolved.exists():
                broken.append((p.relative_to(ROOT), raw))
    print("扫描 %d 个 Markdown，相对链接 %d 条" % (len(list(md_files())), total))
    if broken:
        print("失效链接 %d 条：" % len(broken))
        for f, t in broken:
            print("  %-60s -> %s" % (f, t))
        return 1
    print("DOC_LINKS=PASS 所有相对链接均可打开")
    return 0


if __name__ == "__main__":
    sys.exit(main())
