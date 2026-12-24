# 静默失真案例库（101 轮取证提炼）

> 每条记录格式：**复现输入 → 错误形态（可观测）→ 修复位置/口径 → 守卫测试**。
> 用途：整表走查时逐类对照，找同型缺陷；不把它当「已修复列表」，而当「下一处可能藏在哪」的检索表。

## 1. 空条件即不过滤

| 案例 | 复现输入 / 错误形态 | 修复与守卫 |
|------|-------------------|-----------|
| 空城市查库 | `city=""` → `city LIKE '%%'` 匹配全国岗位；`query_jobs`/`stats_jobs` 拿外地样本算本城分位 | `tools/jobdb.py` 入口 `normalize()` 后判空早退；`test_advisor_jobdb.py` |
| 负 `top_k` | `results[:top_k]` 遇 `top_k=-1` 不是空而是近全量（Python 负切片反转边界） | 入口拦截 `top_k <= 0`；`test_rag_retrieval_guards.py` |
| 空筛选条件被吞 | 非法日期被 `except Exception` 静默吞掉后返回全量日志，表面「筛了」实际没筛 | 参数校验失败显式 400；`test_logging_system.py` |
| 负 LIMIT | 负 `LIMIT` 在 SQLite 等于不限量，把全库灌进 LLM 上下文 | 工具参数同时设上下界；`test_agent_tools.py` |

## 2. 缺失被当 0

| 案例 | 复现输入 / 错误形态 | 修复与守卫 |
|------|-------------------|-----------|
| 无岗位城市丢成本 | `calculator_node` 无岗位分支构造 `IncomeResult` 未带 `rent`/`living`，已采 1600/1800 被显示成 `—`/None | 补传 `rent=cost.rent, living=cost.living`（gap-list #204） |
| 成本缺口按 0 减法 | 某城异常从 `costs` 消失 → `ensure_costs` 造空对象 → `rent=0` 参与减法，可支配收入虚高 | 单城异常走 `_prior_fallback` 城市先验 + `estimated=True`（#212） |
| 缺项被权重归一化吞掉 | `confidence.evaluate` 只传 `salary=1.0` 也评「强」，缺失维度不计分母 | 缺失项按 0 补齐并参与短板封顶（#197） |
| 空维度算「一项都不会」 | `required_skills` 为空时 `required_match_rate` 返回 0.0 而非 None | 空维度返回 None 且不对缺失权重补分（#188） |
| 面议被当不匹配 | 薪资 `salary_min/max` 为空被过滤掉，面议岗位永远推不出来 | 面议视为「未知」保留；`0`/`None` 按不限处理（D28） |

## 3. 降级直接丢弃单元

| 案例 | 复现输入 / 错误形态 | 修复与守卫 |
|------|-------------------|-----------|
| 单城异常 `continue` | `multi_search` 对郑州抛异常 → `_safe` 返回 None → `collect_cost` 跳过该城 → 两城成本只剩一城 | 按下标对齐 `base`，`None` 城走 `_prior_fallback`（#212）；`test_advisor_cost_trust.py::test_city_exception_falls_back_to_prior_without_dropping_city` |
| 降级分支藏在死分支 | `Whitelist.resolve` 公司反查分支调用不存在的 `_first_url_with`，主链路传空参永不触发 | 补记录 URL 并返回；死分支也要写守卫（#196） |
| 降级开关提前置位 | `_summary_checked` 在迁移失败时也置 True，摘要列永不重试 | 降级开关只在成功之后置位（#194） |
| 主流程子调用降级不冒泡 | 建议模型超时但只判 JD 解析标志，报告把「建议失败」伪装成正常结果 | 降级原因冒泡到顶层 `degraded` 字段（#184） |

## 4. 非有限数与异常清单不全

| 案例 | 复现输入 / 错误形态 | 修复与守卫 |
|------|-------------------|-----------|
| `inf` 候选打空整轮 | `int(float("inf"))` / `"1e309"` 抛 `OverflowError`（不在 `TypeError/ValueError` 中）→ 经 `_safe` 后 `collect_cost` 返回 `([], [])` | 捕获 `(TypeError, ValueError, OverflowError)` 逐条告警跳过（#210）；`test_non_finite_candidate_is_skipped_not_fatal` |
| 测算入参 `inf` | `EstimateRequest(rent=inf)` 过 `ge=0`，`required_gross` 取整抛 `OverflowError` → 500 | schema 拒绝非有限数 + 纯函数兜底 warning（#203） |
| 配置 import 期抛错 | `MAX_RETRY=abc` / `SCORE_THRESHOLD=nan` 让 `graph.nodes` import 即 `ValueError` | `config.env_int/env_float` 告警回落默认（#206） |
| 后台线程 try 外抛错 | `_run` 前置 import/trace 异常在 `try` 外，用户并发槽永久泄漏 | 初始化路径纳入异常边界（#193） |

## 5.「解析成功」≠「形状可用」

| 案例 | 复现输入 / 错误形态 | 修复与守卫 |
|------|-------------------|-----------|
| `[null, ...]` 仍是 list | 建议数组/片段只判 `isinstance(..., list)`，空白面板与 `[object Object]` 被当正常结果 | `_coerce_suggestions` / `_coerce_sections` 逐元素归一（#187） |
| LLM 返回字段类型漂移 | `job: ["后端开发"]` 被 `_clean` 当字符串 → `TypeError` 打断研究 | `_as_text` 类型归一（#201） |
| `{"error": ...}` 当成功 | 函数正常返回但内容含 error，界面显示 parsed 而字段全空 | 调用方按 error 契约判失败（#185 邻域） |
| 解析分支漏校验 | 代码块分支漏 `"tool" in data`，把用户要的 JSON 示例当工具调用执行 | 解析器每个分支都写同一组校验条件 |
| 模型 JSON 当权威 | 模型自报 `salary_stats_used=False`、`salary_n=1`，与 calculator 全量 n=8 矛盾 | 可信度结论由代码算好，LLM 只负责解读（#205） |

## 6. 伪溯源与样本虚高

| 案例 | 复现输入 / 错误形态 | 修复与守卫 |
|------|-------------------|-----------|
| 非法编号回退首条结果 | `source_index=99` 回退 `results[0]["url"]`，2500 的数字挂到正文写着 2400 的链接，`verify_level=2` | 有 `results` 时编号必须解析出有效 URL，无效丢弃（#211）；`test_invalid_source_index_is_not_attributed_to_first_result` |
| 重复回引刷样本 | 三个候选同引 `source_index=1`，`samples=3`、标题「3 个来源取中位」，实际仅 1 个 URL | 按 URL 去重，重复只留首条（#211）；`test_duplicate_source_is_not_counted_multiple_times` |
| 子串数值回验 | `8000` 命中 `18000`、`7-8k` 命中 `17-18k`，虚假 L3 进引用与计算 | `provenance.py` 数字边界匹配（#195） |
| 同域名多源 | 同域名 3 条被当多源交叉 | `domains_n` 计源，权威域名双封顶（AC-26） |
| 白名单剥离不同步样本 | URL 被剔除后仍显示「估值」+「2 个来源取中位」自相矛盾 | 剥链接时 `samples=0, estimated=True`（#179 邻域） |

## 7. 双实现漂移

| 案例 | 复现输入 / 错误形态 | 修复与守卫 |
|------|-------------------|-----------|
| 阈值两处定义 | `state.py` 写 `MIN_REAL_JOBS=2`，`contract.py` 写 3，同一数据两个结论 | 阈值唯一定义在 `contract.py`；`test_thresholds_have_single_definition` |
| 统计判据两处 | calculator 认身份用全量 n=8，reporter 只认 `sufficient` 写「真实岗位 1 条」 | 抽出 `reporter.salary_stats_used()` 两处共用（#205） |
| 公式两处 | `months_of` 有越界回落 12，`_month_equiv` 没有，60 薪放大 5 倍 | 共用 `job_service._month_equiv()`（D28） |
| 城市名未归一 | `CityCost.model_construct(city="杭州市")` 绕过 validator，`ensure_costs` 以原始 `c.city` 建 dict 匹配不到「杭州」，已采字段丢失 | 先过 `merge_costs` 归并 + `normalize()` 索引（#213） |
| 同步/异步两份实现 | 同步 `get(key,{})`、异步 `or {}`，在 `null` 上分叉成「网页正常、Agent 炸」 | 共用解析函数 |
| 版本四处漂移 | main.py / CHANGELOG / PROGRESS / README badge 不同步 | `test_docs_consistency.py` 锁定四处一致 |

## 8. 边界即异常边界

| 案例 | 复现输入 / 错误形态 | 修复与守卫 |
|------|-------------------|-----------|
| 备份在 commit 之后 | 合并删除先 commit 后写备份，写失败已不可逆删行 | 顺序改为「备份 → 提交 → 清理索引」，失败回滚（#192） |
| 写盘 + 写库非原子 | DB 提交失败，刚写的文件无主留在静态目录 | 失败删文件并回滚；列宽在入口截断 |
| 批量 DELETE 不走 ORM 级联 | `query.delete()` 撞外键 1451，SQLite 默认静默留孤儿 | 每个删除入口显式 `purge_job_references`（#189）；测试开 `PRAGMA foreign_keys=ON` + 反向用例 |
| 新增列漏迁合并白名单 | `salary_months`/`work_mode` 一合并就静默丢 | 迁移与合并/恢复白名单同步（#190） |
| 索引覆写非原子 | 磁盘满时把 BM25 索引写成半截 pickle，检索悄悄变空 | 临时文件 + 原子替换 |
| 日志唯一出口 | 中间件脱敏、告警 `_persist` 没脱敏，PII 入库 | 统一到 `log_service.add_log` 脱敏（#179） |

## 9. 并发与生命周期

| 案例 | 复现输入 / 错误形态 | 修复与守卫 |
|------|-------------------|-----------|
| 旧请求晚到 | 筛选/轮询/重载并发，`finally` 无条件 `loading=false` 打灭新请求加载态 | 请求带递增序号，响应与 `finally` 都按序号判定 |
| 轮询双生命周期 | 清掉定时器不等于停掉在途响应，卸载后仍弹提示到别人页 | 定时器 + 在途请求各自有中止闸 |
| 防重入误用 | 对「操作后必须重拉」的加载函数加防重入，连必要刷新一起吞掉 | 防重入只用于写操作；加载类用序号 |
| 跨 `await` 的当前 id | 用户切走后草稿落到另一个对象上 | 发请求前捕获 id 并校验；共享句柄清理校验「仍是自己的句柄」 |
| 同秒同名文件 | 同城同对并发任务同秒完成，后写覆盖先写 | `_write_report` 用 `open(..., "x")` 独占创建，冲突追加序号（#208） |
| 连点弹多个确认框 | 确认框弹出前未占位，连点叠多个弹窗 | 先 `logining.value = true` 再 `confirm`，取消时复位 |
| 首次建连并发 | 两城并行首次 `_connect` 无锁各建一条连接，后写覆盖全局、另一条泄漏 | `_connect_lock` 串行化连接/ping（#199） |
| 随机采样守卫 | 默认 `LOG_SAMPLE_RATE=0.01` 让「必然不落库」断言约 1% 概率红 | 用例内固定 `LOG_SAMPLE_RATE=0.0`（#209） |

## 10. 测试假绿与环境契约

| 案例 | 复现输入 / 错误形态 | 修复与守卫 |
|------|-------------------|-----------|
| SQLite 外键默认关 | 三条「删除成功」全绿，实际 MySQL 上撞 1451 | `PRAGMA foreign_keys=ON` + 不清理直接删应抛 `IntegrityError` 的反向用例（D26） |
| 真浏览器 e2e 无 GUI | 无 Chromium 时 `assert _match_by_profile(profile)` 判红，阻塞全量回归 | 能力探测 `_chromium_available()` 不可用则 `pytest.skip`，有浏览器时判据不变 |
| 延迟 import 掩盖缺依赖 | 启动与 200+ 测试全绿，真上传简历才炸 pypdf/python-docx 缺失 | 装完依赖后跑真实链路验一遍 |
| 纯源码断言不看运行 | 注释写「静默忽略」但没传 `silent: true`，契约断言只看注释会假绿 | 前端契约测试用函数体切片 + 顺序断言（`test_crawl_manager_page.py`） |

---

## 走查用法

对一个尚未整表走查的功能，按本表 10 类逐条问：
1. 这个入口的空值/负数值会退化成「不过滤」吗？
2. 缺失字段会被默认 0 带进减法、均值或排名吗？
3. 单单元降级是显式兜底，还是直接 `continue` 丢掉？
4. 解析异常清单覆盖 `OverflowError` 吗？畸形项会打空整批吗？
5. 解析成功后，元素类型、非空、`error` 契约都校验了吗？
6. 样本数/引用数按唯一来源去重吗？编号回退会造伪溯源吗？
7. 同一阈值/公式/判据/归一有几处实现？validator 之外的入口都归一了吗？
8. import 期、线程初始化、写盘写库顺序、不可逆操作备份顺序都安全吗？
9. 可重复触发的请求带序号吗？文件创建独占吗？确认框前占位吗？
10. 守卫测试是否确定性、有反向用例、且不会因环境缺失误判红？
