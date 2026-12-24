# 接线审计执行细则

## 1. 建图：别用 grep 代替调用关系

- `app/` 模块级：用 AST 抽取 `import` / `from ... import`，从入口（如 `app.main`）做可达性遍历；
  记录 `MEASURED_MODULES`（总模块数）、`MEASURED_REACHABLE`（可达数）、`MEASURED_UNWIRED`（不可达数），
  三者要能对上账。
- 符号级：在可达模块里收集类/函数定义，再查全仓 `Name` / `Attribute` / `raise` / 装饰器引用；
  包 `__init__` 的「再导出」不算使用（要查有没有人真正调包里的符号）。
- 请求字段级：解析路由函数的 Pydantic 参数类型（含嵌套模型），逐层展开字段，
  再查执行链上是否存在对该字段的属性读取。

## 2. 逐类判据细则

### W1 模块可达
- 每个不可达模块都必须出现在 `UNWIRED` 登记表并写理由；
- 登记数与实际遍历结果**精确相等**（不是 ≤ 下限）；
- 接进链路时同轮撤条，并留 `MEASURED_*` 读数作「删干净」的证据。

### W2 符号被调用
- 典型陷阱：异常类被定义在 `app/exceptions/`、`exception_factory.py` 建了映射表，
  但没有任何一处 `raise`；测试拿死类测契约 → 门 A 绿替不存在的行为背书。
- 判据要能区分「被引用」与「被执行/被抛出」；测试注释里写的「仍被引用」不算证据，
  由尺子当场量出来。

### W3 请求字段被消费
- 嵌套模型也算请求体（`req.options` 带进 `RAGOptions`，其字段一样要有人读）；
- 「字段收下后没人读」不会报错、不会空态、不会少画卡片：前端照发、后端照 200，
  门 C 取值链（前端取了没有）与门 D 页面走查（画没画出来）**都看不见**；
- 用 `scripts/field_consumption_check.py` 先量一轮，再按字段逐个确认读点。

### W7 扫描器文件覆盖
决定性实验模板：把目标目录里一个文件临时移走（如 API 文件 27→26），
看扫描器读数是否随之变化。若下限是 240、只从 251 掉到 246，下限根本看不见少读。
修法两处一起做：
1. 扫描器内部：`UNREAD_FILES.append((path, exc_name))` + 一条 `record(not UNREAD_FILES, ...)` 判负；
2. 跨脚本覆盖尺子：在真实文件系统上量「登记文件扫描器看得见几个」，**精确相等 `n != exp`**，
   多读也判负；自检要验阈值敏感性。

### W8 尺子清单对账
- `final_sweep` 与 `verify_ui_all.sh` 各自手抄一份清单 → 必然漂移；
- 对账尺子判：A 里每把都在 B 里被调用或在 `STATIC_ONLY` 豁免表里；
  B 调用的每把 `check_*.py` 都登记在 A 里；豁免条目不许腐烂（仍在该在的地方、且确实没被 shell 调）。

### W9 文档路径
- 全仓 `.md` 的路径与行号机械核对；文档写「已删除的文件」比没写更危险，
  新人照着改系统。文档是链路的一部分，不是装饰。

### W10 / W11 静态守卫本身
- W10：守卫断言读的文件不存在 / 路径常量拼错 / 相对 cwd 单跑红整套绿 → 反查目标存在性；
- W11：读源码断子串的守卫，若 token 只活在注释里就是恒真；用 `code_only()` 去注释与 docstring，
  并给每条静态守卫配变异锚点。

## 3. 豁免清单模板

```markdown
| # | 形态 | 路径 / 符号 | 理由 | 登记轮次 | 解锁条件 |
|---|------|-------------|------|----------|----------|
| 1 | W1 未接线模块 | app/xxx/adapter.py | 供未来 X 场景使用，当前无入口 | 第 N 轮 | 上线 X 时接线或删除 |
```

- 白名单按 `(路径, 指纹, 规则)` 逐条放行，禁止路径级整文件放行；
- 审计输出本身不许打印密钥或敏感内容，只报路径 / 规则 / 指纹。

## 4. 「0 是真的」证明清单

删空任何登记表时，必须同时留下：

- `MEASURED_FILES`：真实文件系统上的目标文件数；
- `MEASURED_PARSED`：成功解析的路由 / 模型 / 字段数；
- `MEASURED_UNREAD`：读不出来的文件数 = 0（判负项）；
- `MEASURED_SCAN`：扫描器实际扫到的对象数；
- 与登记表 `0` 同轮打印，且由变异证明「重新断一根线会变红」。

## 5. 项目实证索引（AIHub）

- 第 114 轮 `check_unwired_modules.py`：32 个未接线模块，`app/ai_models/` 整代适配层；
- 第 116 轮 `check_unwired_symbols.py`：20 个异常类只有 1 个被 raise；
- 第 114 轮 `check_request_field_consumption.py`：`RAGOptions` 四个字段收下无人读；
- 第 46 轮 `check_scanner_file_coverage.py`：移走 API 文件后读数只掉 5、下限 240 看不见；
- 第 103 轮 `check_ruler_registry.py`：`verify_ui_async.py` 只在 `final_sweep` 里；
- 第 115 轮 `check_doc_file_references.py`：一次量出 56 处失效路径；
- 第 44/39 轮 `check_guard_targets_exist.py` / `check_static_guard_teeth.py`。
