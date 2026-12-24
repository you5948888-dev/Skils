#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""field_consumption_check.py —— 接口请求体字段「收下了，有人读吗」（W3 通用审计器）。

用法：
    python field_consumption_check.py --root <源码目录> [--models <模型目录>]
    python field_consumption_check.py --root app --models app --only RAGOptions
    python field_consumption_check.py --self-check

判据：
1. 解析 Pydantic 请求模型（BaseModel / BaseSettings，或类体含 Field(...) 的模型），
   展开全部注解字段（含嵌套模型字段）；
2. 对每个函数，把「参数注解里出现的模型名」与「从该参数出发的属性链」对应起来
   （如 req.options.top_k 同时消费 RAGChatRequest.options 与 RAGOptions.top_k）；
   模型自身方法里的 self.field 也算消费；
3. 全局属性读取计数只作为人工复核线索（global_hits），不直接判消费，
   避免「别的类恰好有同名属性」把未消费字段洗白；
4. 读不出来的文件计入 UNREAD 并判「没量」（退出码 3），不许静默跳过；
5. 自检三侧：敏感性（孤儿字段必须报出）、特异性（被读字段不得报出）、
   非空性（必须真的解析到模型与字段）。

退出码：0 全部消费 / 1 有未消费字段 / 2 参数或自检失败 / 3 没量成。
主路径与成功路径都打印「字段消费判定：...」「字段消费自检：...」两行固定判定。
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

EXIT_OK = 0
EXIT_UNCONSUMED = 1
EXIT_BAD_USAGE = 2
EXIT_NOT_MEASURED = 3

DEFAULT_EXCLUDES = {"__pycache__", ".git", ".venv", "tests", "scripts", "frontend", "docs", "node_modules"}


def py_files(root: Path, excludes: set[str]) -> tuple[dict[str, str], list[str]]:
    """读取目录下全部 .py；返回 (路径->源码, 读不出来的路径列表)。"""
    sources: dict[str, str] = {}
    unread: list[str] = []
    for path in sorted(root.rglob("*.py")):
        if any(part in excludes for part in path.parts):
            continue
        rel = str(path)
        try:
            sources[rel] = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            unread.append(f"{rel} ({type(exc).__name__})")
    return sources, unread


def is_pydantic_model(node: ast.ClassDef) -> bool:
    for base in node.bases:
        if isinstance(base, ast.Name) and ("BaseModel" in base.id or "BaseSettings" in base.id):
            return True
        if isinstance(base, ast.Attribute) and ("BaseModel" in base.attr or "BaseSettings" in base.attr):
            return True
    return any(
        isinstance(item.value, ast.Call) and isinstance(item.value.func, ast.Name)
        and item.value.func.id == "Field"
        for item in node.body if isinstance(item, ast.AnnAssign)
    )


def annotation_names(ann: ast.expr | None) -> set[str]:
    """从注解表达式里抽出所有标识符（兼容 Annotated[M, ...]、Optional[M]、M | None）。"""
    return {n.id for n in ast.walk(ann) if isinstance(n, ast.Name)} if ann else set()


def attr_chain(node: ast.AST) -> str | None:
    """把 a.b.c 还原成完整链；非纯属性链返回 None。"""
    parts: list[str] = []
    cur = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
        return ".".join(reversed(parts))
    return None


def analyze(sources: dict[str, str]) -> dict:
    """纯函数：从源码字典算出模型字段、属性链与未消费清单，供自检与实跑共用。"""
    trees: dict[str, ast.Module] = {}
    for rel, src in sources.items():
        try:
            trees[rel] = ast.parse(src, filename=rel)
        except SyntaxError:
            continue

    models: dict[str, dict] = {}
    for rel, tree in trees.items():
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef) or not is_pydantic_model(node):
                continue
            fields: dict[str, str] = {}
            for item in node.body:
                if not isinstance(item, ast.AnnAssign) or not isinstance(item.target, ast.Name):
                    continue
                name = item.target.id
                if name.startswith("_"):
                    continue
                if "ClassVar" in annotation_names(item.annotation):
                    continue
                fields[name] = annotation_names(item.annotation)
            if fields:
                models[node.name] = {"file": rel, "fields": fields}

    # 全局属性读取计数（线索，不作判定）
    global_reads: Counter[str] = Counter()
    # 参数类型 -> 该参数出发的属性链
    typed_chains: dict[str, set[str]] = defaultdict(set)
    # 模型自身方法里的 self.field
    self_reads: dict[str, set[str]] = defaultdict(set)

    for rel, tree in trees.items():
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute):
                global_reads[node.attr] += 1
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name in models:
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        for sub in ast.walk(item):
                            if isinstance(sub, ast.Attribute) and isinstance(sub.value, ast.Name) \
                                    and sub.value.id == "self":
                                self_reads[node.name].add(sub.attr)
                    elif isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                        # 嵌套模型的注解指向另一个模型
                        continue
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            args = list(node.args.posonlyargs) + list(node.args.args) + list(node.args.kwonlyargs)
            for arg in args:
                ann_models = annotation_names(arg.annotation) & set(models)
                if not ann_models:
                    continue
                for sub in ast.walk(node):
                    if not isinstance(sub, ast.Attribute):
                        continue
                    chain = attr_chain(sub)
                    if chain and chain.split(".")[0] == arg.arg:
                        for m in ann_models:
                            typed_chains[m].add(chain)

    # 嵌套模型字段：父模型注解里提到的模型，允许用子模型参数链消费
    nested_parents: dict[str, set[str]] = defaultdict(set)
    for mname, info in models.items():
        for ann in info["fields"].values():
            for child in ann & set(models):
                nested_parents[child].add(mname)

    results = []
    for mname, info in sorted(models.items()):
        chains = set(typed_chains[mname])
        for parent in nested_parents[mname]:
            chains |= typed_chains[parent]
        consumed_attrs = set(self_reads[mname])
        for chain in chains:
            consumed_attrs.update(chain.split(".")[1:])
        unconsumed = []
        for field_name in info["fields"]:
            if field_name in consumed_attrs:
                continue
            unconsumed.append({"field": field_name, "global_hits": global_reads[field_name]})
        results.append({
            "model": mname,
            "file": info["file"],
            "fields": len(info["fields"]),
            "consumed": len(info["fields"]) - len(unconsumed),
            "unconsumed": unconsumed,
        })
    return {
        "models": len(models),
        "fields": sum(r["fields"] for r in results),
        "global_attr_reads": sum(global_reads.values()),
        "results": results,
    }


def self_check() -> bool:
    """三侧自检：敏感性 + 特异性 + 非空性。"""
    synthetic = {
        "models.py": (
            "from pydantic import BaseModel\n"
            "class Opt(BaseModel):\n"
            "    used: int\n"
            "    orphan: str\n"
        ),
        "api.py": (
            "from models import Opt\n"
            "def route(req: Opt):\n"
            "    return req.used\n"
        ),
    }
    r = analyze(synthetic)
    if r["models"] < 1 or r["fields"] < 2 or r["global_attr_reads"] < 1:
        return False  # 非空性
    hit = next((x for x in r["results"] if x["model"] == "Opt"), None)
    if hit is None:
        return False
    names = {u["field"] for u in hit["unconsumed"]}
    return names == {"orphan"}  # 敏感性：orphan 必报；特异性：used 必不报


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=".", help="扫描根源码目录（默认当前目录）")
    parser.add_argument("--models", default=None, help="模型所在目录（默认同 --root）")
    parser.add_argument("--exclude", default=",".join(sorted(DEFAULT_EXCLUDES)),
                        help="逗号分隔的排除目录名")
    parser.add_argument("--only", default=None, help="只报告模型名含该子串的模型")
    parser.add_argument("--min-models", type=int, default=1, help="模型数下限（非空性）")
    parser.add_argument("--min-fields", type=int, default=1, help="字段数下限（非空性）")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--self-check", action="store_true", help="只跑三侧自检")
    args = parser.parse_args()

    if args.self_check:
        ok = self_check()
        print("字段消费自检：" + ("通过" if ok else "失败"))
        return EXIT_OK if ok else EXIT_BAD_USAGE

    root = Path(args.root).resolve()
    models_root = Path(args.models).resolve() if args.models else root
    if not root.is_dir() or not models_root.is_dir():
        print("字段消费自检：失败")
        print("字段消费判定：没量（目录不存在）")
        return EXIT_BAD_USAGE

    excludes = {x.strip() for x in args.exclude.split(",") if x.strip()}
    model_sources, unread_models = py_files(models_root, excludes)
    sources = dict(model_sources)
    if root != models_root:
        extra, unread_extra = py_files(root, excludes)
        sources.update(extra)
        unread_models.extend(unread_extra)
    if unread_models:
        print("字段消费自检：失败")
        print("字段消费判定：没量（读不出 " + str(len(unread_models)) + " 个文件）")
        for u in unread_models[:10]:
            print("  " + u)
        return EXIT_NOT_MEASURED

    report = analyze(sources)
    rows = report["results"]
    if args.only:
        rows = [r for r in rows if args.only.lower() in r["model"].lower()]
    unconsumed_total = sum(len(r["unconsumed"]) for r in rows)

    if report["models"] < args.min_models or report["fields"] < args.min_fields or report["global_attr_reads"] == 0:
        verdict = "没量"
        rc = EXIT_NOT_MEASURED
    elif unconsumed_total > 0:
        verdict = "有未消费"
        rc = EXIT_UNCONSUMED
    else:
        verdict = "通过"
        rc = EXIT_OK

    selftest_ok = self_check()
    print("字段消费自检：" + ("通过" if selftest_ok else "失败"))
    print("字段消费判定：" + verdict)
    if not selftest_ok:
        print("自检失败，整轮读数作废")
        return EXIT_BAD_USAGE

    if args.json:
        print(json.dumps({**report, "verdict": verdict, "rc": rc}, ensure_ascii=False, indent=2))
    else:
        print(f"模型 {report['models']} 个 / 字段 {report['fields']} 个 / 全局属性读取 {report['global_attr_reads']} 处")
        for r in rows:
            if r["unconsumed"]:
                items = ", ".join(f"{u['field']}(全局命中 {u['global_hits']})" for u in r["unconsumed"])
                print(f"  {r['model']} ({r['file']}): {r['consumed']}/{r['fields']} 已消费；未消费：{items}")
            else:
                print(f"  {r['model']} ({r['file']}): {r['consumed']}/{r['fields']} 已消费")
    return rc


if __name__ == "__main__":
    sys.exit(main())
