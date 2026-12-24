#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""静默失真静态线索扫描器（仅作走查线索，输出必须人工复现排除误报）。

用法：
    python scan_silent_corruption.py <项目根目录> [--json]
    python scan_silent_corruption.py --self-check

判据：
1. 按高信号模式扫描 .py / .vue / .js 源码，匹配前剔除注释（不把注释当违规）；
2. 输出仅为线索，不能证明缺陷存在，命中后按 SKILL.md 的 10 类模式复现定性；
3. 目录不存在、无可读源码或 0 行代码时独立判「没量成」（退出码 3），
   不许与「0 条线索」同形；
4. 三侧自检：敏感性（坏样本必须报出全部规则）、特异性（干净样本不得报出）、
   非空性（真的扫到了文件与代码行）。

退出码：0 扫描完成 / 1 参数或自检失败 / 3 没量成。
主路径与自检路径都打印「静默失真扫描判定：...」固定行。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile

EXIT_OK = 0
EXIT_BAD_USAGE = 1
EXIT_NOT_MEASURED = 3

SKIP_DIRS = {".git", "node_modules", "dist", "build", "__pycache__", ".venv",
             "venv", "chroma_data", "logs", "uploads", ".iteration-refinement",
             ".codebuddy", "screenshots", "output"}

# (模式编号, 说明, 正则, 适用后缀)：只收高信号、低噪声规则
CHECKS = [
    ("P4", "int(float(...)) 附近需确认捕获 OverflowError",
     r"int\s*\(\s*float\s*\(", {".py"}),
    ("P4", "import 期裸 int/float(get_env(...))",
     r"\b(?:int|float)\s*\(\s*(?:os\.)?get_env\s*\(", {".py"}),
    ("P4", "异常清单仅含 TypeError/ValueError 但未见 OverflowError（需核上文）",
     r"except\s*\(\s*(?:TypeError\s*,\s*ValueError|ValueError\s*,\s*TypeError)\s*\)\s*:", {".py"}),
    ("P6", "source_index 无效时回退 results[0]（伪溯源风险）",
     r"url_by_index\s*\([^)]*\)\s*or\s*\([^)]*results\s*\[\s*0\s*\]", {".py"}),
    ("P1", "LIKE '%%' 空条件匹配风险",
     r"LIKE\s+['\"]%\{%s\}%['\"]|LIKE\s+['\"]%%['\"]", {".py"}),
    ("P9", "秒级时间戳用于文件名（同秒覆盖风险，需核是否独占创建）",
     r"strftime\s*\(\s*['\"][^'\"]*%S", {".py"}),
    ("P10", "测试中出现 random.random()（确定性风险）",
     r"\brandom\.random\s*\(", {".py"}),
    ("P7", "以 .city 直接建 dict 键（需确认 normalize）",
     r"\{[^}\n]*\.city\s*:\s*[^}\n]*\}", {".py"}),
    ("P9", "ElMessageBox.confirm 前是否先置位（需人工核顺序）",
     r"ElMessageBox\.confirm", {".vue", ".js"}),
]

import re  # noqa: E402  (CHECKS 编译在下方唯一出口)

COMPILED = [(pid, desc, re.compile(rx), exts) for pid, desc, rx, exts in CHECKS]


def code_only(line: str, ext: str) -> str:
    """剔除行注释后再匹配，避免注释里的示例代码被当成违规线索。"""
    quote = None
    i = 0
    while i < len(line):
        ch = line[i]
        if quote:
            if ch == "\\":
                i += 2
                continue
            if ch == quote:
                quote = None
        elif ch in ("'", '"', "`"):
            quote = ch
        elif ext == ".py" and ch == "#":
            return line[:i]
        elif ext in (".js", ".vue") and line[i:i + 2] == "//":
            return line[:i]
        elif ext == ".vue" and line[i:i + 4] == "<!--":
            return line[:i]
        i += 1
    return line


def scan(root: str):
    hits = []
    files_scanned = 0
    lines_scanned = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            ext = os.path.splitext(name)[1].lower()
            if ext not in {".py", ".vue", ".js"}:
                continue
            path = os.path.join(dirpath, name)
            try:
                with open(path, "r", encoding="utf-8", errors="ignore") as fh:
                    lines = fh.readlines()
            except OSError:
                continue
            files_scanned += 1
            lines_scanned += len(lines)
            rel = os.path.relpath(path, root).replace("\\", "/")
            for pid, desc, rx, exts in COMPILED:
                if ext not in exts:
                    continue
                if "random.random()" in desc and "test" not in rel.lower():
                    continue
                for i, raw in enumerate(lines, 1):
                    line = code_only(raw, ext)
                    if rx.search(line):
                        hits.append({
                            "pattern": pid,
                            "file": rel,
                            "line": i,
                            "hint": desc,
                            "code": line.strip()[:160],
                        })
    return hits, {"files_scanned": files_scanned, "lines_scanned": lines_scanned}


def self_check() -> tuple[bool, str]:
    """三侧自检：敏感性 / 特异性 / 非空性 + 注释不作为违规。"""
    bad = "\n".join([
        "v = int(float(raw))",
        "PORT = int(get_env('PORT'))",
        "except (TypeError, ValueError):",
        "url = url_by_index(results, idx) or (results[0]['url'])",
        "sql = \"SELECT * FROM t WHERE city LIKE '%%'\"",
        "name = time.strftime('%Y%m%d%H%M%S')",
        "d = {c.city: c for c in costs}",
        "await ElMessageBox.confirm('sure?')",
    ])
    bad_test = "import random\nx = random.random()\n"
    good = "\n".join([
        "def load(raw):",
        "    try:",
        "        return int(raw)",
        "    except (TypeError, ValueError, OverflowError):",
        "        return None",
        "# 注释里的 int(float(x)) 与 ElMessageBox.confirm 不算违规",
        "def ok(costs):",
        "    key = normalize(c.city)",
        "    return {key: c for c in costs}",
    ])
    with tempfile.TemporaryDirectory() as tmp:
        bad_dir = os.path.join(tmp, "bad")
        good_dir = os.path.join(tmp, "good")
        test_dir = os.path.join(bad_dir, "tests")
        os.makedirs(test_dir)
        os.mkdir(good_dir)
        with open(os.path.join(bad_dir, "bad.py"), "w", encoding="utf-8") as fh:
            fh.write(bad)
        with open(os.path.join(test_dir, "sample.py"), "w", encoding="utf-8") as fh:
            fh.write(bad_test)
        with open(os.path.join(bad_dir, "Page.vue"), "w", encoding="utf-8") as fh:
            fh.write("await ElMessageBox.confirm('sure?')\n")
        with open(os.path.join(good_dir, "good.py"), "w", encoding="utf-8") as fh:
            fh.write(good)
        bad_hits, bad_stats = scan(bad_dir)
        good_hits, good_stats = scan(good_dir)

    expected = {p for p, _, _, _ in CHECKS}
    found = {h["pattern"] for h in bad_hits}
    sensitivity = expected.issubset(found)
    specificity = len(good_hits) == 0
    non_empty = (bad_stats["files_scanned"] == 3
                 and bad_stats["lines_scanned"] >= 10
                 and good_stats["files_scanned"] == 1)
    detail = (f"敏感性={sensitivity}（{len(found)}/{len(expected)} 类），"
              f"特异性={specificity}（干净样本 {len(good_hits)} 命中），"
              f"非空性={non_empty}（坏样本 {bad_stats['files_scanned']} 文件 / "
              f"{bad_stats['lines_scanned']} 行）")
    return (sensitivity and specificity and non_empty), detail


def print_hits(hits, stats):
    by_key = {}
    for h in hits:
        by_key.setdefault((h["pattern"], h["hint"]), []).append(h)
    print(f"静默失真线索：{len(hits)} 处（仅为线索，必须人工复现排除误报）")
    for (pid, desc), group in sorted(by_key.items()):
        print(f"\n[{pid}] {desc} — {len(group)} 处")
        for h in group[:20]:
            print(f"  {h['file']}:{h['line']}  {h['code']}")
        if len(group) > 20:
            print(f"  ... 另 {len(group) - 20} 处")
    print(f"\n扫描覆盖：{stats['files_scanned']} 文件 / {stats['lines_scanned']} 行")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root", nargs="?", help="项目根目录")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--self-check", action="store_true", help="三侧自检")
    args = ap.parse_args()

    if args.self_check:
        ok, detail = self_check()
        print(f"静默失真扫描判定：{'自检通过' if ok else '自检失败'}（{detail}）")
        return EXIT_OK if ok else EXIT_BAD_USAGE

    if not args.root or not os.path.isdir(args.root):
        print(f"静默失真扫描判定：没量成（根目录不存在：{args.root!r}）")
        return EXIT_NOT_MEASURED

    hits, stats = scan(args.root)
    if stats["files_scanned"] == 0 or stats["lines_scanned"] == 0:
        print(f"静默失真扫描判定：没量成（未扫到源码文件与代码行：{args.root}）")
        return EXIT_NOT_MEASURED
    if args.json:
        print(json.dumps({"hits": hits, "stats": stats}, ensure_ascii=False, indent=2))
    else:
        print_hits(hits, stats)
    print(f"静默失真扫描判定：扫描完成（{stats['files_scanned']} 文件 / "
          f"{stats['lines_scanned']} 行，{len(hits)} 处线索，需人工复现）")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
