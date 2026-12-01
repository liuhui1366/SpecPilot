# SpecPilot · 芯片规范变更影响审查 Agent

DEMO 的待机电流上限从 10 µA 收紧到 8 µA。一条 9 µA 的测量能否直接重新判定，取决于型号、时间、温度和电源条件。SpecPilot 对比两个发布快照，核查批次记录，通过工具调用补查原始日志，并在工程师确认后创建复测工单。

![影响清单、双侧规范证据与复测草稿](docs/console.jpg)

[69 秒字幕演示](docs/demo.webm) · [12 题证据调查对照](evaluation/investigation.md) · [首版评测](evaluation/README.md) · [测量记录](data/records.csv)

## 本机运行

工作台的三个「完整 C01」场景演示了字段齐全时的定向核验。选择混合路由，从同一条默认指令开始：9 µA、25 °C 在新版超限，系统检查原始日志与关联传感器；测量一致时进入待复核，原始记录 25 °C 与传感器 31 °C 冲突时保留两处读数并进入待补证。改为 7 µA 时新旧两版均通过，额外查询为零。若完整记录初判新版超限且原始日志已引用运行单，但未获得关联传感器实测值，系统暂缓超限结论。[18 题独立留出评测](evaluation/blind-study.md)

准备 Python 3.10+ 和一套带 `javac` 的 JDK 8 或 17，确保 `java` 和 `javac` 来自兼容版本。Python 运行时仅使用标准库。Java 工单用到的 Apache Derby 已随项目提供。默认离线策略可以完整演示和建单。

```powershell
cd E:\demo\SpecPilot
python app.py
```

打开 [本地工作台](http://127.0.0.1:8765)，保留默认指令，点击「运行审查」。展开批次 C 和新旧规范原文；再点击「确认并创建工单」，刷新页面核对同一回执。把「证据场景」切换到「运行单 R-17 · 设定 25 / 实测 31 °C」，重新运行并展开批次 C。相同指令下，C 从待复核变为需复测。切换到「模拟日志缺失」则进入待补证。工作台的「历史任务」可以重新打开已有任务。演示数据库使用历史业务时钟 **2026-11-29**，其中“上周”固定为 11 月 16 至 22 日。

| 批次 | 原始记录 | 实际业务结果 |
| --- | --- | --- |
| A | 9 µA，25 °C，3.3 V | 原通过、新版超限，待工程师复核 |
| B | 0.007 mA，同条件 | 换算为 7 µA，两版均通过 |
| C | 9 µA，原记录缺温度 | 日志能证明 25 °C 时重新判定；缺失时保留未知 |
| D | 9 µA，仅测过 85 °C | 范围内没有 25 °C 的可用记录，生成复测草稿 |

## 真实模型

选择「混合路由 · 按需调用模型」可以查看每条记录采用规则或调用模型的依据。先运行「运行单 R-17 · 实测 25 °C」，展开批次 C，可见结构化 run_id 直接触发设备查询。再用同一条指令运行「交接备注 · 含作废单号」，规则跳过明确作废的 R-18，模型从备注中选择 R-17。执行轨迹显示本任务的证据查询数、模型调用数和 Token 用量。

在相同的 12 个标注场景上，混合路由与纯模型路由都完成了 12 题，模型调用从 10 次降至 2 次。可在启动模型后执行 `python compare_routing.py` 复现。[逐题对照报告](evaluation/routing-comparison.json)

页面的「真实模型」使用可配置的 Chat Completions 工具调用接口。本机已用 Qwen3-4B-Instruct-2507 Q4_K_M 和 llama.cpp 验证。已有 RoomBook 权重的 Windows 工作区可用以下脚本启动；容器已运行时直接使用页面即可。

```powershell
.\start-model.ps1
# 其他机器传入本地 GGUF 路径
# .\start-model.ps1 -ModelPath D:\models\qwen.gguf
```

默认模型地址为 `http://127.0.0.1:18184/v1/chat/completions`，别名为 `specpilot-4b`。使用其他模型时，在启动 Python 服务前设置 `SPECPILOT_MODEL_URL`、`SPECPILOT_MODEL` 和按需设置的 `SPECPILOT_API_KEY`。使用第三方服务时，该服务会收到当前记录编号、原始日志、已获证据以及候选运行单号；点击整理任务指令时也会收到用户输入。停止本机模型可执行 `docker stop specpilot-local-eval`。模型权重独立于源码包。[实测权重来源](https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/blob/a06e946bb6b655725eafa393f4a9745d460374c9/Qwen3-4B-Instruct-2507-Q4_K_M.gguf)

## 谁决定什么

1. **确定范围。** 支持 DEMO 的 Rev. A 到 Rev. B、待机电流、上周或显式起止日期、可选单个批次。例句为“检查 DEMO 从 Rev. A 到 Rev. B 2026-11-16至2026-11-22 的待机电流记录 只看批次C”。未识别的限制会进入澄清页。在真实模型模式下可生成结构化范围草案，由用户核对后执行。
2. **固定证据。** 两版 Markdown 进入现有 RAG 的规格对比引擎。任务创建时保存原文行、版本名称、内容 SHA-256、记录与日志快照。后续修改源文件或重启进程时，原任务继续使用原快照。
3. **逐记录调查。** 每次查询只处理一个记录编号。原始日志可直接提供实测值，也可给出设备运行单。模型在上一步出现的编号内选择下一张运行单或结束调查。控制器校验设备、批次和测量时刻，再采用传感器值；设定值单独展示。每条记录最多执行一次原始日志查询和两次设备查询。每次工具调用保存独立检查点，异常后可继续。规则路由读取结构化 run_id，固定顺序对照依次查阅已出现的编号。
4. **计算结果。** Python 使用 Decimal、单位维度和测试条件判定每条记录，再按批次汇总。批次中有超限记录则优先复核，有未知记录则待补证，全部记录均与目标条件不符才进入复测草稿。展开批次仍能看到每一条记录的状态。
5. **确认后建单。** 浏览器展示工单范围，只有专用确认接口可以调用 Java。Java 在一个 JDBC 事务中写入工单和关联记录。任务 UUID 是唯一键；重试会核对已存的记录 ID 与批次，再返回同一回执。Python 在 Java 提交后丢失响应也可恢复。

编排采用显式状态机。SQLite 保存工具检查点，每次更新比较任务版本，阻止并发请求覆盖状态。Java 通过本机子进程调用，使用独立 Derby 数据库。界面和服务绑定回环地址，定位是个人演示与工程验证。

## 更换数据和复现

复制 `data/` 并以 `python app.py --data 新目录 --state 新状态目录 --port 8766` 启动。直接日志场景读取 `logs.csv`；运行单演示读取 `logs-linked.csv`，以及 `equipment.csv` 或 `equipment-conflict.csv`。旧数据可通过直接日志场景继续运行。设备表以 run_id 唯一标识，同一业务时区内按记录的 device、batch 以及 measured_at 是否落在起止时间内进行关联。CSV 使用 UTF-8，列名见样例，record_id 在各文件内唯一；日志按该编号与测量关联，日期使用 ISO 格式。当前判定支持标量电流上限、温度与 VDD 相同的两版表，遇到条件变更、规格配对歧义或不可识别的规格结构会报告需人工核对。

```powershell
python -m unittest discover -s tests -v
python benchmark.py --policy baseline --split holdout
python benchmark.py --policy offline --split holdout
# 先启动本地模型
python benchmark.py --policy model --split holdout
python investigation_benchmark.py --policy model
```

评测会把逐题报告写入 `evaluation/`。将 split 改为 `dev` 可运行开发集。测试使用临时数据目录，覆盖日志丢失、版本快照、并发请求、事务回滚、响应丢失与重复确认。项目的持久化运行数据默认保存在 `.runtime/`。

| 文件 | 入口 |
| --- | --- |
| `app.py`、`static/` | 本地 HTTP API 和审查工作台 |
| `agent.py`、`intent.py` | 检查点、工具选择、自然语言范围草案 |
| `domain.py`、`vendor/spec_diff.py` | 规格快照、证据合并、单位和状态判定 |
| `orders.py`、`java/WorkOrders.java` | 人工确认、事务、回执恢复 |
| `benchmark.py`、`evaluation/`、`tests/` | 分组对照、逐题报告与业务可靠性测试 |

`vendor/spec_diff.py` 来自同一工作区的 RAG 项目，原文件 SHA-256 为 `83bb1082b01515ddaa55f375ffd37becde8a255fb434fac4779b5a3bcf8915a1`。Derby 10.14.2.0 来自 RoomBook 本地依赖缓存，许可与声明随附于 `vendor/`。演示规范和批次记录均为模拟数据。

