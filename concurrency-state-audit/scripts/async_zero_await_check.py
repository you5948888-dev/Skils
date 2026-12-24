#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""async_zero_await_check.py —— 找出「async def 里零 await」的事件循环阻塞退化（通用 AST 审计）。

用法：
    python async_zero_await_check.py --root <源码目录>
    python async_zero_await_check.py --root app --only api
    python async_zero_await_check.py --self-check

判据：
- 函数体里没有 await / yield / async for / async with，也没有 StreamingResponse /
  EventSourceResponse 等流式返回 → 判为退化（把同步工作钉在唯一循环线程上）；
- 空实现（只有 pass / ... / raise NotImplementedError）不算；
- 读不出来的文件计入 UNREAD 并判「没量」（退出码 3），不许静默跳过；
- 自检三侧：敏感性（零 await 必报）、特异性（有 await 必不报）、非空性（真的解析到函数）。

退出码：0 无退化 / 1 有退化 / 2 参数或自检失败 / 3 没量成。
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path

EXIT_OK = 0
EXIT_FOUND = 1
EXIT_BAD_USAGE = 2
EXIT_NOT_MEASURED = 3

STREAM_NAMES = {"StreamingResponse", "EventSourceResponse", "EventStreamResponse"}
DEFAULT_EXCLUDES = {"__pycache__", ".git", ".venv", "tests", "scripts", "frontend", "docs", "node_modules"}


def is_empty_body(node: ast.AsyncFunctionDef) -> bool:
    body = [s for s in node.body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant)
                                        and isinstance(s.value.value, str))]
    if not body:
        return True
    if len(body) == 1:
        s = body[0]
        if isinstance(s, ast.Pass):
            return True
        if isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant) and s.value.value is Ellipsis:
            return True
        if isinstance(s, ast.Raise):
            return True
    return False


def analyze(sources: dict[str, str]) -> dict:
    """纯函数：输入 路径->源码，输出 async 函数总数与零 await 清单。"""
    total_async = 0
    flagged: list[dict] = []
    parsed_files = 0
    for rel, src in sources.items():
        try:
            tree = ast.parse(src, filename=rel)
        except SyntaxError:
            continue
        parsed_files += 1
        for node in ast.walk(tree):
            if not isinstance(node, ast.AsyncFunctionDef):
                continue
            total_async += 1
            if is_empty_body(node):
                continue
            has_suspend = any(isinstance(x, (ast.Await, ast.Yield, ast.YieldFrom,
                                             ast.AsyncFor, ast.AsyncWith))
                              for x in ast.walk(node))
            uses_stream = any(
                (isinstance(x, ast.Name) and x.id in STREAM_NAMES) or
                (isinstance(x, ast.Attribute) and x.attr in STREAM_NAMES)
                for x in ast.walk(node)
            )
            if not has_suspend and not uses_stream:
                flagged.append({"file": rel, "line": node.lineno, "name": node.name})
    return {"parsed_files": parsed_files, "total_async": total_async,
            "flagged": flagged, "flagged_count": len(flagged)}


def self_check() -> bool:
    synthetic = {
        "a.py": "async def bad():\n    return 1\n",
        "b.py": "async def good():\n    await foo()\n    return 1\n",
    }
    r = analyze(synthetic)
    names = {x["name"] for x in r["flagged"]}
    return r["parsed_files"] == 2 and r["total_async"] == 2 and names == {"bad"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=".", help="扫描根源码目录")
    parser.add_argument("--exclude", default=",".join(sorted(DEFAULT_EXCLUDES)),
                        help="逗号分隔的排除目录名")
    parser.add_argument("--only", default=None, help="只统计路径含该子串的文件")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--self-check", action="store_true", help="只跑三侧自检")
    args = parser.parse_args()

    if args.self_check:
        ok = self_check()
        print("async 零 await 自检：" + ("通过" if ok else "失败"))
        return EXIT_OK if ok else EXIT_BAD_USAGE

    root = Path(args.root).resolve()
    if not root.is_dir():
        print("async 零 await 自检：失败")
        print("async 零 await 判定：没量（目录不存在）")
        return EXIT_BAD_USAGE

    excludes = {x.strip() for x in args.exclude.split(",") if x.strip()}
    sources: dict[str, str] = {}
    unread: list[str] = []
    for path in sorted(root.rglob("*.py")):
        if any(part in excludes for part in path.parts):
            continue
        if args.only and args.only not in str(path):
            continue
        try:
            sources[str(path)] = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            unread.append(f"{path} ({type(exc).__name__})")

    selftest_ok = self_check()
    print("async 零 await 自检：" + ("通过" if selftest_ok else "失败"))
    if unread or not sources or not selftest_ok:
        print("async 零 await 判定：没量")
        for u in unread[:10]:
            print("  " + u)
        return EXIT_NOT_MEASURED if sources else EXIT_BAD_USAGE

    report = analyze(sources)
    if report["total_async"] == 0:
        verdict, rc = "没量", EXIT_NOT_MEASURED
    elif report["flagged_count"] > 0:
        verdict, rc = "有退化", EXIT_FOUND
    else:
        verdict, rc = "通过", EXIT_OK
    print("async 零 await 判定：" + verdict)
    if args.json:
        print(json.dumps({**report, "verdict": verdict, "rc": rc}, ensure_ascii=False, indent=2))
    else:
        print(f"解析文件 {report['parsed_files']} 个 / async 函数 {report['total_async']} 个 / 零 await {report['flagged_count']} 处")
        for f in report["flagged"][:50]:
            print(f"  {f['file']}:{f['line']} {f['name']}")
        if report["flagged_count"] > 50:
            print(f"  … 另有 {report['flagged_count'] - 50} 处")
    return rc


if __name__ == "__main__":
    sys.exit(main())
