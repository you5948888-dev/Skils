---
name: silent-corruption-guards
description: "Detect and prevent 'silent corruption' defects — bugs where the program does NOT crash, but returns a plausible-looking wrong number, a misattributed citation, an unfiltered query, or a degraded branch that silently turns missing data into zero. Distilled from 101 rounds of evidence-backed hardening on a FastAPI + Vue3 + multi-agent RAG project. Use when reviewing or writing data pipelines, LLM extraction / citation code, search & statistics APIs, concurrent frontend requests, degradation / fallback paths, or guard tests. Triggers: 静默失真、假绿、口径漂移、降级吞掉、空条件不过滤、伪溯源、样本数虚高、重复回引、随机偶发红、缺失当 0、守卫测试、数据可信度、silent corruption、false green、plausible wrong value。"
---

# 静默失真防线（Silent Corruption Guards）

**核心判据：最危险的缺陷不是报错，是程序照常返回了一个看起来合理的错值。**

崩溃会立刻被测试发现；静默失真不会。它把「没采到」变成 `0` 参与减法、
把「没筛」变成「筛了全库」、把「一条来源」数成「三条来源」、
把「A 页的数字」挂到「B 页的链接」、把「随机采样命中」伪装成「测试稳定」。

本技能把 101 轮取证中反复复现的缺陷收成 10 类可检查模式，并给出取证与守卫方法。

## 何时使用

- 审查或编写数据抽取、统计、搜索筛选、计算、报告生成链路；
- 审查 LLM JSON 解析、来源编号回填、数值回验、可信度评分；
- 审查降级 / 兜底 / 异常处理分支（尤其是 `except ...: continue` 与 `or 默认值`）；
- 审查前端并发加载、轮询、确认框、防重入与错误提示；
- 编写守卫测试，或遇到「测试全绿但结果不对」「偶发红」；
- 做整表走查（配合 `iterative-refinement` §8 细节清单）或代码评审。

## 十类模式（速查表）

| # | 模式 | 典型错误形态 | 修复纪律 |
|---|------|-------------|---------|
| 1 | **空条件即不过滤** | 空城市 → `LIKE '%%'` 匹配全国；`top_k <= 0` 的负切片返回近全量 | 入口归一后先判空并早退；数值上限同步拦下界 |
| 2 | **缺失被当 0** | 成本没采到 → `rent=0` 参与减法，可支配收入虚高；缺失维度被权重归一化吞掉 | 区分「缺失」与「0」：缺失要么走显式先验估值并标 `estimated`，要么不参与计算；加权分母含缺项 |
| 3 | **降级直接丢弃单元** | 单城异常 `continue` 后该城从 `costs` 消失，下游造空对象按 0 算 | 单单元降级必须落到与「没取到数据」同一口径的显式兜底，并留说明行 |
| 4 | **非有限数与异常清单不全** | `float("inf")` 非 `ValueError`，`int(inf)` 抛 `OverflowError`；一条畸形候选打空整轮 | 解析异常清单含 `TypeError/ValueError/OverflowError`；逐条跳过畸形项，不让它冒泡到整批 |
| 5 | **「解析成功」≠「形状可用」** | LLM 返回 `[null, ...]` 仍是 list；字段类型不是契约；`{"error": ...}` 被当成功 | 按元素类型归一；调用方把 `error` 契约当失败；容器类型 + 非空 + 元素类型三层校验 |
| 6 | **伪溯源与样本虚高** | 非法 `source_index` 回退 `results[0]["url"]`；同一 URL 重复回引把孤证刷成「3 源交叉」 | 有检索材料时编号必须解析出有效 URL，无效直接丢弃；样本数按**唯一来源**去重；子串匹配不是数值命中 |
| 7 | **双实现漂移** | 阈值/公式/判据/城市归一在两处各写一份，写入侧与展示侧分叉 | 每个业务概念只留一处权威实现；模型层 validator 挡不住 `model_construct`/反序列化，凡以字符串建 dict 的入口都要 `normalize()` |
| 8 | **边界即异常边界** | import 期裸 `int(get_env())`；后台线程 `try` 外的 import 抛错永久占住并发槽；写盘成功写库失败留孤儿文件 | 配置解析统一告警回落；初始化路径纳入异常边界；不可逆操作顺序为「备份 → 提交 → 清理」，写盘/写库失败互回滚 |
| 9 | **并发与生命周期** | 旧请求晚到覆盖新快照；`finally` 无条件 `loading=false` 打灭新请求；同秒同名文件互相覆盖；连点弹多个确认框 | 可重复触发的加载带序号，响应与 `finally` 都按序号判定；跨 `await` 先捕获 id；文件用独占创建 + 冲突序号；确认框前先占位 |
| 10 | **测试假绿与随机红** | SQLite 默认关外键使「删除成功」假绿；默认 1% 随机采样让必然断言偶发红；真浏览器 e2e 在无 GUI 环境判红 | 外键测试显式 `PRAGMA foreign_keys=ON` 并配反向用例；用例内固定采样边界值；无环境依赖的 e2e 探测不可用则 skip |

## 取证与实施流程

1. **先复现再定性**：用桩化输入（畸形 JSON、`inf`、空字符串、重复编号、单城抛异常）跑出可观测的错误值，记录文件/函数/行号。排除「设计如此」的误报（如文档已声明的降级口径）。
2. **按类归因**：对照上表判断属于哪一类静默失真，检查同一入口是否有兄弟路径（同步/异步、写入/展示、前端/后端、主链路/工具）存在同型缺陷。
3. **在唯一出口修**：把校验/归一/脱敏/降级放到唯一出口（reducer、服务层函数、模型构造点），避免在每个调用方各补一次；复用既有权威实现而非新写一套。
4. **配守卫测试**：每条修复至少一条断言「错误值不再出现」+「正确值仍成立」的双向用例；输入必须是确定性的（固定随机、固定时间、固定序号）。
5. **补账目**：在差距清单/证据登记里写清「复现输入 → 错误形态 → 修复 → 守卫」，数字口径与代码实测同步。

## 使用配套资源

- `references/patterns.md`：10 类模式的真实案例库（文件位置、复现输入、错误值、修复、守卫测试名），可作为整表走查的对照清单。
- `scripts/scan_silent_corruption.py`：轻量静态扫描器，按上述模式标记高风险代码位置（匹配前剔除注释）；用于走查前快速定位候选点，**输出仅为线索，必须人工复现排除误报**。内置三侧自检（敏感性 6/6 类、特异性、非空性），退出码 `0` 扫描完成 / `1` 参数或自检失败 / `3` 没量成（目录不存在或无源码），主路径与自检路径均打印「静默失真扫描判定：…」固定行。

```bash
python <skill目录>/scripts/scan_silent_corruption.py --self-check
python <skill目录>/scripts/scan_silent_corruption.py <项目根目录>
python <skill目录>/scripts/scan_silent_corruption.py <项目根目录> --json
```

## 纪律

- 不把「报错变少」当成「结果变对」：任何修复都要断言下游消费的数值/标签/引用正确。
- 不把「注释说明」当成「执行保证」：注释里写「静默忽略」却没传 `silent: true`，等于没做。
- 不为「让测试变绿」放宽判据（`skip` 整个测试、删断言、加 `pytest.mark.xfail`）；只针对环境不可用的用例做能力探测式 skip。
- 守卫测试本身也必须可复现、能失败：确定性输入，禁止依赖默认随机采样或真实时钟。
