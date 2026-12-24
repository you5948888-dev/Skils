# Skills

个人自研的 AI 协作技能包（Agent Skills）。每个技能是一个独立目录，含 `SKILL.md` 入口与必要的 `references/`、`scripts/`。

## 技能列表

| 技能 | 用途 | 何时触发 |
|------|------|----------|
| [`iterative-refinement`](iterative-refinement/SKILL.md) | 把项目从零或从“能跑”迭代打磨成顶级项目：先对标 / 取证 → 专家讨论并当场裁定 → 指令博弈 + 守卫测试 → 自检门禁（本轮快检 + 节点全量，带耗时预算与延期账本）→ 对账 → 修正文档。零起点先走第 0 轮：多角色专家讨论 → 需求规格 → 指令博弈逐级定稿 → 开工 | “从零搭建”“从 0 开始做一个系统”“迭代完善”“对标顶级”“查漏补缺”“打磨细节”“做一轮迭代”等 |
| [`measurement-ruler-hardening`](measurement-ruler-hardening/SKILL.md) | 加固验收 / 体检 / 检查类脚本，保证“尺子坏了”不会看起来像“一切正常”：九层防线（共享退出码契约、实测下限、三侧自检、可 grep 判定行、消费端只认 0、跨脚本覆盖、判不了分两种、互补判据、运行环境契约）、变异四态分类与锚点校验、门禁成本分层 | 编写、审查或调试任何会打印 pass/fail 结论、问题数量或退出码的脚本时 |
| [`reference-site-replication`](reference-site-replication/SKILL.md) | 把前端按参考站或截图 1:1 复刻：低频一次抓全语料、逐页「同 / 缺 / 多」对照、先改共用壳、组件取值实测单一来源、真浏览器验收先证明「量到了」、守卫不锁长相只锁真实缺陷；附通用裁切体检脚本 | “1:1 复刻”“照抄参考站”“对着抄”“一模一样”“按截图还原”“逐页对齐” |
| [`wiring-audit`](wiring-audit/SKILL.md) | 审计「能力 × 入口 × 消费链」完整性，找出「绿测但生产链路走不到」的悬空：未接线模块 / 符号 / 请求字段、扫描器漏读、尺子清单漂移、文档路径失效；输出精确读数与带理由的豁免清单；附通用请求字段消费审计器 | “接线审计”“能力入口悬空”“字段没人读”“绿测不等于链路通”“扫描器漏读” |
| [`concurrency-state-audit`](concurrency-state-audit/SKILL.md) | 并发 / 缓存 / 多副本 / 跨进程共享资源边界审计：旁路探针与分段计时先取证、本地假上游、守卫打在共享资源边界而非 HTTP 入口、没量成独立退出码；附 `async def` 零 await 审计器 | “并发验收”“多副本”“事件循环阻塞”“缓存失效”“锁与租约”“共享资源边界” |
| [`ownership-leak-matrix`](ownership-leak-matrix/SKILL.md) | 多用户权限归属与信息泄露验收矩阵：身份唯一、归属六处不丢、读写两侧分验、失败文案与日志分开、面积冻结；含用例矩阵与净化清单模板 | “权限验收”“归属隔离”“跨用户访问”“只读接口权限”“错误信息泄露” |
| [`silent-corruption-guards`](silent-corruption-guards/SKILL.md) | 识别并阻断「静默失真」缺陷：程序不报错却返回看似合理的错值（缺失当 0、空条件不过滤、降级丢单元、伪溯源与样本虚高、双实现漂移、假绿与随机红等十类模式）；含 101 轮真实案例库、审计员智能体角色卡与高信号线索扫描器 | “静默失真”“假绿”“口径漂移”“降级吞掉”“空条件不过滤”“伪溯源”“样本数虚高”“缺失当 0”“守卫测试”“数据可信度” |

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
├── measurement-ruler-hardening/
│   └── SKILL.md
├── reference-site-replication/
│   ├── SKILL.md
│   ├── references/replication-checklist.md
│   └── scripts/clip_audit.js
├── wiring-audit/
│   ├── SKILL.md
│   ├── references/audit-playbook.md
│   └── scripts/field_consumption_check.py
├── concurrency-state-audit/
│   ├── SKILL.md
│   ├── references/pitfalls.md
│   └── scripts/async_zero_await_check.py
├── ownership-leak-matrix/
│   ├── SKILL.md
│   └── references/matrix-template.md
└── silent-corruption-guards/
    ├── SKILL.md
    ├── references/
    │   ├── patterns.md
    │   └── auditor-agent.md
    └── scripts/
        └── scan_silent_corruption.py
```

## 使用

把需要的技能目录复制到你的 agent skills 目录（例如 `~/.codebuddy/skills/` 或项目约定的 skills 目录），新开会话即可生效。技能遵循 Agent Skills 格式：`SKILL.md` 的 frontmatter 提供 `name` 与 `description`。

`iterative-refinement` 附带记录脚手架脚本（把 `.iteration-refinement/` 记录目录建在目标项目下）：

```bash
python iterative-refinement/scripts/iteration_log.py init --project <项目目录>
python iterative-refinement/scripts/iteration_log.py next-round --project <项目目录>
python iterative-refinement/scripts/iteration_log.py status --project <项目目录>
```

其他技能附带的通用审计脚本（均可先跑 `--self-check` 验证三侧自检）：

```bash
python wiring-audit/scripts/field_consumption_check.py --root <源码目录> --self-check
python concurrency-state-audit/scripts/async_zero_await_check.py --root <源码目录> --self-check
python silent-corruption-guards/scripts/scan_silent_corruption.py --self-check
python silent-corruption-guards/scripts/scan_silent_corruption.py <项目根目录>
# 浏览器端执行 reference-site-replication/scripts/clip_audit.js，取 JSON 判定
```

## 说明

- 七个技能均为个人原创实践总结，提炼自 AIHub 项目 300+ 轮迭代、64 个验收脚本与 63+ 条真实踩坑复盘，以及 job-analysis-system 项目 101 轮取证加固：`iterative-refinement` 与 `measurement-ruler-hardening` 管流程与尺子可信度，`reference-site-replication` / `wiring-audit` / `concurrency-state-audit` / `ownership-leak-matrix` 管界面复刻、链路完整、并发边界与权限泄露四个专项，`silent-corruption-guards` 管「不报错但结果错」的十类静默失真防线。
- 记录与修订：欢迎提 Issue / PR。使用前请根据自己项目的情况裁剪。
