# 04 解读规则规范

版本 v2.9 ｜ 日期 2026-11-28 ｜ 来源：计划书 v0.2 第 6.3 节 ｜ 覆盖：FR-09, FR-08（解读章节）, P4

**核心约束**：解读由规则模板生成，不用大模型自由生成（计划书 5.4）。同样数据必须得到同样解读，可测试、可追溯。

---

## 1. 规则 schema

每条规则必须包含五个字段，缺一不可：

| 字段 | 说明 |
| --- | --- |
| `rule_id` | 稳定编号，如 `R-ERP-01` |
| `trigger` | 触发条件，对指标字典的确定性布尔表达式 |
| `template` | 模板句，含 `{占位符}`；数值只能由实测结果填充 |
| `evidence` | 证据字段清单（指标编号 + 字段名），渲染时逐项附实测数值 |
| `refuse_when` | 拒绝条件；满足时输出拒绝句并抑制同主题肯定性解读 |

输出结构：`{rule_id, text, evidence: [{metric_id, field, value}], is_refusal: bool}`。

**证据路径合法性（审查 02 M7，2026-11-27）**：`metric_id` 必须是以下之一，不得使用不存在的编号或字段：

| 类型 | metric_id | field 说明 |
| --- | --- | --- |
| 18 项指标 | `M-HC-01` … `M-ERP-02` | `value` 取质量表值；`threshold` 取该项黄档阈值 `yellow`；其余字段从该指标所属步骤记录的 `metrics_after` 解析（如 `n_bad`、`n_total`、`n_keep`、`frontal_variance_before`）；`M-ICA-02` 的 `detail` 解析为逐成分概率列表 |
| 单条件 ERP | `per_condition.<cond>.M-ERP-01` / `.M-ERP-02` | `value` |
| 频谱派生 | `spectrum.band_power_relative.<band>` | `mean`（逐通道均值） |
| 频谱峰值 | `spectrum.alpha_peaks.<channel>` | `center_freq` / `height` |
| ERP 派生 | `erp.conditions.<cond>.n_trials`、`erp.conditions.<cond>.peaks.<channel>`、`erp.min_trials`、`erp.peak_search_window` | `value` 或峰值字段 `peak_amplitude_uv` / `peak_latency_ms` / `channel` |
| 元信息/汇总 | `meta.<field>`、`summary.<field>` | `value` |
| 指标汇总 | `metrics.uncalibrated_threshold_count` | `value` |
| 配置 | `config.<点分路径>` | `value` |
| 步骤记录 | `record.<step_id>.status` / `record.<step_id>.reason` | `value` |

R-LIM-01 的规范证据为「—」，允许 `evidence=[]`；其余规则必须至少一条可解析证据。

## 2. 强制表述约束

- **只做描述性陈述**：用「提示」「与……一致」「观察到」。
- **严格禁用词**（渲染后出现即视为缺陷，测试断言失败，**不设豁免**；与 config `interpret.forbidden_words` 完全一致）：`证明`、`诊断`、`确诊`、`表明被试`、`显著`、`p 值`、`显著性`、`组间差异`、`患有`、`疾病`。
- **条件式禁用词**（`正常`、`异常`）：判定单位为**单句**。仅当该词作为谓语或定语描述**被试、认知或临床状态**（如「该被试表现正常」「结果异常」）时禁止；描述信号或数值特征（如「信号在正常范围内」「残差无异常」）不禁止。判定方式为**语义审查**；config 登记于 `interpret.conditional_forbidden`（`enforcement: manual_review`）。FR-09 已实现语义判定与正反例测试：禁止临床谓语用法、允许描述性用法（`test_fr09_conditional_forbidden_semantics`）。
- 不推断被试的认知状态或临床状态。
- 不做被试间/组间统计推断（00-constitution 第 2 节硬边界）。
- **数值只能由模板从实测结果填入，禁止手写数值**（计划书 6.3）。
- 证据字段缺失 → 拒绝解读，不得用默认值或 0 填充。
- 报告中的数值与步骤记录自动交叉校验，不一致则**报告生成失败**（FR-08）。

## 3. 拒绝解读的总原则

数据不足时拒绝解读，例如可用 trial 数过少或 SME 过高时，ERP 部分写明「数据不足，不予解读」。
拒绝句本身也是解读输出，必须带 `rule_id` 与证据数值，`is_refusal=true`。
拒绝优先于肯定：同一主题的拒绝条件满足时，抑制该主题的肯定性句子。

---

## 4. 规则清单

**规则总数：26 条**（R-HC×2、R-FIL×1、R-BAD×1、R-ICA×4、R-EPO×1、R-PSD×3、R-ERP×5、R-DL×2、R-LIM×7；以本节规则表为准，测试 `test_nfr04_rule_count_matches_spec` 校验）。**其中已实现并验证 24 条；R-DL-01/02 为阶段 5 深度学习占位，当前仅断言不输出，未实现。**

阈值全部为**占位值，未校准**，来源见 03-validation.md。

### 4.1 数据体检

| 编号 | 触发条件 | 模板句 | 证据字段 | 拒绝条件 |
| --- | --- | --- | --- | --- |
| R-HC-01 | `M-HC-01 > 0.25` | 「本次数据中被判定为坏道的通道占比为 {ratio}（{n_bad}/{n_total}），高于 {threshold}，后续结果受通道覆盖不足影响。」 | M-HC-01 | 总通道数为 0 |
| R-HC-02 | `M-HC-04 < 30` | 「有效数据时长为 {duration} s，低于 {threshold} s，频谱与 ERP 估计的稳定性有限。」 | M-HC-04 | 时长不可用 |

### 4.2 滤波与坏道

| 编号 | 触发条件 | 模板句 | 证据字段 | 拒绝条件 |
| --- | --- | --- | --- | --- |
| R-FIL-01 | 滤波步骤 `status=ok` | 「在 {notch_freq} Hz 处观察到 {atten} dB 的功率衰减（陷波与 {l_freq}–{h_freq} Hz 带通的联合效果）；通带内谱形保留相关为 {corr}。」 | M-FIL-01, M-FIL-02 | 任一指标不可用 |
| R-BAD-01 | `M-BAD-01 < 0.30` 且已插值 | 「插值通道与邻近通道的最小相关为 {corr}，低于 {threshold}，提示这些通道的空间插值可靠性有限。」 | M-BAD-01 | 未插值或指标不可用 → 改为说明未插值原因 |

### 4.3 ICA

| 编号 | 触发条件 | 模板句 | 证据字段 | 拒绝条件 |
| --- | --- | --- | --- | --- |
| R-ICA-01 | ICA `status=ok` | 「ICA 共剔除 {n_rejected} 个成分，分类概率分别为 {probs}；剩余方差保留率为 {var_ratio}。」 | M-ICA-01, M-ICA-02, **M-ICA-05** | ICA 跳过 → 输出跳过原因句 |
| R-ICA-02 | `M-ICA-05 < 0.50` | 「剩余方差保留率为 {var_ratio}，低于 {threshold}，提示剔除成分可能带走了较多信号，结果需谨慎看待。」 | **M-ICA-05** | 指标不可用 |
| R-ICA-03 | `M-ICA-03` 可用 | 「前额通道平均信号方差由 {var_before} 降至 {var_after}，下降比 {ratio}。{eog_note}」 | M-ICA-03, frontal_variance 前后值 | 无前额通道 → 拒绝并说明 |
| R-ICA-04 | `M-ICA-04` 可用（**有独立 EOG**） | 「前额信号在眼电参考上的投影方差由 {proj_before} 降至 {proj_after}，被剔除的 EOG 相关方差为 {removed}。」 | M-ICA-04, eog_projected_variance 前后值 | 无独立 EOG → 不触发 |

**`{eog_note}` 强制内容（OI-23 已裁决，用户 2026-11-26）**：
- 有独立 EOG 时：填「眼电参考为独立 EOG 导联」。
- **无独立 EOG 时必须填「前额方差下降不能区分眼电与脑活动」**，不得省略、不得改写为肯定性去除效果。

**禁止**：用相关系数表述伪迹去除量（相关系数尺度无关，已废弃）。R-ICA-03/04 一律方差 / 功率口径，且 `frontal_variance` 与 `eog_projected_variance` 前后值须并列展示。

### 4.4 分段

| 编号 | 触发条件 | 模板句 | 证据字段 | 拒绝条件 |
| --- | --- | --- | --- | --- |
| R-EPO-01 | `M-EPO-01 < 0.60` | 「epoch 保留率为 {ratio}（{n_keep}/{n_total}），低于 {threshold}；拒绝原因分布为 {reasons}。」 | M-EPO-01, M-EPO-02 | 分段跳过 → 输出跳过原因句 |

### 4.5 频谱

| 编号 | 触发条件 | 模板句 | 证据字段 | 拒绝条件 |
| --- | --- | --- | --- | --- |
| R-PSD-01 | 在 8–12 Hz 内检出高于 1/f 拟合曲线的谱峰（`M-PSD-02 ≥ 1`） | 「在 {通道集合} 观察到位于 {f0} Hz、高于 1/f 背景 {h} dB 的谱峰，处于 alpha 频段范围内。」 | M-PSD-02；`spectrum.alpha_peaks.<channel>` 的 `center_freq` / `height` | `M-PSD-01 < 0.75`（拟合不可信）或无检出峰 → 不触发 |
| R-PSD-02 | `M-PSD-01 < 0.75` | 「1/f 拟合优度中位数为 {r2}，低于 {threshold}，本报告不提供基于谱峰的解读。」 | M-PSD-01 | 拟合不可用 → 输出不可用原因 |
| R-PSD-03 | 频段功率表可用 | 肯定句：「各频段相对功率为：delta {delta}、theta {theta}、alpha {alpha}、beta {beta}、gamma {gamma}。频段定义见方法描述；{gamma_note}」其中 `{gamma_note}`：Raw 路径为「gamma 上限受 {h_freq} Hz 低通截断」或「gamma 未受本工具低通截断」；已分段输入为「gamma 上限的截断状态未知（输入已分段，未由本工具滤波）」（L10 口径）。拒绝句：「频段相对功率不可用，不提供完整频段功率解读：{reason}」 | 肯定句：`spectrum.band_power_relative.<band>` 的 `mean`；拒绝句：必须改用 `record.S12_spectrum.status` / `record.S12_spectrum.reason`，不得引用不存在的频段路径 | 任一频段不可用、`band_power_relative` 缺失/为空、或五频段总功率 ≤ 0 → 拒绝句，不填假值 |

**R-PSD-01 与 R-PSD-02 互斥**：拟合优度不足时只输出 R-PSD-02 拒绝句。

### 4.6 ERP

| 编号 | 触发条件 | 模板句 | 证据字段 | 拒绝条件 |
| --- | --- | --- | --- | --- |
| R-ERP-01 | 某条件下保留 trial 数 < `erp.min_trials`（占位 30） | 「在 {条件} 条件下，可用 trial 数为 {n}，低于 {N_min}，ERP 结果不稳定，本报告不提供该条件的 ERP 解读。」 | `erp.conditions.<cond>.n_trials`、`erp.min_trials` | — （本身即拒绝句） |
| R-ERP-02 | `per_condition.<cond>.M-ERP-02 > 2.0`（单条件 SME） | 「在 {条件} 条件下，标准化测量误差为 {sme} µV，高于 {threshold} µV，数据不足，不予解读。」 | `per_condition.<cond>.M-ERP-02`、`config.metrics.thresholds.M-ERP-02.yellow` | SME 不可用 → 输出不可用原因 |
| R-ERP-03 | 该条件 trial ≥ min_trials、`per_condition.<cond>.M-ERP-02 ≤ 2.0`、`per_condition.<cond>.M-ERP-01` 未落红档、峰值可用 | 「在 {条件} 条件下，{成分} 在 {通道集合} 的峰值幅度为 {amp} µV，潜伏期为 {latency} ms（搜索窗 {win_start}–{win_end} ms）；奇偶分半信度为 {rel}。」 | `per_condition.<cond>.M-ERP-01/02`；`erp.conditions.<cond>.peaks.<channel>` 的 `peak_amplitude_uv` / `peak_latency_ms`；`erp.peak_search_window` | 任一项不可用 → 拒绝 |
| R-ERP-04 | ERP `status=skipped` | 「未执行 ERP 分析：{skip_reason}。」 | 步骤记录 reason（ERP 不可用） | — |
| R-ERP-05 | `per_condition.<cond>.M-ERP-01 < 0.40`（红档，按 config 黄档阈值 `yellow`） | 「在 {条件} 条件下，奇偶分半信度为 {rel}，低于红档阈值 {threshold}，峰值结果不稳定，本报告不提供该条件的肯定性峰值解读。」 | `per_condition.<cond>.M-ERP-01`、`config.metrics.thresholds.M-ERP-01.yellow` | 信度不可用 → 由 R-ERP-03 的不可用拒绝处理 |

**拒绝优先（审查 02 M3/M6）**：R-ERP-01 / R-ERP-02 / R-ERP-05 任一满足即抑制该条件的 R-ERP-03。跨条件均值（质量表 `M-ERP-01/02`）不得用于替代单条件触发判断；单条件红档但均值未红档时，仍拒绝该条件。

**实现口径（2026-11-27）**：当前 `erp.components` 为空、无成分定义，R-ERP-03 的 `{成分}` 以**窗内绝对值最大的通道名**代替，并在证据中列出该通道、峰值与潜伏期；待成分定义校准后按成分搜索窗输出。

### 4.7 深度学习增强（仅启用时）

| 编号 | 触发条件 | 模板句 | 证据字段 | 拒绝条件 |
| --- | --- | --- | --- | --- |
| R-DL-01 | FR-12 启用且两方法均运行 | 「成分分类并列对照：{method_a} 剔除 {n_a} 个成分，{method_b} 剔除 {n_b} 个；剔除后剩余方差保留率分别为 {var_a}、{var_b}。模型：{model_name} {model_version}。该对照仅在半合成基准上验证。」 | M-ICA-01, **M-ICA-05**（两方法）, 模型名与版本 | 任一方法未运行 → 拒绝并说明 |
| R-DL-02 | FR-13 启用且去噪完成 | 「去噪前后：{metric_name} 由 {before} 变为 {after}。模型权重哈希 {hash}。该结果仅在半合成基准上验证，不构成对真实数据泛化能力的宣称。」 | 去噪前后可验证指标, 权重哈希 | 指标不可用 → 拒绝 |

**约束**：成分分类概率只作为剔除依据如实展示，**不据此推断被试状态**；去噪效果只引用去噪前后可验证的指标（计划书 6.4）。

### 4.8 局限性（自动生成，必出现）

| 编号 | 触发条件 | 模板句 | 证据字段 |
| --- | --- | --- | --- |
| R-LIM-01 | 总是 | 「本报告基于单被试单次记录，未做被试间或组间统计检验，不用于临床判断。」 | —（允许空证据） |
| R-LIM-02 | `n_channels < 32`（占位） | 「通道数为 {n_channels}，空间覆盖有限，拓扑与源定位相关结论受限。」 | `summary.n_channels` |
| R-LIM-03 | 存在未校准阈值 | 「质量评级阈值中有 {n_uncalibrated} 项为占位经验值，尚未在测试数据上校准，评级仅供参考。」 | `metrics.uncalibrated_threshold_count` |
| R-LIM-04 | 电极位置缺失 | 「电极位置信息缺失，拓扑图与空间插值不可用，已按降级策略处理。」 | `meta.montage_available` |
| R-LIM-05 | 实际存在 `S18_denoise` 记录且 `status in ("ok", "degraded")`（FR-13 未实现前不得仅凭配置开关触发） | 「深度学习模块仅在半合成基准上验证，对真实数据的泛化能力未知。」 | `record.S18_denoise.status` / `record.S18_denoise.reason` |
| R-LIM-06 | 输入已分段（`is_epoched=True`） | 「输入已是分段数据，本工具未对其做预处理，因此无法评价其预处理质量。」 | `meta.is_epoched` |
| R-LIM-07 | 无独立 EOG 且 ICA 已执行 | 「前额方差下降不能区分眼电与脑活动。」 | `meta.eog_channels` 为空 |

---

## 5. 测试要求

- 每条规则一个单元测试：给定指标输入，断言输出句子或拒绝结果（计划书 6.3）。
- 测试文件 `tests/test_fr09_rules.py`，测试名 `test_rule_<编号小写>`，例如 `test_rule_erp_01`、`test_rule_psd_01`。
- 框架级测试在 `tests/test_fr09_interpret.py`（见 01-requirements.md FR-09）。
- 必须覆盖：触发/不触发、拒绝优先于肯定、证据缺失时拒绝、禁用词扫描、确定性（同输入两次输出完全一致）、数值全部来自步骤记录。
- 条件式禁用词（`正常`/`异常`）的语义判定已实现：`test_fr09_conditional_forbidden_semantics` 覆盖「禁止临床谓语用法、允许描述性用法」正反例。
- **状态**：**部分实现**（2026-11-28）：24 条规则已实现并逐条验证；R-DL-01/02 为阶段 5 占位，仅断言不输出。`tests/test_fr09_rules.py` 规则测试 **28 项**（26 条规则各一 + 1 个边界 + 1 个 R-LIM-05 触发用例）；连同 `tests/test_fr09_interpret.py` 框架 11 项，共 **39 项**通过；条件式禁用词语义判定已实现。

## 6. 变更记录

| 日期 | 版本 | 变更 | 原因 | 影响范围 |
| --- | --- | --- | --- | --- |
| 2026-11-26 | v1.0 | 从计划书 v0.2 第 6.3 节拆出；保留 R-ERP-01 / R-PSD-01 原文模板；补齐覆盖各步骤与局限性的规则共 20 条；明确禁用词表、拒绝优先、代理指标标注 | 阶段 0 规范定稿；使「每句可追溯」可逐条测试 | FR-09, FR-08；阈值待校准 |
| 2026-11-26 | v2.0 | R-ICA-03 改为方差下降比口径，新增 R-ICA-04（被剔除的 EOG 相关方差）；R-ICA-01/02、R-DL-01 的剩余方差保留率引用由 M-ICA-04 改为 **M-ICA-05**；`{proxy_note}` 换为强制 `{eog_note}`，无 EOG 时必须写「前额方差下降不能区分眼电与脑活动」；新增 R-LIM-06（已分段无法评价预处理质量）、R-LIM-07（无 EOG 局限）。规则总数 20→**22** | 用户 2026-11-26 裁决 OI-23/24；计划书 v0.2 第 6.1 节改用方差口径 | FR-09、FR-08、M-ICA-03/04/05；逐规则测试须同步新增与改断言 |
| 2026-11-27 | v2.1 | 审查 01 M3：以第 4 节规则表为准重新计数，实际 **25 条**（v1.0 声称 20、v2.0 声称 22 均与规则表不符）；在 §4 增加机器可读「规则总数：25 条」声明供一致性测试校验；同步矩阵 FR-09、README、tasks 的规则数 | 审查 01 M3 指出规则表 25 条与变更记录 22 条、矩阵/README/tasks 20 条三方不一致；逐规则测试须按 25 条设计 | §4 规则计数、FR-09 验收清单；规则内容未变 |
| 2026-11-27 | v2.2 | 审查 01 M4：R-LIM-01 模板「不构成临床诊断」改为「不用于临床判断」；禁用词拆为「严格禁用词（与 config 完全一致，不设豁免）」与「条件式禁用（正常/异常，语义审查）」；config 增加同步注释 | 旧模板含严格禁用词「诊断」，必然触发禁用词扫描；用户裁决不设豁免，改写模板而非加白名单 | §2 禁用词、R-LIM-01；新增一致性测试校验词表与模板 |
| 2026-11-27 | v2.3 | 审查 01 L9：明确条件式禁用词判定方式（单句、临床谓语/定语才禁止；描述性用法允许；人工/语义审查）；config 新增 `interpret.conditional_forbidden`（words + enforcement=manual_review）；FR-09 实现前只登记不扫描，实现时须补正反例测试 | 原表述「作为临床判断时」无可执行判定方式，config 也未登记 | §2、§5、config；新增一致性测试校验登记 |
| 2026-11-27 | v2.4 | 阶段 3 实现：R-ERP-03 当前以最强峰通道名代替 `{成分}`；R-PSD-03 的 gamma 截断句按 Raw/Epochs 分支（已分段为「截断状态未知」，与 L10 一致）；§5 状态改为已实现；条件式禁用词语义判定已落地 | FR-05 无成分定义；L10 要求已分段输入不套用 config 低通结论 | §4.5、§4.6、§5；规则总数仍 25，模板语义更严格 |
| 2026-11-27 | v2.5 | 审查 02 批次 2（M3/M6/M7）：新增 R-ERP-05（单条件 M-ERP-01 红档拒绝并抑制 R-ERP-03），规则总数 25→**26**；R-ERP-01/02/03 触发与证据改用 `per_condition.<cond>.*`；R-PSD-01/03 与 R-LIM-02~07 证据改为真实分析/记录路径；§1 新增证据路径合法性表；R-LIM-01 允许空证据 | 审查 02 M3 同编号不同值、M6 低信度肯定句、M7 证据指向 M-PSD-03/M-ERP-03/meta.n_subjects/metrics.n_uncalibrated 等不存在字段 | §1、§4.5、§4.6、§4.8、§5；逐规则测试 26 项；无阈值变更 |
| 2026-11-27 | v2.6 | 计数校正：`test_fr09_rules.py` 实际为 26 条规则各一 + 1 个“单条件红档但均值未红档”边界用例，共 27 项；§5 状态文字同步 | 审查 02 批次 4 复核 collect-only 实际用例数与状态文字 | §5 状态；规则内容与条数未变 |
| 2026-11-27 | v2.7 | 审查 02 批次 5（L3）：明确「规则表 26 条 = 已实现验证 24 条 + 阶段 5 占位 2 条（R-DL-01/02 未实现）」；§5 由「已实现」改为「部分实现」并删除「仅登记、不扫描」过期表述 | 避免把 2 条空断言占位计入已实现规则；条件式禁用词扫描已在 FR-09 落地 | §2、§4、§5；规则内容与条数未变 |
| 2026-11-28 | v2.8 | 审查 03 批次 1：R-PSD-03 拒绝分支改用 `record.S12_spectrum.status/reason` 证据，覆盖缺失/空/零功率；R-LIM-05 触发改为实际 `S18_denoise` 记录，FR-13 未实现前配置开关不输出 | 审查 03 S1 实测证据路径不存在导致 `InterpretationError`；L5 配置开关产生无依据声明 | §4.6、§4.8；规则总数与阈值未变 |
| 2026-11-28 | v2.9 | 审查 03 批次 2（L2）：§5 测试计数改为实际 collect-only：规则测试 28 项 + 框架 11 项 = 39 项 | 原文 27 项只对应旧规则文件，与全量实际不符 | §5；规则内容/条数未变 |