# Skills

个人自研的 AI 协作技能包（Agent Skills）。每个技能是一个独立目录，含 `SKILL.md` 入口与必要的 `references/`、`scripts/`。

## 技能列表

| 技能 | 用途 | 何时触发 |
|------|------|----------|
| [`iterative-refinement`](iterative-refinement/SKILL.md) | 把项目从零或从“能跑”迭代打磨成顶级项目：先对标 / 取证 → 专家讨论并当场裁定 → 指令博弈 + 守卫测试 → 自检门禁（本轮快检 + 节点全量，带耗时预算与延期账本）→ 对账 → 修正文档。零起点先走第 0 轮：多角色专家讨论 → 需求规格 → 指令博弈逐级定稿 → 开工 | “从零搭建”“从 0 开始做一个系统”“迭代完善”“对标顶级”“查漏补缺”“打磨细节”“做一轮迭代”等 |
| [`measurement-ruler-hardening`](measurement-ruler-hardening/SKILL.md) | 加固验收 / 体检 / 检查类脚本，保证“尺子坏了”不会看起来像“一切正常”：九层防线（共享退出码契约、实测下限、三侧自检、可 grep 判定行、消费端只认 0、跨脚本覆盖、判不了分两种、互补判据、运行环境契约）、变异四态分类与锚点校验、门禁成本分层 | 编写、审查或调试任何会打印 pass/fail 结论、问题数量或退出码的脚本时 |

## 目录结构

```
.
├── README.md
├── iterative-refinement/
│   ├── SKILL.md
│   ├── references/
│   │   ├── iteration-playbook.md
│   │   ├── detail-checklist.md
│   │   └── records-templates.md
│   └── scripts/
│       └── iteration_log.py
└── measurement-ruler-hardening/
    └── SKILL.md
```

## 使用

把需要的技能目录复制到你的 agent skills 目录（例如 `~/.codebuddy/skills/` 或项目约定的 skills 目录），新开会话即可生效。技能遵循 Agent Skills 格式：`SKILL.md` 的 frontmatter 提供 `name` 与 `description`。

`iterative-refinement` 附带记录脚手架脚本（把 `.iteration-refinement/` 记录目录建在目标项目下）：

```bash
python iterative-refinement/scripts/iteration_log.py init --project <项目目录>
python iterative-refinement/scripts/iteration_log.py next-round --project <项目目录>
python iterative-refinement/scripts/iteration_log.py status --project <项目目录>
```

## 说明

- 两个技能均为个人原创实践总结：`iterative-refinement` 整理自个人“从 0 到 1 AI 协作”实践，其中 `references/detail-checklist.md` 为执行补充清单；`measurement-ruler-hardening` 整理自多轮“验收脚本自检”实战经验。
- 记录与修订：欢迎提 Issue / PR。使用前请根据自己项目的情况裁剪。
