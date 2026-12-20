#!/usr/bin/env python3
"""迭代记录脚手架与状态统计（iterative-refinement 技能配套脚本）。

在目标项目下维护 .iteration-refinement/ 记录目录，使"决策 / 实证 / 纪要 /
差距清单 / 明确不做"可留痕、可对账。

子命令：
    init        [--project DIR] [--force]   脚手架记录目录与模板文件
    next-round  [--project DIR]             轮次 +1 并输出新轮号
    status      [--project DIR]             统计轮次/记录条数并核对账实一致性

status 退出码（硬判据，判负不是提示）：
    0  账实一致，且无未还款的门禁延期
    1  记录漂移（轮次重复/断档、state.json 与纪要最大轮号不符、
       spec 状态未标等）——先补齐再继续
    2  记录一致，但有未还款的门禁延期（交付状态：未验收）

示例：
    python iteration_log.py init --project ./my-app
    python iteration_log.py next-round --project ./my-app
    python iteration_log.py status --project ./my-app

记录格式规范见 references/records-templates.md。
"""

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

RECORDS_DIRNAME = ".iteration-refinement"

if sys.platform == "win32":
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


# --------------------------------------------------------------------------
# 模板（骨架在围栏代码块内，便于复制；完整格式说明见 references/records-templates.md）
# --------------------------------------------------------------------------

GAP_LIST_TEMPLATE = """# 顶级对标差距清单

> 基准来源：（待填：对标了哪些顶级/开源项目，含版本与日期）
> 维护规则：每轮迭代后更新；清零项把状态改为 ✅ 并填写闭环轮次。
> 状态图例：⬜ 未闭环；✅ 已清零。

## 功能级差距

| # | 功能 | 顶级做到什么程度 | 我们现状 | 状态 | 闭环轮次 |
|---|------|----------------|---------|------|---------|

## 细节级差距

| # | 功能 | 细节项(§8 编号) | 顶级表现 | 我们现状 | 状态 | 闭环轮次 |
|---|------|---------------|---------|---------|------|---------|

## 工程水准差距

| # | 维度(测试/文档/可靠性/可维护性) | 顶级水平 | 我们现状 | 状态 | 闭环轮次 |
|---|------|---------|---------|------|---------|

<!-- 数据行格式（复制一行填写；状态列填未闭环方块或已清零对勾）：

| 1 | 功能名 | 顶级表现 | 我们现状 | ⬜ |  |

-->
"""

OUT_OF_SCOPE_TEMPLATE = """# 明确不做清单

> 规则：每个"不做"必须写明理由，防止范围无限膨胀。无理由不得登记。

| # | 事项 | 理由 | 登记轮次 |
|---|------|------|---------|

<!-- 数据行格式：

| 1 | 事项 | 理由 | 第 N 轮 |

-->
"""

DECISIONS_TEMPLATE = """# 决策记录（D1~Dn）

> 规则：裁定必须留痕——谁提出、裁定是什么、理由是什么。说不清理由的需求不存在。
> 零起点第 0 轮的“来源缺口”可填“初始专家讨论（第 0 轮）”，轮次填“第 0 轮”。

<!-- 新增条目骨架（复制到下方并把 D01 递增）：

## D01
- 来源缺口：
- 提出角色：
- 分歧：
- 裁定：
- 理由：
- 轮次：第 1 轮

-->
"""

EVIDENCE_TEMPLATE = """# 实证登记（#1~#n）

> 规则：每个坑记录 现象 → 根因 → 修复 → 守卫测试。取证结论必须可复现、能指向具体位置。

<!-- 新增条目骨架（复制到下方并把 #001 递增）：

## #001
- 现象：
- 根因：
- 修复：
- 验证：
- 守卫测试：
- 轮次：第 1 轮

-->
"""

MINUTES_TEMPLATE = """# 讨论纪要

> 规则：每轮记录"该做什么、怎么做、哪些不做"。分歧当场裁定，对账结果必填。
> 零起点项目先在 minutes.md 记 "## 第 0 轮"（初始议题讨论，不调用 next-round），第 1 轮起再用 next-round 取轮号。

<!-- 新增条目骨架（复制到下方并把轮号递增）：

## 第 1 轮
- 议题：
- 参与角色：
- 结论：做 X / 怎么做 Y / 不做 Z（理由）
- 待办：
- 对账（上一轮承诺）：

-->
"""

GATES_TEMPLATE = """# 门禁与延期账本

> 规则：每轮快检必过（目标 ≤1–2 分钟）；全量门禁按节点执行（里程碑 / 合并前 / 发版前 / 连续 N 轮 / 风险面变更 / 夜间 CI）。
> 用户因耗时叫暂停 = 正当延期，但必须登记并写明解锁条件；未还款项 status 会计入，交付状态为「未验收」。
> 延期期间读数只能写「快检通过 / 全量未执行」；全量读数与单独跑过的子集读数分字段记录。
> 状态列填 进行中 / 已还款；还款后填还款轮次。

| # | 起始轮 | 覆盖轮次 | 延期门 | 原因 | 裁定人 | 解锁条件 | 还款轮次 | 状态 |
|---|--------|----------|--------|------|--------|----------|----------|------|

<!-- 数据行格式（状态填 进行中；还款后改成 已还款 并填还款轮次，一行一条）：

| 1 | 120 | 120-125 | 全量回归+全量变异 | 单次约 1 小时，用户叫停 | 用户 | 下次合并前 |  | 进行中 |

-->
"""

SPEC_TEMPLATE = """# 需求规格（R1~Rn）

> 用途：把第 0 轮专家讨论的产出收敛成可验收的需求基线——指令博弈、守卫测试、迭代验收都以它为准。
> 规则：只写“要什么、做到什么算对”，不写设计说明；每条需求必须有可客观判定的验收标准与出处。
> 状态图例：⬜ 未实现；✅ 已实现并验证（以守卫测试或实测为准）。
> 零起点第 0 轮产出；迭代期新增/变更需求同步追加（文档不允许落后于代码）。

| 编号 | 需求 | 优先级 | 验收标准（可客观判定） | 边界/异常 | 出处 | 状态 |
|------|------|--------|----------------------|----------|------|------|

<!-- 数据行格式（复制一行填写；编号从 R001 递增，status 按首列编号与状态列计数）：

| R001 | 需求描述 | P0 | 满足……时可判定为通过 | 空输入/超长/权限不足时…… | D01（第 0 轮） | ⬜ |

-->
"""

TEMPLATES = {
    "spec.md": SPEC_TEMPLATE,
    "gates.md": GATES_TEMPLATE,
    "gap-list.md": GAP_LIST_TEMPLATE,
    "out-of-scope.md": OUT_OF_SCOPE_TEMPLATE,
    "decisions.md": DECISIONS_TEMPLATE,
    "evidence.md": EVIDENCE_TEMPLATE,
    "minutes.md": MINUTES_TEMPLATE,
}


# --------------------------------------------------------------------------
# 工具函数
# --------------------------------------------------------------------------

def records_dir(project):
    return Path(project).resolve() / RECORDS_DIRNAME


def read_text(path):
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""


def load_state(rdir):
    state_file = rdir / "state.json"
    if state_file.exists():
        try:
            return json.loads(state_file.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            pass
    return {"round": 0, "created": None, "project": None}


def save_state(rdir, state):
    (rdir / "state.json").write_text(
        json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def clean_text(text):
    """剔除 HTML 注释与围栏代码块，避免统计到模板骨架。"""
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    out = []
    in_fence = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            out.append("")
            continue
        out.append("" if in_fence else line)
    return "\n".join(out)


def count_headings(text, pattern):
    """统计（剔除注释与代码块后）匹配 pattern 的标题行数。"""
    return len(re.findall(pattern, clean_text(text), re.MULTILINE))


def iter_table_rows(text):
    """产出 markdown 表格的数据行单元格列表（跳过表头与分隔行）。"""
    for line in clean_text(text).splitlines():
        s = line.strip()
        if not s.startswith("|"):
            continue
        if set(s) <= set("|-: "):
            continue
        yield [c.strip() for c in s.strip("|").split("|")]


def gap_stats(text):
    """统计差距清单的未闭环 / 已清零条数（仅表格数据行）。"""
    open_n = closed_n = 0
    for cells in iter_table_rows(text):
        if any(kw in c for c in cells for kw in ("状态", "编号")):
            continue
        for c in cells:
            open_n += c.count("\u2b1c")   # ⬜
            closed_n += c.count("\u2705")  # ✅
    return open_n, closed_n


def count_filled_rows(text, header_keywords, value_index=1):
    """统计第 value_index 列非空的数据行数（用于明确不做清单）。"""
    n = 0
    for cells in iter_table_rows(text):
        if any(kw in c for c in cells for kw in header_keywords):
            continue
        if len(cells) > value_index and cells[value_index]:
            n += 1
    return n


def spec_stats(text):
    """统计需求规格的需求条数及状态（未实现 ⬜ / 已实现并验证 ✅）。"""
    total = open_n = done_n = 0
    for cells in iter_table_rows(text):
        if cells and re.fullmatch(r"[A-Za-z]{1,4}[-_]?\d+", cells[0]):
            total += 1
            row = " ".join(cells)
            if "\u2705" in row:
                done_n += 1
            elif "\u2b1c" in row:
                open_n += 1
    return total, open_n, done_n


def minute_rounds(text):
    """返回 minutes.md 中所有 '## 第 N 轮' 的轮号列表（保留顺序与重复）。"""
    return [int(m) for m in re.findall(r"^##\s*第\s*(\d+)\s*轮", clean_text(text), re.MULTILINE)]


def gate_stats(text):
    """统计 gates.md：返回 (总条数, 已还款数, 进行中行文本列表)。"""
    total = repaid = 0
    open_rows = []
    for cells in iter_table_rows(text):
        if any(kw in c for c in cells for kw in ("起始轮", "延期门")):
            continue
        row_text = " ".join(cells).strip()
        if not row_text:
            continue
        total += 1
        status_cell = cells[-1] if cells else ""
        if "已还款" in status_cell:
            repaid += 1
        else:
            open_rows.append(row_text)
    return total, repaid, open_rows


# --------------------------------------------------------------------------
# 子命令
# --------------------------------------------------------------------------

def cmd_init(args):
    rdir = records_dir(args.project)
    project_root = Path(args.project).resolve()

    if not project_root.exists():
        print(f"[错误] 项目目录不存在：{project_root}")
        return 1

    if rdir.exists() and not args.force:
        print(f"[跳过] 记录目录已存在：{rdir}")
        print("       如需补齐缺失文件请加 --force（不会覆盖已有内容）")
        return 1

    rdir.mkdir(parents=True, exist_ok=True)

    created = []
    for name, content in TEMPLATES.items():
        target = rdir / name
        if target.exists():
            continue
        target.write_text(content, encoding="utf-8")
        created.append(name)

    state_file = rdir / "state.json"
    if not state_file.exists():
        save_state(rdir, {
            "round": 0,
            "created": datetime.now().isoformat(timespec="seconds"),
            "project": str(project_root),
        })

    print(f"[完成] 记录目录：{rdir}")
    if created:
        print("       新建文件：" + "、".join(created))
    else:
        print("       全部文件已存在，无需补齐")
    print("       提示：零起点项目先走 playbook §0A（第 0 轮专家讨论 → 需求规格 spec.md）")
    print("       已有项目先完成 §0 顶级对标，把差距写入 gap-list.md")
    print("       下一步：已有项目执行 next-round 取轮号；零起点项目直接在 minutes.md 写 '## 第 0 轮'")
    print("       门禁耗时 / 延期 / 还款写入 gates.md；status 会核对账实并给退出码 0/1/2")
    return 0


def cmd_next_round(args):
    rdir = records_dir(args.project)
    if not rdir.exists():
        print(f"[错误] 记录目录不存在：{rdir}")
        print("       请先执行：python iteration_log.py init --project " + args.project)
        return 1

    state = load_state(rdir)
    state["round"] = int(state.get("round") or 0) + 1
    state["project"] = state.get("project") or str(Path(args.project).resolve())
    save_state(rdir, state)

    print(f"[轮次] 第 {state['round']} 轮")
    print(f"       请在 minutes.md 追加 '## 第 {state['round']} 轮' 小节，并登记本轮决策与实证。")
    return 0


def cmd_status(args):
    rdir = records_dir(args.project)
    if not rdir.exists():
        print(f"[错误] 记录目录不存在：{rdir}")
        print("       请先执行：python iteration_log.py init --project " + args.project)
        return 1

    state = load_state(rdir)
    current_round = int(state.get("round") or 0)

    decisions = count_headings(read_text(rdir / "decisions.md"), r"^##\s*D\d+")
    evidence = count_headings(read_text(rdir / "evidence.md"), r"^##\s*#\d+")
    rounds_list = minute_rounds(read_text(rdir / "minutes.md"))
    rounds_unique = sorted(set(rounds_list))
    rounds = len(rounds_list)
    max_heading_round = max(rounds_unique) if rounds_unique else 0
    gap_open, gap_closed = gap_stats(read_text(rdir / "gap-list.md"))
    gap_total = gap_open + gap_closed
    out_scope = count_filled_rows(read_text(rdir / "out-of-scope.md"), ("事项", "理由"))
    spec_total, spec_open, spec_done = spec_stats(read_text(rdir / "spec.md"))
    gate_total, gate_repaid, gate_open_rows = gate_stats(read_text(rdir / "gates.md"))
    gate_open = len(gate_open_rows)

    print("迭代状态总览")
    print("  项目目录：" + str(Path(args.project).resolve()))
    print(f"  当前轮次：第 {current_round} 轮")
    print(f"  讨论纪要：{rounds} 节（去重 {len(rounds_unique)} 轮，最大轮号 {max_heading_round}）")
    print(f"  需求规格：{spec_total} 条需求（未实现 {spec_open} / 已实现并验证 {spec_done}）")
    print(f"  决策记录：{decisions} 条")
    print(f"  实证登记：{evidence} 条")
    print(f"  差距清单：共 {gap_total} 项（未闭环 {gap_open} / 已清零 {gap_closed}）")
    print(f"  明确不做：{out_scope} 条")
    print(f"  门禁账本：延期 {gate_total} 项（已还款 {gate_repaid} / 进行中 {gate_open}）")

    errors = []   # 账实漂移：硬错误，返回 1
    notes = []    # 提醒：不单独决定退出码

    # --- 轮次重复 ---
    seen = set()
    dups = []
    for r in rounds_list:
        if r in seen and r not in dups:
            dups.append(r)
        seen.add(r)
    if dups:
        errors.append("讨论纪要轮次重复：" + "、".join(f"第 {r} 轮" for r in dups))

    # --- 轮次断档（只查最小~最大之间，不要求从第 1 轮接续）---
    if len(rounds_unique) >= 2:
        present = set(rounds_unique)
        missing = [r for r in range(rounds_unique[0], rounds_unique[-1] + 1) if r not in present]
        if missing:
            errors.append("讨论纪要轮次断档：缺 " + "、".join(f"第 {r} 轮" for r in missing))

    # --- state.json 与纪要最大轮号对账 ---
    if rounds_unique:
        if max_heading_round > current_round + 1:
            errors.append(
                f"state.json 轮次落后：计数第 {current_round} 轮 < 纪要最大第 {max_heading_round} 轮"
                "（记录已脱节，请先补齐轮次账）"
            )
        elif current_round > max_heading_round + 1:
            errors.append(
                f"state.json 轮次超前：计数第 {current_round} 轮 > 纪要最大第 {max_heading_round} 轮 + 1"
            )
    elif current_round > 0:
        errors.append(f"state.json 计到第 {current_round} 轮，但 minutes.md 没有任何轮次纪要")

    # --- 需求规格状态未标 ---
    unmarked = spec_total - spec_open - spec_done
    if unmarked > 0:
        errors.append(f"需求规格有 {unmarked} 条未标状态（⬜/✅）——请按实测更新状态列")

    # --- 提醒 ---
    if current_round == 0 and rounds > 0 and spec_total == 0:
        notes.append("第 0 轮已有纪要但需求规格为空——零起点项目请整理 spec.md；已有项目轻量模式可忽略")
    if gap_total == 0:
        notes.append("差距清单为空——是否尚未完成 §0 顶级对标？（零起点项目先走 playbook §0A 第 0 轮）")
    if gap_total > 0 and gap_open == 0 and evidence == 0:
        notes.append("差距已清零但无实证登记——请确认守卫测试是否落实")
    if current_round > 0 and decisions == 0:
        notes.append("已进入轮次但无决策记录——分歧是否当场裁定并留痕？")
    if gate_total == 0:
        notes.append("门禁账本为空——如门禁耗时尚无记录或全量门禁尚未执行，请在 gates.md 登记")

    if errors:
        print("  漂移（硬错误）：")
        for e in errors:
            print("    - " + e)
    if notes:
        print("  提醒：")
        for w in notes:
            print("    - " + w)
    if gate_open:
        print(f"  交付状态：未验收（有 {gate_open} 项门禁延期未还款）")
        print("  门禁欠账：")
        for row in gate_open_rows[:10]:
            print("    - " + row)
        if len(gate_open_rows) > 10:
            print(f"    - … 另有 {len(gate_open_rows) - 10} 项")

    if errors:
        return 1
    if gate_open:
        return 2
    return 0


def main():
    parser = argparse.ArgumentParser(
        prog="iteration_log.py",
        description="迭代记录脚手架与状态统计（iterative-refinement 技能配套）",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="脚手架 .iteration-refinement/ 记录目录")
    p_init.add_argument("--project", default=".", help="目标项目目录（默认当前目录）")
    p_init.add_argument("--force", action="store_true", help="补齐缺失文件（不覆盖已有内容）")
    p_init.set_defaults(func=cmd_init)

    p_next = sub.add_parser("next-round", help="轮次 +1 并输出新轮号")
    p_next.add_argument("--project", default=".", help="目标项目目录（默认当前目录）")
    p_next.set_defaults(func=cmd_next_round)

    p_status = sub.add_parser("status", help="统计轮次与各类记录条数")
    p_status.add_argument("--project", default=".", help="目标项目目录（默认当前目录）")
    p_status.set_defaults(func=cmd_status)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
