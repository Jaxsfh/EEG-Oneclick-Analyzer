# 任务清单

版本 v1.25 ｜ 日期 2026-11-29 ｜ 来源：计划书 v0.2 第 7 节 ｜ 规则：每完成一项立即更新；实现必须引用需求编号。

勾选含义：`[x]` = 已完成**且已实际验证**；`[ ]` = 未完成。未运行验证的不得勾选。
详细映射见 `specs/traceability.md`；待决问题见 `specs/open-issues.md`。

---

## 阶段 0：规范定稿 + 项目骨架（当前阶段）

完成标准（计划书）：specs/ 就位，追溯矩阵建好。
用户追加标准：pytest 空跑通过；数据脚本能下载并读取两个测试数据集；不写任何业务逻辑。

### 0.1 规范文档集

- [x] `specs/00-constitution.md` — 原则 P1~P7、范围硬边界、诚实性约束、冲突裁决顺序
- [x] `specs/01-requirements.md` — FR-01~13 / NFR-01~04，每条补输入、输出、边界、测试名、模块、阶段
- [x] `specs/02-pipeline.md` — StepRecord schema、17 步步骤链、读取/体检/预处理/频谱/ERP、配置 schema
- [x] `specs/03-validation.md` — 17 项质量指标（编号/口径/单位/三档占位阈值/不可用条件）、工具验证、校准流程
- [x] `specs/04-interpretation.md` — 规则 schema、禁用词表、26 条规则（含 R-ERP-05 低信度拒绝）、拒绝优先、逐规则测试要求
- [x] `specs/05-ui-report.md` — 两个开关与两档模式、报告 8 章节与交叉校验、复现包 6 项内容
- [x] `specs/06-deep-learning.md` — 模块 A/B、依赖实测事实、降级、6.4 对照验证
- [x] `specs/traceability.md` — 五张映射表，无空行
- [x] `specs/open-issues.md` — 计划书矛盾/缺漏/不可行清单与修改建议

### 0.2 项目骨架

- [x] 目录结构（计划书 2.3 / 5.2）：`specs/`、`src/`、`tests/`、`config/`、`scripts/`、`data/`
- [x] `src/` 子包：core / reading / healthcheck / preprocess / preprocess/ica / analysis / metrics / interpret / export / ui / dl
- [x] 配置管理 `src/core/config.py` + `config/default.yaml`（全部阈值标注占位未校准）
- [x] 日志 `src/core/logging_setup.py`
- [x] pytest 配置（`pyproject.toml`：testpaths / pythonpath / strict-markers / 三个 marker）
- [x] 依赖锁定：`requirements.in` + `requirements.lock.txt`（阶段 0 时 63 包；阶段 2 增至 66；阶段 3 因 PDF 依赖增至 94 个锁定包，Python 3.12.16）
- [x] `.gitignore`（数据、权重、venv、运行产物不入库）
- [x] `plan.md`（骨架落地后的实际技术决策，不复制计划书第 5 节）
- [x] `README.md`（含如何运行）
- [x] 骨架冒烟测试 `tests/test_skeleton.py` — **实测 7 passed**

### 0.3 测试数据获取（数据不入库）

- [x] `scripts/fetch_test_data.py`：下载 + SHA256 校验 + mne 读取验证，支持 `--verify-only` / `--force`
- [x] `scripts/test_data_manifest.json`：真实哈希、大小、来源 URL（入库）
- [x] `tests/test_data_availability.py`：数据缺失时 skip
- [x] 实际下载并读取 PhysioNet EDF 与 EEGLAB SET — 结果见 `specs/traceability.md` 第 6 节
- [ ] EEGdenoiseNet 获取脚本 — **留到阶段 5**（FR-13）

### 0.4 阶段 0 收尾

- [x] 计划书矛盾/缺漏/不可行清单（`specs/open-issues.md`；初始 22 项，后续新增至 28 项）
- [x] 调用 `stage-check` skill 做阶段验收 — 全量测试 11 passed；矩阵 48 行 0 空格；数据 `--verify-only` ALL OK
- [x] 补记规范修改记录（01-requirements / 02-pipeline / 03-validation / traceability 升 v1.1，含日期、原因、影响）
- [x] 用户裁决待决项：OI-02/03/04/08/23/24/25/26 已裁决；OI-01/06/11/12/14/15/27 等待决，持续跟踪于 `specs/open-issues.md`
- [x] git 初始化与首次提交（基线 fcbabe3；此后按需求/审查编号小步提交）

### 0.5 与 stage-check 技能阶段表的差异（已记录，以 specs/ 与 tasks.md 为准）

- 技能表把「FR-11 中读取失败的错误提示」划入**阶段 1**；本项目 specs/ 与 tasks.md 按计划书第 7 节把 FR-11 整体放在**阶段 4**，并以 OI-14 建议把基本大小/格式校验提前到阶段 3。
- 处置：阶段 1 实现 `src/reading/` 时**顺带落地读取失败的可读提示**（与技能表一致，且属 FR-01 边界天然要求），FR-11 的完整验收仍在阶段 4。此差异已提请用户确认。

---

## 阶段 1：读取、体检、预处理（FR-01, FR-02, FR-03 + FR-11 读取失败提示）

完成标准：两个测试数据集默认配置跑通；降级测试通过；步骤记录字段齐全。
**前置条件已满足**：OI-02 由用户裁决（默认 ICLabel，电极位置缺失或通道太少退回规则法）。

- [x] FR-01 `src/reading/loader.py`：EDF / SET 读取、元信息、不支持格式与缺失 .fdt 的可读提示
- [x] FR-01 通道名规范化（去尾点 + 大小写不敏感匹配 standard_1020）与 EOG 识别
- [x] FR-01 API 小例子验证（mne 1.13.2；已分段 SET 走 read_epochs_eeglab 回退）
- [x] FR-02 `src/healthcheck/checks.py`：体检摘要 14 字段齐全；与坏道检测共用判定函数（OI-05）
- [x] FR-03 S03 陷波 → S04 带通（陷波先于带通；≥Nyquist 自动禁用）
- [x] FR-03 S05 坏道检测 → S06 插值（无电极位置 / 邻近不足两种降级）
- [x] FR-03 S07 平均重参考（重参考前排除坏道）
- [x] FR-03 S08~S10 ICA 拟合/分类/应用（ICLabel 默认 + 规则法降级 + 通道不足跳过）
- [x] FR-03 S11 分段（无事件 / 已分段两种跳过路径）
- [x] FR-03 专家模式参数覆盖与合法性校验（ParamError，不静默纠正）；**每步可改**由 7 个参数点参数化测试覆盖（S03/S04/S05/S08/S09/S11）
- [x] FR-11 读取失败部分：损坏 / 空文件 / 不存在 / 超大小 / 非 ASCII 路径的可读提示
- [x] StepRecord 落地 `src/core/step_record.py` + 流水线 `src/core/pipeline.py`，14 字段齐全
- [x] 指标取值计算 `src/metrics/values.py`（评级与 17 项覆盖性验收留阶段 2）
- [x] 前后对比图 `src/core/figures.py`（figures 字段实际产出 PNG）
- [x] 测试：FR-01 八项、FR-02 六项、FR-03 二十五项、FR-11 六项 — **全量 59 passed**
- [x] NFR-04 纯函数约束测试（`test_fr03_steps_do_not_mutate_input`）
- [x] NFR-03 同输入同配置两次运行一致（`test_fr03_reproducible_two_runs`，比对哈希+指标+参数）
- [x] 默认参数校准实测：`scripts/calibrate_defaults.py` → `outputs/calibration_stage1.json`；依据写回 02-pipeline.md 第 8 节
- [x] `reject_peak_to_peak_uv` 由占位 150 校准为 250（阶段 1 当时依据：单记录 p90 250.8 µV；已由 6 被试合并校准取代，见下方复核项）
- [x] **OI-24 已裁决落地**：已分段输入只读取+体检+分析，S03~S11 整链不预处理；meta 带 `preprocess_quality_assessable=False` 与强制局限注明；阶段 2 频谱/ERP 须支持 Epochs
- [x] **OI-23 已裁决落地**：M-ICA-03 改前额方差下降比、新增 M-ICA-04 被剔除的 EOG 相关方差、M-ICA-05 剩余方差保留率；无 EOG 时强制注明「前额方差下降不能区分眼电与脑活动」
- [x] **OI-25 已裁决落地**：坏道两口径改名「原始数据初筛」（S02，不评级）/「用于插值的坏道」（S05，评级），M-HC-01 移到 S05
- [x] **OI-08 已裁决落地**：fooof 1.1.1 实测可用（复算持久化 r²=0.9850，证据 `outputs/calibration_stage1.json#fooof_example`），适配器 `src/analysis/spectral_param.py` + 4 项测试
- [x] **OI-26 已裁决落地**：`requirements.in` 钉住 `mne==1.13.2`
- [x] **OI-03 / OI-04 已裁决写入规范**：gamma 30–40 Hz；报告支持没有 ERP 部分（阶段 3 实现）
- [x] reject 250 的校准状态定为「6 被试校准」（S001~S006 × R01/R04 + EEGLAB，328 epochs），不再使用「临时值 / 单记录」标签
- [x] git init + 基线提交（fcbabe3），此后按需求编号小步提交
- [x] 裁决后重跑校准与全量测试 — **68 passed**，证据 `outputs/calibration_stage1.json`
- [ ] **待用户确认**：specparam 已被 fooof 取代但仍安装在环境中且未使用，是否移除
- [ ] **待裁决**：OI-01、06、11、12、14、15、17、22

## 阶段 2：频谱、ERP、质量指标、半合成验证（FR-04, FR-05, FR-07）

完成标准：指标齐全；验证脚本输出结果；阈值与目标值写回规范。

- [x] FR-04 `src/analysis/spectrum.py`：Welch PSD、五频段绝对/相对功率、5 张频段拓扑图、频段定义写入步骤记录
- [x] FR-04 谱参数化改用 **fooof 1.1.1 + 适配器**（OI-08 裁决），复算持久化 r²=0.9850（`outputs/calibration_stage1.json#fooof_example`）；支持 Raw 与 Epochs
- [x] FR-04 相对功率分母改为五频段之和（实测栅格缝隙导致原口径和为 0.81）
- [x] FR-05 `src/analysis/erp.py`：条件平均、基线校正、峰值与潜伏期、无事件/非分段跳过并说明
- [x] FR-05 trial 数不足拒绝解读；M-ERP-01 分半信度、M-ERP-02 SME 口径均有独立 numpy 复算比对测试
- [x] FR-07 `src/metrics/rating.py`：**18 项**指标全覆盖 + 红黄绿 + 取值/阈值/可配置标记，无黑箱总分
- [x] 流水线扩至 17 步：S01–S14 数据处理 + S15_interpret / S16_report / S17_repro 审计记录；manifest 记录 S01–S16，S17 随返回值提供；已分段输入跳过预处理但仍做分析
- [x] 修复空 Epochs 导致频谱崩溃（OI-28）
- [x] 半合成注入验证 `scripts/semisynthetic_validation.py`：50 Hz / 眼电模板 / 坏道 / 慢漂移 + 真值 manifest
- [x] V-01~V-04 首次实测并写回 03-validation.md 2.1：**V-01 达标，V-02/03/04 未达标**，逐通道 RMSE 归因至漏检 Oz（OI-27）
- [x] **OI-17 已解决**：本机有 MATLAB R2025b + EEGLAB 2026.1.0，`scripts/eeglab_reference.m` 真实运行 + `scripts/compare_reference.py` 对照
- [x] 交叉验证实测：8 对通道×条件，幅度差最大 0.393 µV，潜伏期 5/8 完全一致，rt Cz 差 70.31 ms 已归因
- [x] **多被试校准**：S001~S006 × R01/R04 = 12 个 PhysioNet 文件 + EEGLAB（共 13 文件），`scripts/calibrate_multisubject.py` → `outputs/calibration_multisubject.json`；输入哈希见 `scripts/calibration_manifest.json`
- [x] **reject 250 复核**：合并 p90=194.2 µV（单记录 250.8 偏高），但 250 取值成立（合并保留 96.55%、最差被试 89.66%，328 epochs / 13 文件），升级为「6 被试校准」
- [x] 18 项指标分布写回 03-validation.md 3.1；5 项未达标如实报告并分析原因，**未为达标降阈值**
- [x] 纳入 EEGLAB 自带**真实已分段数据** `eeglab_data_epochs_ica.set`（80 epochs）；无事件/已分段派生夹具已用并通过。**OI-22 置为「部分处置」**（派生夹具合规性待用户确认）
- [x] 全量测试 **105 passed**（阶段 2 当时；2026-11-27 审查 01 批次 A/B/C/D 修复后为 **149 passed**）
- [ ] **待裁决 OI-27**：坏道检测 z 分数掩蔽效应 → 建议改稳健 z（中位数/MAD），修复后重跑 V-01~V-04
- [ ] 参数扰动稳健性测试（`test_param_perturbation_sensitivity`）— 未实现
- [ ] NFR-03 全流程两次运行一致性（阶段 1 已覆盖步骤链，全流程待阶段 4）

## 阶段 3：界面、报告、解读、复现包（FR-06, FR-08, FR-09, FR-10）

完成标准：端到端从上传到报告可演示；复现包重跑一致。
**状态：本会话验收完成（249 passed, 0 failed, 0 skipped）；按审查 02 复核要求，待独立会话复核通过后进入阶段 4。**
**前置条件**：阶段 2 指标齐全；OI-07（开关作用域）、OI-11（PDF）、OI-12（容差）裁决；建议 OI-14 把 FR-11 基本校验提前到本阶段。

- [x] FR-06 `src/ui/app.py`：Streamlit 界面、两开关、两档、S03–S13 每步图、专家全参数折叠区、进度/解读预览；2026-11-29 加入暮蓝背景/毛玻璃/KPI/18 项徽章/侧栏背景开关；移除独立 PNG 下载，改为父页面单例图片灯箱；时域对比步骤改为懒加载双滚动条 Canvas 交互波形（27 项测试，含 AppTest 端到端、灯箱、交互组件、增益/差值/去直流与不透明度合约）
- [x] FR-09 `src/interpret/`：规则引擎 + **24 条已实现规则** + 2 条阶段 5 占位（R-DL-01/02，仅断言不输出）+ 禁用词扫描 + 拒绝优先 + 证据路径校验 + S15 审计记录（38 项测试）
- [x] FR-09 逐规则单元测试（`tests/test_fr09_rules.py`，26 条各一 + 1 边界；其中 2 条占位规则仅验证不输出）
- [x] FR-08 `src/export/report.py` + Jinja2 模板：8 章节、数值交叉校验、失败即报错（22 项测试；含 4 项原地篡改、已分段 M-HC-04 注记、PDF CJK 真字体嵌入与符号提取）
- [x] FR-08 PDF 路径（OI-11 处置：xhtml2pdf 0.2.17；2026-11-29 改为多级 CJK 字体链 + TrueType 嵌入，修复中文方块与符号缺字）
- [x] FR-10 `src/export/repro.py`：8 项内容（含 `fetch_input.py`）、来源 URL、隔离目录干净环境重跑、依赖版本校验、未调用 ICLabel 时 `dl_weights=not_used`（11 项测试，隔离目录 27 s 通过）
- [x] NFR-02 端到端可用性（阶段 3 AppTest 旁证；阶段 4 正式验收 `test_nfr02_no_code_full_flow` 已通过）
- [x] 两份示例报告（EDF 与 SET 各一份，`scripts/demo_stage3.py` → `outputs/demo/`，产物不入库）
- [x] 全量测试 **249 passed, 0 failed, 0 skipped**（含慢速隔离目录干净环境复现测试）

## 阶段 4：联调、对照、一致性检查（FR-11, NFR-01~04）

完成标准：验收清单全部通过。
**状态：v1.2（阶段 0–4 封版后维护版，2026-11-29 发布），可作为纯软件 EEG 一键分析工具交付使用；阶段 5（FR-12 并列对照 / FR-13 深度学习去噪）按可选规划暂缓。2026-11-29 全量回归 320 passed, 0 failed, 0 skipped。**
**前置条件**：OI-17（参考结果对照方案）裁决。

- [x] FR-11 `src/reading/`：大小上限、损坏/空文件、非 ASCII 路径、格式不支持的可读提示；UI 损坏文件无 traceback（19 项测试；200 MB 仍为占位 OI-13；读取超时未实现）
- [x] NFR-01 演示机实测耗时 **约 13.3 s（两轮 13.33 / 13.81 s）；2026-11-28 修复后复测 14.96 s** → 写回 01-requirements.md（120 s 上限；配置 `performance.max_runtime_s`）
- [x] NFR-02 无代码可用性 AppTest 正式验收（`test_nfr02_no_code_full_flow`）
- [x] NFR-03 全流程两次运行一致性（`test_nfr03_full_flow_two_runs`）
- [x] NFR-04 S02–S13 步骤纯函数验收（`test_nfr04_steps_are_pure_functions`）
- [x] 参考结果对照（阶段 2 已实测，阶段 4 回归 `test_validation_reference.py` 5 项通过）
- [x] 端到端：SET/EDF 有事件 + 派生 EDF 无事件；报告与一个复现包示例（`scripts/demo_stage4.py`）
- [x] 规范一致性检查：specs / 测试 / 代码三者对齐，矩阵无空行；全量 265 passed
- [x] 审查 03 批次 1：S1/M4 全平坦/全坏/全拒/单通道全平坦的解读+报告+UI 闭环；M1 上下文标签；M3 工具基准摘要；L4 manifest 源码版本；L5 R-LIM-05 实际记录触发；L6 UI 中文表格
- [x] 审查 03 批次 2：M5 插值+ICA 后逐通道 z 持久化（Oz=5.385053）；M2 校准叙述、L1 NFR-03 测试名、L2 FR-09 计数、L3 fooof 注释修正；demo 重生成；全量 265 passed
- [x] 同采样点重复事件修复：`preprocess.epoch.event_repeated` 默认 drop、merge/error 合法值校验；S11 记录 `n_repeated_events_dropped` 与中文原因；界面/报告中文可见；真实 SET 派生全流程回归；全量 270 passed
- [x] 空 Epochs/空条件修复：整体为空 S11 degraded + `M-EPO-01=0.0` + 完整 `M-EPO-02` + 拒绝原因图；单条件空由 S11/S13 标记并跳过 `average()`；外部 Practice 14 个 `.set` 只读端到端 14/14 成功；全量 274 passed
- [x] v1.0 前展示优化：隐藏 Deploy + 宽屏；全图 200 DPI；UI 全宽/高清 PNG/全量标签页（逐通道频谱、全部 ERP 峰值、S01–S17）；报告 `<details>` 全量明细与本地灯箱；demo 重生成；全量 278 passed，NFR-01 13.54 s
- [x] 输入格式与多通道绘图：BDF/BrainVision/FIF/GDF/CNT、`.eeg` 自动切换、多伴随 manifest/fetch/reproduce；静态图均匀抽样/通道名/短窗/全通道 PSD；UI 全通道分页/时间段交互；全量 296 passed，NFR-01 13.92 s
- [x] 通道索引越界修复：S12 PSD/通道名/频段/1/f/拓扑/报告统一使用排除坏道后的同一 picks，`excluded_bads` 明示；前后对比按公共通道名对齐；新增 3 项回归（非末尾 EOG BrainVision、非末尾 Status+坏道 BDF、S12 单测）；全量 299 passed，非慢速 295/4 deselected，NFR-01 14.96 s
- [x] 计划书 8.3 验收清单逐条核验（见阶段 4 验收汇报）
- [x] 演示文档：README 安装/运行/已知局限 + 阶段 4 demo 命令与产物

## 阶段 5：可选深度学习增强（FR-12, FR-13）——暂缓实施

完成标准：对照结果写入规范和报告；权重哈希写入复现包。
**前置条件**：全部 P0 与 P1 完成（P6）；OI-15、OI-19 裁决。

- [x] FR-12 ICLabel 权重定位/SHA256 与推理实测（写入 S09 与 manifest；并列对照未做）
- [x] FR-12 规则法实现 + 模型名与版本记录（并列对照评估留待 DV-01）
- [x] FR-12 无电极位置/8–15 通道自动降级（16 通道边界测试）
- [ ] FR-12 两方法并列对照评估（DV-01）
- [ ] FR-13 EEGdenoiseNet 获取脚本 + 数据体积与训练资源评估（OI-19）
- [ ] FR-13 离线训练小型 1D-CNN / 自编码器，导出权重与哈希
- [ ] FR-13 torch 引入与锁文件更新（当前未安装）
- [ ] FR-13 CPU 推理、单通道逐道、重采样适配、无法适配自动禁用
- [ ] DV-02~DV-04 与 ICA 对照评估，失败案例如实写入报告
- [ ] 训练/测试按被试或数据集划分，避免信息泄漏

---

## 变更记录

| 日期 | 版本 | 变更 | 原因 | 影响范围 |
| --- | --- | --- | --- | --- |
| 2026-11-26 | v1.0 | 按计划书第 7 节建立阶段 0~5 任务清单；阶段 0 已完成项据实际运行结果勾选 | 阶段 0 交付 | 全部阶段 |
| 2026-11-27 | v1.1 | 复核遗留 R1：阶段 1 参数校准行标明单记录依据已被 6 被试合并校准取代；README 首段与 02-pipeline 8.2 同步 | 审查复核要求统一校准依据、避免单记录/多被试口径混写 | 文档；阈值与代码未变 |
| 2026-11-27 | v1.2 | 阶段 3 完成：FR-06/08/09/10 与 PDF、示例报告、NFR-02 端到端勾选；全量 201 passed | 阶段 3 实现并实测 | 阶段 3 任务清单 |
| 2026-11-27 | v1.3 | 审查 02 批次 1（S1/M8/L4）：锁文件移除本项目 editable 行；复现包加 `fetch_input.py`、来源 URL/`local_file` 标记、uv/pip 两路径；隔离目录重跑与无本机路径断言；`--verify-only` 改严格只读；全量 205 passed | 审查 02 指出换机器无法按 README 安装、复现包缺来源与获取脚本、测试改写 tracked 证据 | 阶段 3 FR-10 任务行与计数 |
| 2026-11-27 | v1.4 | 审查 02 批次 2（M12/M5/M3/M6/M7）：已分段 M-HC-04 进入评级；Raw 基线来源显式传递为 `tool_applied`；M-ERP 顶层跨条件均值 + 单条件 `per_condition`；新增 R-ERP-05 低信度拒绝与事件语义；证据路径合法化并加运行时解析校验；S12/S13 记录补齐报告数值；全量 217 passed | 审查 02 指出摘要/指标矛盾、基线误标、同编号不同值、低信度肯定句、证据编号不存在 | 阶段 2/3 相关任务与计数；规则 25→26 |
| 2026-11-27 | v1.5 | 审查 02 批次 3（M1/M2/M4/M13/M14/L1/L5/L6）：报告补体检/配置、两坏道口径、绝对功率、全章节交叉校验、科学计数/中文阈值/可读键值、R-LIM 归口；实现 S15–S17 审计链；ICLabel 权重 SHA256 与 1–100 vs 1–40 Hz 披露；8–15 通道降级边界；全量 233 passed | 报告必需内容与硬校验缺失、17 vs 14 步不一致、ICLabel 假设未披露 | 阶段 2/3 任务；README/矩阵/规范同步；无阈值变更 |
| 2026-11-27 | v1.6 | 审查 02 批次 4（M9/M10/M11/L2）：S05/S08/S09/S11/S12/S13 补齐真实图表；专家模式覆盖 S03–S13 全部参数并按折叠区分组；步骤入口统一 ParamError 校验与 UI 可读提示；UI 增加进度/解读预览与三类下载断言；全量 243 passed | 每步图缺失、专家控件仅 6 个、非法参数 traceback、UI 无解读/进度 | 阶段 3 FR-06/FR-03/FR-11 任务与计数；无阈值变更 |
| 2026-11-27 | v1.7 | 审查 02 批次 5（L3）：NFR-02 取消提前勾选，改为「阶段 3 AppTest 旁证、阶段 4 正式验收未实现」；FR-09 区分 24 条已实现 + 2 条阶段 5 占位；FR-08/FR-10 测试计数按实际 collect-only 改为 13/10；头版本号与变更记录同步 | 文档状态与 traceability/01-requirements/README 一致；避免把阶段 5 占位计入已实现、避免提前宣称 NFR-02 完成 | 阶段 3 任务清单与计数；无代码/阈值变更 |
| 2026-11-27 | v1.8 | 审查 02 复核 M2/M12：FR-08 增 4 项原地篡改 + 1 项已分段 M-HC-04 注记（18 项）；FR-10 增 `dl_weights=not_used`（11 项）；阶段 3 全量 249 passed / 0 skipped | 复核发现共享引用、规范注记缺失与 manifest `null`；修复后重跑全量与 demo | 阶段 3 FR-08/FR-10 任务与计数；无阈值变更 |
| 2026-11-27 | v1.9 | 阶段 4：FR-11 19 项、NFR-01 实测约 13.3 s（两轮 13.33 / 13.81 s）、NFR-02/03/04 正式测试；SET/EDF/无事件 demo 与复现包；全量 254 passed | 阶段 4 联调、异常处理、性能与规范一致性验收 | 阶段 4 任务清单与计数；无阈值变更 |
| 2026-11-28 | v1.10 | 审查 03 批次 1：FR-04 15、FR-06 12、FR-08 20、FR-09 39、FR-10 12、FR-11 23；全量 265 passed；S1/M4/M1/M3/L4/L5/L6 修复 | 审查 03 实测：脆弱输入解读/报告/UI 崩溃、报告标签错位、缺基准摘要、R-LIM-05 无依据、源码版本缺失、界面内部键名 | 阶段 4 任务与计数；无阈值变更 |
| 2026-11-28 | v1.11 | 审查 03 批次 2：M5 持久化 z（Oz=5.385053）、M2/L1/L2/L3 文档修正；demo 重生成；全量 265 passed / 0 skipped | 审查 03 剩余 M5/M2/L1–L3；阶段 4 封版 | 阶段 4 任务清单；无阈值/校准结论变更 |
| 2026-11-28 | v1.12 | 同采样点重复事件修复：默认 drop、merge/error 合法值、S11 显式丢弃计数与中文原因、界面/报告标签；FR-03 43、FR-11 25；全量 270 passed / 0 skipped（214.04 s） | 用户真实上传触发 MNE `Event time samples were not unique`；v1.0 封版前必须消除崩溃且不得静默丢弃 | 阶段 4 任务与计数；**250 µV 与历史验证数值未变** |
| 2026-11-28 | v1.13 | 空 Epochs/空条件修复：S11 全部拒绝图与 degraded/M-EPO-01=0.0、S13/报告跳过空条件 average；FR-03 45、FR-11 27；外部 Practice 14 个 `.set` 全链路 14/14 成功；全量 274 passed / 0 skipped（246.06 s） | 用户外部数据 `empty`/`[]` 条件在 0 s 被 NO_DATA 丢弃，S13 空条件 average 崩溃 | 阶段 4 任务与计数；**250 µV 与历史验证数值未变** |
| 2026-11-28 | v1.14 | v1.0 前展示优化：Deploy/宽屏、200 DPI、全宽高清图与全量 UI/报告明细、灯箱；FR-06 15、FR-08 21；demo 重生成；全量 278 passed（281.18 s），NFR-01 13.54 s | 用户手动测试发现 Deploy 入口、图片清晰度/放大与数据截断问题 | 阶段 4 任务与计数；**250 µV 与历史验证数值未变** |
| 2026-11-28 | v1.15 | 多格式读取：BDF/BrainVision/FIF/GDF/CNT、`.eeg` 自动切换、多伴随 manifest 与复现校验；时域图均匀抽样/通道名/短窗、UI 全通道分页/时间段；全量 296 passed（341.25 s），NFR-01 13.92 s | 用户手动测试发现格式过少与 62 通道图只画 6 条无标签曲线 | 阶段 4 任务与计数；**算法/250 µV/历史数值未变** |
| 2026-11-28 | v1.16 | 通道索引越界修复：S12 使用可用 picks 统一名称/PSD/频段/1/f/拓扑/报告，记录 `excluded_bads`；前后对比按公共通道名对齐；新增 3 项回归；全量 299 passed（372.92 s），非慢速 295/4 deselected（298.99 s），NFR-01 14.96 s | 用户真实 BDF/BrainVision 触发 `index 63/62 out of bounds`；PSD 排除坏道后仍用全部 EEG 名称索引 | 阶段 4 任务与计数；**算法/250 µV/历史数值未变** |
| 2026-11-28 | v1.17 | v1.0（阶段 0–4）签字封版收尾：状态改为已封版交付、阶段 5 暂缓；审查01/02/02复核/03 归档到 `docs/reviews/`；README 补 `streamlit run src/ui/app.py` 与 demo 路径说明 | 用户确认阶段 4 签字封版、阶段 5 暂缓；提交 v1.0.0 里程碑并保留工程审计证据 | README、tasks、traceability、`.gitignore`、`docs/reviews/`；**未修改 src/config/outputs 阈值与验证数值** |
| 2026-11-28 | v1.18 | 交付版补充：审查留痕改为仅本地保留并移出 Git 追踪；新增同学安装/启动 `.bat` 与《同学试用指南》；生成 `dist/` 试用 zip（本地忽略）；PDF 字体路径改为读取系统 `WINDIR`；按用户全局身份重新落盘 v1.0.0 | 实验室同学需要一键安装/启动与干净试用包；审查证据不推送 GitHub | README、`.gitignore`、tasks、traceability、两个 `.bat`、试用指南、`src/export/report.py`（仅字体路径）、`dist/`；**未修改核心算法、config 阈值或历史验证数值** |
| 2026-11-29 | v1.19 | PDF 中文乱码修复：多级 CJK 字体探测/临时字体路径修补/常规+粗体嵌入/`µ²≤≥−` 覆盖；FR-08 22 项。暮蓝雪山主题：背景图双资产（web 290 KB）、Base64 CSS、侧栏开关、毛玻璃容器、KPI 与 18 项徽章、解读色条、导出三列；FR-06 18 项。新增 `packages.txt` 声明 Linux `fonts-noto-cjk`（Noto Sans CJK，SIL OFL 1.1）。真实 SET/EDF 报告重生成；全量 301 passed（323.84 s），非慢速 297/4 deselected（269.59 s），NFR-01 13.41 s，数据校验 ALL OK | 用户反馈 PDF 中文乱码并提供背景图要求美化工作台/报告 | README、specs、tests、tasks、traceability、src/ui、src/export、config；**250 µV、算法与历史验证数值未变** |
| 2026-11-29 | v1.20 | 图片预览重构：移除「高清原图预览与下载」及 PNG 按钮，父页面挂载单例灯箱（滚轮 0.5–8× 指针中心缩放、拖拽、双击重置、Esc/遮罩关闭）；交互波形：新增 `src/ui/interactive_eeg.py` 与按需 `capture_step_raws`，公共通道名对齐、60 桶/s min-max Int16 Base64、原生双滚动条 Canvas、5/10/20/30 s 时间窗、8/12/16/24 通道与增益；报告灯箱同步；FR-06 25 项测试；默认一键分析不额外序列化信号；全量 308 passed（317.57 s），非慢速 304/4 deselected（263.84 s），NFR-01 12.93 s | 用户要求重构图片预览和全通道交互波形，保持暮蓝主题、PDF 与性能边界 | `src/ui/`、`src/core/pipeline.py`、report 模板、tests/specs；**250 µV/算法/历史验证数值未变** |

| 2026-11-29 | v1.21 | PDF 排版修复：固定表格列宽/换行/跨页重复表头、PSD 去重、web-only 隐藏、图片保存 pad_inches、静态波形逐通道去直流与稳健缩放；交互波形增加 5 模式、0.10–256× 增益、差值/双轨、统一刻度、泳道裁剪；背景 center bottom、18vh 留白与卡片/遮罩不透明度滑块；FR-06 27 项；全量 310 passed（316.10 s），非慢速 306/4 deselected（281.48 s），NFR-01 13.26 s，数据校验 ALL OK | 用户手动测试 PDF 表格/PSD/裁切、交互波形可读性和背景遮挡问题 | `src/export/`、`src/core/figures.py`、`src/ui/`、tests/specs、README；**250 µV/算法/历史验证数值未变** |
| 2026-11-29 | v1.22 | v1.1.0 发布：同步远端 README 提交，版本号统一为 1.1.0；重新生成 demo 与 v1.1.0 试用包；清理数据清单本机绝对路径；Git 标签 v1.1.0；全量 310 passed（315.53 s） | 用户要求同步 Git 并发布 v1.1 | `pyproject.toml`、`src/ui/app.py`、README、tasks、traceability、specs 头部、`tests/test_fr10_repro.py`、`dist/`；**250 µV、核心算法与历史验证数值未变** |
| 2026-11-29 | v1.23 | Neuracle 双 BDF 与 HTML 打印：`data.bdf`+`evt.bdf` 配对、`meas_date` 校准、S01 记录事件文件/条数/偏移、复现包登记 `evt.bdf` 伴随；移除后端 PDF，HTML 加打印按钮/`@media print`；FR-01 24+5、FR-08 21、FR-11 34；非慢速 309/4 deselected（229.81 s），全量 313 passed（264.42 s），NFR-01 14.24 s，文档 6，数据 ALL OK | 用户要求支持博睿康双 BDF 并移除排版不可靠的后端 PDF | `src/reading/`、`src/ui/`、`src/export/`、tests/specs/README/指南、demo；**250 µV/算法/历史验证数值未变** |
| 2026-11-29 | v1.24 | 专家剔除无用电极与交互修复：`preprocess.drop_channels` 读取后/S02 前剔除、缺失忽略、<2 EEG 报 ParamError、S01/报告/复现包记录；专家读头 multiselect/自动辅助通道/手动输入；交互波形 12×MAD 稳健量化、`is_flat`、窗口去直流、统一刻度中位数、处理前虚线/配色；静态前后 `#64748B`/`#EA580C`；FR-01 28+5、FR-06 30；全量 320 passed（278.30 s），非慢速 316/4 deselected（248.50 s），NFR-01 14.32 s，文档 7，数据 ALL OK | 用户要求剔除电极、优化前后配色并修复增益对部分通道无效 | `src/reading/`、`src/core/pipeline.py`（仅汇总透传）、`src/export/`、`src/ui/`、`src/core/figures.py`、config、tests/specs/README/指南；**默认空剔除、250 µV/算法/历史数值未变** |
| 2026-11-29 | v1.25 | v1.2 发布收尾：pyproject 1.2.0、界面/文档 v1.2；显式取消 `OPENBLAS_NUM_THREADS` 回归：非慢速 316/4 deselected（248.50 s）、NFR-01 14.32 s、文档 6、数据 ALL OK；重建 v1.2 试用包并推送 GitHub 标签 | 用户要求 v1.2 收尾校验、试用版重打包与 GitHub 发布 | README、guide、pyproject、app、tests、tasks、traceability、dist/；**250 µV/算法/历史数值未变** |
