# 02 预处理与分析流水线规范

版本 v2.24 ｜ 日期 2026-11-29 ｜ 来源：计划书 v0.2 第 5 节 ｜ 覆盖：FR-01, FR-02, FR-03, FR-04, FR-05, FR-06, FR-11, NFR-03, NFR-04

**除明确注明已校准者外，数值参数均为占位值，未经测试数据校准。** 机器可读实例见 `config/default.yaml`，两者必须一致；改参数先改本文件再改 YAML 再改代码。逐项校准状态见 03-validation.md 第 3 节登记表。

---

## 0. 步骤记录（StepRecord）—— 全局唯一事实载体

计划书 5.2 关键设计：每个处理步骤往同一份步骤记录写入，界面开关、执行日志、报告、复现脚本都从它生成。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `step_id` | str | 稳定编号，如 `S01_read`、`S03_filter` |
| `order` | int | 执行序号，从 1 起 |
| `name` | str | 中文步骤名（界面与日志展示） |
| `requirement` | str | 追溯的需求编号，如 `FR-03` |
| `params` | dict | 本步实际生效的全部参数（来自配置快照，不含默认省略） |
| `status` | enum | `ok` / `skipped` / `degraded` / `disabled` / `failed` |
| `reason` | str | 执行理由；跳过/降级/禁用时必填原因 |
| `metrics_before` | dict | 处理前指标（指标编号见 03-validation.md） |
| `metrics_after` | dict | 处理后指标 |
| `figures` | list[dict] | `{kind: before/after/comparison/topomap, path: str, caption: str}` |
| `duration_s` | float | 实测耗时（NFR-01） |
| `input_hash` | str | 输入数据 SHA256（可复现） |
| `output_hash` | str | 输出数据 SHA256 |
| `software` | dict | 关键库版本（mne / numpy / scipy 等） |

约束：
- 步骤函数为**纯函数**：不修改输入对象、不依赖全局状态、不直接渲染界面或写报告（NFR-04）。
- **记录快照（审查 02 复核 M2）**：构造 `StepRecord` 时对 `params`、`metrics_before`、`metrics_after`、`figures` 做深拷贝快照；不可深拷贝对象保留原引用，但容器本身必须独立。确保记录与 `result.analysis` 不共享可变对象，否则原地篡改分析字典会同时改写「来源记录」，交叉校验失效。回归测试见 traceability FR-08 的 `test_fr08_inplace_*` 4 项。
- 报告中的任何数值必须能在步骤记录中找到来源；交叉校验不一致则报告生成失败（FR-08）。**报告生成阶段任何未预期异常（含解读证据解析失败）必须统一转为 `ReportError`，不得把 `InterpretationError`/原生异常直接抛给界面。**
- 跳过/降级的步骤**仍写入记录**，不得静默省略（P3 透明可控）。

### 0.1 通道索引契约（用户 2026-11-28 实测越界）

- 对 `raw.get_data(picks=...)` / `epochs.get_data(picks=...)` 返回的二维数组，行号只能是 **`0 .. len(picks)-1`**；禁止把全局 picks 元素直接当子集数组行号。通道名必须由**同一 picks**生成：`[inst.ch_names[i] for i in picks]`。
- 通道筛选（EEG、排除坏道、montage 匹配）必须显式落到 picks；不得一路用「全部通道名」、另一路用「排除坏道后的数据」。
- 前后对比图与指标对比按 `before.ch_names` / `after.ch_names` 的**公共 EEG 通道名**对齐，禁止假设两者通道数、顺序或坏道集合相同。
- 子集通道索引越界属于必须修复的缺陷，不得用截断、补零或静默跳过掩盖。

步骤链固定顺序：

```
S01_read → S02_healthcheck → S03_notch → S04_bandpass → S05_bads_detect
→ S06_bads_interpolate → S07_rereference → S08_ica_fit → S09_ica_classify
→ S10_ica_apply → S11_epoch → S12_spectrum → S13_erp → S14_metrics
→ S15_interpret → S16_report → S17_repro
```

**导出步骤记录（审查 02 M13，2026-11-27）**：

| 步骤 | 生成位置 | 记录内容 | 挂载方式 |
| --- | --- | --- | --- |
| `S15_interpret` | `interpret(..., with_record=True)` | 解读条数、拒绝条数、rule_id 清单、输入/输出哈希、耗时 | 由 `build_report` 纳入统一链 |
| `S16_report` | `build_report` | 8 章节、指标条数、HTML 字节数、HTML SHA256、耗时 | `ReportBundle.records`（S01–S16） |
| `S17_repro` | `build_bundle` 打包完成后 | 包大小、S01–S16 条数、zip SHA256、耗时 | 由 `ReproBundle.records` 返回 |

- 复现包 `manifest.json` 的 `step_records` 写入 S01–S16，**不写入 S17**（S17 的 `output_hash` 是 zip 自身哈希，写入包内会形成自引用）；S17 记录随 `build_bundle` 返回值提供，并在 manifest 的 `audit_chain.s17_note` 说明。
- 单独调用 `interpret()` 默认仍返回解读列表；需要审计记录时用 `with_record=True`。

---

## 1. 读取（FR-01）

### 1.1 支持格式与实现依据

| 格式 | 读取入口 | 备注 |
| --- | --- | --- |
| EDF | `mne.io.read_raw_edf` | 含 annotation 通道，转为事件 |
| BDF | `mne.io.read_raw_bdf` | annotation 未解析出事件时检查 `Status`/`STIM` 通道，用 `mne.find_events` 转为统一事件标注 |
| SET | `mne.io.read_raw_eeglab` / `mne.read_epochs_eeglab` | 需同名 `.fdt`；已分段数据走 epochs 入口 |
| BrainVision | `mne.io.read_raw_brainvision` | `.vhdr` 为入口；必须同名 `.eeg`，`.vmrk` 可选；缺文件给中文 `InputError` |
| FIF | `mne.io.read_raw_fif` / `mne.read_epochs` | 自动识别连续 Raw 与已分段 Epochs |
| GDF | `mne.io.read_raw_gdf` | 统一捕获异常为中文 `InputError` |
| CNT | `mne.io.read_raw_cnt` | 统一捕获异常为中文 `InputError` |

- **BrainVision 单传 `.eeg`**：若同目录存在同名 `.vhdr`，自动从 `.vhdr` 读取并在 S01 记录 `requested_path`/自动切换说明；无 `.vhdr` 时抛中文 `InputError`：「BrainVision 的 .eeg 文件不含头信息，请同时上传对应的 .vhdr 与 .vmrk 文件；若为其他设备专有 .eeg 格式，请先导出为 EDF/BDF/SET」。
- **孤立伴随文件**：单独 `.fdt`、`.vmrk` 或 `.eeg` 不能作为主入口；UI 与 loader 都要给出补传提示，不得尝试读取或静默跳过。
- **多文件输入**：UI 将同一批上传文件放入同一临时目录；主入口优先级 `.vhdr` > `.set` > 其他单一主文件；多个主文件同时存在时给中文冲突提示。复现包 manifest 的 `input.companions` 记录所有同名伴随文件（名称、SHA256、大小、可选 URL）。
- **API 依据要求**：实现前必须在已安装的 mne 1.13.2 上用小例子跑通，确认参数名与返回类型，不凭记忆写（总则）。

### 1.2 通道名规范化与电极位置（阶段 0 实测，强制）

**实测事实**（mne 1.13.2，PhysioNet S001R01.edf）：

- 原始通道名带尾点且大小写与 MNE 标准 montage 不一致：`Fc5.`、`C3..`、`Fcz.`、`Af7.`。
- 直接读取时 `get_montage()` 为 `None`；**仅去掉尾点仍不匹配**（`FC5`/`CP5`/`AF7`/`PO7` 等 28 个通道落空）。
- 去尾点 + 大小写不敏感匹配 `standard_1020` 后，**64 个通道全部匹配成功**，`set_montage(on_missing='raise')` 通过，取得 64 个电极位置。

**规范化的强制步骤**：
1. 去掉通道名尾部的点（`.`）。
2. 以大小写不敏感方式匹配 `mne.channels.make_standard_montage('standard_1020')` 的通道名，重命名为标准名。
3. 尝试 `set_montage`；全部匹配 → `montage_available=True`；部分匹配 → 记录未匹配清单，按降级策略处理；全不匹配 → `montage_available=False`。
4. 规范化前后的通道名映射必须写入步骤记录（可复现与可追溯）。

**结论**：PhysioNet 数据**并非无电极位置**，规范化后拓扑图与球面插值可用。计划书第 9 节「电极位置缺失」风险只在规范化失败时触发。登记为 OI-20。

**MNE 版本锁定（OI-26 已裁决，用户 2026-11-26：暂不处理）**：`standard_1020` 在 mne 1.13.2 已弃用、1.14 将移除。裁决为**锁定 MNE 版本，升级前再评估**。`requirements.in` 显式钉住 `mne==1.13.2`，锁文件同步。切换到 `colin27_1020` 会改变电极坐标，进而影响插值与拓扑图，须在升级时重新校准。

### 1.3 EOG 通道识别（阶段 0 实测，强制）

**实测事实**（EEGLAB `eeglab_data.set`）：

- 默认 `read_raw_eeglab` 把 32 个通道**全部**读为 `eeg` 类型，其中 `EOG1`、`EOG2` 未被识别为眼电。
- 传 `eog='auto'` 后得到 30 `eeg` + 2 `eog`。
- 该数据集前额通道只有 `FPz`，**无 Fp1/Fp2**。
- PhysioNet 64 通道无独立 EOG，但规范化后含 `Fp1`/`Fpz`/`Fp2`，可作眼电代理。

**要求**：读取 SET 时必须显式处理 EOG 类型（`eog='auto'` 或按通道名指定），并把识别结果写入元信息。否则 M-ICA-03 会错误地走代理路径。登记为 OI-21。

### 1.4 输出元信息

`format`、`n_channels`、`sfreq`、`duration_s`、`n_events`、`event_types`、`is_epoched`、`montage_available`（规范化后）、`ch_names`（规范化后）、`ch_name_mapping`、`eog_channels`、`input_hash`。

### 1.5 输入限制（FR-11）

- 大小上限 `io.max_file_size_mb`（占位 200，计划书未给初值，OI-13）。
- 扩展名白名单 `io.allowed_extensions`。
- 全部读取异常必须捕获并转为可读消息，界面不得出现 traceback。
- 路径含中文/空格必须正常工作（本项目路径即含中文）。

### 1.6 用户剔除无用电极（2026-11-29 新增）

- 配置键 `preprocess.drop_channels`，默认 `[]`；可为空列表、通道名列表，或 UI 手动输入的逗号分隔字符串。空列表必须与既有行为完全一致。
- 在读取完成、做 EOG 识别/通道名规范化/montage/事件解析之前，对 Raw 或 Epochs 调用 `drop_channels`；因此实际剔除项按输入文件原始通道名匹配，支持大小写不敏感回退。
- 不在数据中的名称安全忽略，并在 S01 `params.drop_channels_missing`、`metrics_after` 与中文 `reason` 中列明；不得静默丢弃配置。
- 剔除后剩余 EEG 通道（`mne.pick_types(..., eeg=True)`）少于 2 个时抛中文 `ParamError`，提示减少剔除项并至少保留 2 个 EEG 通道。
- S01 必须记录 `drop_channels_requested`、`drop_channels_applied`、`drop_channels_missing`、剔除前后通道数与剔除数量；报告概览、预处理摘要和配置快照均显示实际剔除项与忽略项。
- 剔除后的通道集合用于 S02 体检与后续全部步骤；复现包 `config.yaml` 必须包含 `preprocess.drop_channels`，manifest 的 S01 记录必须保留同样信息。
- 已分段输入同样在 S01 执行剔除；之后仍按 §3.8 跳过 S03–S11。

### 1.7 边界与降级

见 01-requirements.md FR-01 / FR-11 边界清单。不支持格式的消息必须列出当前支持的扩展名。

---

## 2. 体检（FR-02）——「原始数据初筛」口径

- **只报告，不修改数据**。坏道判定函数与 FR-03 共用，避免两处阈值漂移（OI-05）。
- **口径命名（OI-25 已裁决，用户 2026-11-26）**：体检产出的坏道清单叫「**原始数据初筛**」，字段 `raw_screen_flat_channels` / `raw_screen_noisy_channels` / `raw_screen_channels`。**初筛结果不进入评级**，只在界面与报告展示。
- 进入评级的是 S05 滤波后的「**用于插值的坏道**」（`bads_for_interpolation`），M-HC-01 在 S05 取值并评级。详见 03-validation.md 1.1。
- 平坦通道判据：滑动窗内标准差 < `healthcheck.flat_std_uv`（占位 0.1 µV）且持续 ≥ `flat_min_duration_s`（占位 1 s）。
- 高噪声通道判据：通道方差在全部通道中的 z 分数 > `healthcheck.noisy_z_threshold`（占位 3.0）。
- 有效时长（M-HC-04）：以 `healthcheck.flat_min_duration_s` 为滑窗，**平坦通道占比低于 `healthcheck.flat_majority_fraction`（占位 0.5）** 的时间计为可用，累计成秒数；平坦通道占比 ≥ 该比例的窗口不计入。该比例是占位参数，未校准（审查 01 M8）。
- **已分段输入（审查 02 M12）**：`summary.effective_duration_s` 取输入总数据时长（`meta.duration_s`，即 `n_epochs × epoch_length`），**写入 S02 `metrics_after["M-HC-04"]` 并参与评级**；因已分段数据无法做连续平坦检测，不做平坦修正，报告注明「已分段输入，按总数据时长计，未做平坦修正」。不得出现摘要有时长而指标不可用的矛盾。报告渲染回归测试：`tests/test_fr08_report.py::test_fr08_epoched_health_note`。
- 输出字段清单见 01-requirements.md FR-02，缺字段即验收失败。
- 报告与界面必须标明「原始数据初筛」与「用于插值的坏道」两个名称，不得混用或让用户误以为二者相同。

---

## 3. 预处理（FR-03）

### 3.1 工频陷波（S03）

- 参数：`preprocess.notch.freqs`（占位 [50.0]，可切 [60.0]）、`width_hz`（占位 1.0）。
- **顺序决策**：陷波在带通**之前**执行。理由：若先做 1–40 Hz 带通，50 Hz 已被低通衰减，陷波贡献无法与低通区分。
- 陷波频率 ≥ Nyquist（sfreq/2）时自动禁用并写 `status=disabled` + 原因。
- 指标 `M-FIL-01 工频峰衰减量` 定义为：**原始谱**在陷波频率处的功率与**滤波阶段结束后**谱在同频率处功率的 dB 差，即陷波与带通的联合效果，报告须如实标注该口径（OI-01）。

### 3.2 带通滤波（S04）

- 参数：`l_freq` 1.0 Hz、`h_freq` 40.0 Hz（占位，来自计划书 5.3）、`method=fir`、`fir_design=firwin`。
- 校验：`0 < l_freq < h_freq < sfreq/2`；非法参数拒绝执行并给可读提示，不静默纠正。
- 指标 `M-FIL-02 通带内谱形保留`：通带（占位 2–38 Hz）内滤波前后 PSD 的相关系数。

### 3.3 坏道检测（S05）与插值（S06）——「用于插值的坏道」口径

- **口径命名（OI-25 已裁决）**：S05 在**滤波后**数据上判定，产出字段 `bads_for_interpolation`。**只有这个口径进入评级**（M-HC-01）。与体检的「原始数据初筛」并存，二者可能不同，报告须分别标明。

- **检测**：复用体检的平坦判据 + 方差 z 分数 + 与邻近通道相关性（占位阈值 `bads.corr_threshold=0.2`）。方差 z 阈值**统一来自 `healthcheck.noisy_z_threshold`**，`preprocess.bads` 不再保留独立 z 阈值（审查 01 M9）；S05 步骤参数记录 `z_threshold` 与 `z_threshold_source`，保证展示与实际执行一致。
- 插值：`preprocess.bads.interpolate=true`，方法由 `preprocess.bads.interpolate_method` 选择（`spline` 默认 / `MNE`），需电极位置。
- **降级**：电极位置缺失 → 不插值，仅标记坏道并在后续步骤排除；`status=degraded` + 原因。
- 邻近通道数 < `bads.min_neighbors`（占位 3）→ 该通道不插值，标记并说明。
- 指标 `M-BAD-01`：插值通道与邻近通道的相关性（插值后）。

### 3.4 重参考（S07）

- 默认平均参考（计划书 5.3）。`preprocess.rereference.method=average`。
- 坏道在重参考前排除，避免污染平均。
- 电极位置缺失时平均参考仍可用（不依赖位置）。

### 3.5 ICA（S08 拟合 / S09 分类 / S10 应用）

- 拟合参数：`n_components`（占位 20）、`method=infomax`、`random_state=meta.seed`（占位 42）、`max_iter`（占位 500）。
- ICA 拟合用 1 Hz 高通副本（`ica.fit_highpass_hz`，占位 1.0），应用回原带通数据——此为 MNE 常规做法，实现前须小例子验证。
- 成分分类方法由 `dl.ic_method` 决定。**OI-02 已裁决（用户，2026-11-26）：默认 `iclabel`，电极位置缺失或通道太少时退回规则法。** 因此 ICLabel 默认路径在**阶段 1** 落地；FR-12 的「两方法并列对比 + 模型名版本写入报告」仍留阶段 5。
- 通道数 < `ica.min_channels`（占位 8）→ 跳过 ICA，`status=skipped` + 原因。
- 电极位置缺失（规范化后仍无 montage）或通道数 < `dl.iclabel_min_channels`（占位 16）→ 分类退回规则法，`status=degraded` + 原因。

#### 3.5.1 ICLabel 实测 API 事实（mne-icalabel 0.10.0 + onnxruntime 1.32.0，阶段 1 实测）

- 入口：`mne_icalabel.label_components(inst, ica, method="iclabel")`。
- 返回 `{"y_pred_proba": ndarray(n_components,), "labels": list[str](n_components,)}`。
  **注意**：`labels` 是**类别名字符串列表**，不是概率矩阵；文档字符串中「shape (n_components, n_classes)」的描述指的是内部矩阵，易误读。
- 完整概率矩阵在 `ica.labels_scores_`，形状 `(n_components, 7)`。
- 类别顺序（源自 `mne_icalabel/iclabel/_config.py`）：`0 brain`、`1 muscle artifact`、`2 eye blink`、`3 heart beat`、`4 line noise`、`5 channel noise`、`6 other`。
- 实测可用：EEGLAB 30 s 片段 ICA 拟合 1.6 s + 分类 0.8 s；PhysioNet 40 s 片段拟合+分类 12.1 s。权重可正常获取，无需手工下载。

#### 3.5.2 剔除策略（占位，待校准）

- **只剔除伪迹类**：`muscle artifact`、`eye blink`、`heart beat`、`line noise`、`channel noise`。
- **不剔除** `brain` 与 `other`。理由：`other` 语义不明，自动剔除会误删信号；实测 PhysioNet S001R04 在 0.8 阈值下若含 `other` 会剔除成分 19（other, 0.924），属过度剔除。
- 判据：类别属伪迹类 **且** `y_pred_proba >= dl.ic_threshold`（占位 0.8）。
- 规则法判据（降级时用）：成分时间序列与眼电参考（真实 EOG 或前额代理）的相关绝对值 > `dl.rule_corr_threshold`（占位 0.5），或成分峰度/方差 z 分数超阈值。阈值均为占位，待校准。
- 指标（**计划书 v0.2 已改为 5 项，见 03-validation.md 1.4**）：`M-ICA-01` 剔除成分数、`M-ICA-02` 剔除成分分类概率、`M-ICA-03` **前额通道方差下降比**、`M-ICA-04` **被剔除的 EOG 相关方差**（仅有真实 EOG 时）、`M-ICA-05` 剩余方差保留率。
- **禁止用相关系数衡量伪迹去除量**（OI-23 已裁决）。报告须并列展示 `frontal_variance` 与 `eog_projected_variance` 的前后值；无 EOG 时注明「前额方差下降不能区分眼电与脑活动」。
- **M-ICA-03 的眼电参考问题**：两个测试数据集均可能无独立 EOG 通道，需以前额通道（Fp1/Fp2 等）作代理，代理策略与局限必须写入报告（OI-10）。

### 3.6 分段（S11）

- 参数：`tmin` -0.2 s、`tmax` 0.8 s、`baseline` [-0.2, 0.0]、`reject_peak_to_peak_uv` **250（已校准：6 被试合并，依据第 8.2 节）**、`event_repeated` **drop**。tmin/tmax/baseline 仍为占位，须按事件类型校准。
- **基线来源显式传递（审查 02 M5）**：S11 成功分段时，`Epochs` 由本工具按 `preprocess.epoch.baseline` 施加基线，步骤记录必须写 `baseline_source="tool_applied"`、`baseline_applied_by_tool=true` 与实际基线窗口；pipeline 将该上下文传入 S13，S13 不得仅凭 `Epochs.baseline` 非空推断为输入自带基线。
- **同采样点重复事件（用户 2026-11-28 实测触发 MNE `Event time samples were not unique`）**：
  - 配置键 `preprocess.epoch.event_repeated`，合法值 `drop` / `merge` / `error`，默认 `drop`；非法值抛中文 `ParamError`。
  - 构造 `mne.Epochs` 前，按筛选后的 `events[:, 0]` 统计：`n_repeated_events` 为每个重复采样点首个之外的事件数，`n_repeated_event_samples` 为涉及采样点数，`repeated_event_labels` 为涉及的事件标签（去重）。
  - `drop`：保留同采样点首个事件、丢弃后续事件。`n_repeated_events > 0` 时，S11 `metrics_after` 必须写 `n_repeated_events_dropped=n_repeated_events`，`reason` 用中文写明数量、采样点数、涉及标签与策略，`status="degraded"`。**不得静默丢弃。**
  - `merge`：按 MNE 语义合并为组合事件；同样记录 `n_repeated_events`、`n_repeated_event_samples`、`repeated_event_labels`，不写 `n_repeated_events_dropped`，`status="degraded"`。
  - `error`：出现重复事件时转为中文 `ParamError`，不得把 MNE 原生 `RuntimeError` 直接抛给界面。
  - S11 记录的 `event_id` 为实际构建后的 `epochs.event_id`。被丢弃后为空的条件不得进入条件计数或后续 ERP 索引；条件计数使用 `epochs.event_id` 的安全过滤结果。
- **空 Epochs（`len(epochs) == 0`，用户 2026-11-28 实测触发）**：S11 必须 `status="degraded"`，`M-EPO-01=0.0`，`M-EPO-02` 写入完整拒绝原因分布；S11 步骤图改为**拒绝原因统计条形图**，不得绘制空白占位图；`reason` 用中文列出主要丢弃原因（窗口越界/边界标注/峰峰值超阈值等）并给出检查伪迹、事件位置或在专家模式调整窗口/阈值的建议。S13 不得对该空 Epochs 调用 `average()`。
- **单条件空（`len(epochs[cond]) == 0`，其他条件非空）**：S11 在 `metrics_after.empty_conditions` 标出该条件、`status="degraded"`，`reason` 注明该条件有效试次为 0；S13 跳过该条件的 `average()` 与绘图，写 `per_condition.<cond>.n_trials=0`、`M-ERP-01/02=None`，其他条件继续计算；报告 ERP 图同样跳过空条件，不得中断。
- 无事件 → `status=skipped`，FR-05 置灰。
- 已分段数据（SET）→ **不做预处理**，见第 3.8 节（OI-24 已裁决）。
- 指标：`M-EPO-01` epoch 保留率、`M-EPO-02` 拒绝原因分布。

### 3.7 专家模式

- 每步参数可在专家模式修改（FR-03 验收）。修改后必须重新校验合法性、重跑受影响步骤、更新步骤记录与配置快照。
- 初学者档只读（FR-06）。

### 3.8 已分段输入的处理范围（OI-24 已裁决，用户 2026-11-26）

**裁决**：**不补 Epochs 版预处理链。** 输入已分段（SET epochs）时：

| 环节 | 是否执行 |
| --- | --- |
| 读取（S01） | 执行 |
| 体检（S02） | 执行（按 epochs 口径） |
| 预处理 S03~S11 | **不执行**，逐步写 `skipped` 记录并说明原因 |
| 频谱 / ERP（阶段 2） | **须支持 Epochs 输入**，正常执行 |

**强制报告注明**：已分段输入的报告必须写明「**输入已是分段数据，本工具未对其做预处理，因此无法评价其预处理质量**」。不得让用户误以为数据经过本工具的质量控制。

**对阶段 2 的约束**：`src/analysis/spectrum.py` 与 `src/analysis/erp.py` 必须同时接受 `Raw` 与 `Epochs`；这是阶段 2 的验收条件之一。

**与计划书 5.4 的差异**：计划书原文只说「SET 已是分段数据时跳过分段步骤」，本裁决扩大为跳过整个预处理链。差异已记录，以本规范为准（计划书第 5 行说明：specs/ 为现行权威版本）。

---

### 3.9 参数校验（审查 02 M11）

所有专家参数在对应步骤入口校验；非法值统一抛 `ParamError`，消息用中文说明参数名、当前值与合法范围、修改建议。不得静默纠偏，也不得把 `ValueError/AssertionError` 直接抛给界面。

| 步骤/模块 | 校验 |
| --- | --- |
| S03 `run_notch` | `width_hz > 0`；陷波频率 > 0；频率 ≥ Nyquist 仍按规范自动禁用（不视为非法） |
| S04 `run_bandpass` | `0 < l_freq < h_freq < sfreq/2` |
| S05 `run_detect` | 邻域相关阈值 ∈ [0,1]；`healthcheck.noisy_z_threshold > 0` |
| S06 `run_interpolate` | `interpolate_method ∈ {spline, MNE}`；`n_neighbors_for_metric ≥ 1`；`0 ≤ min_neighbors ≤ n_neighbors_for_metric` |
| S07 `run_rereference` | `method == "average"` |
| S08 `run_fit` | `n_components ≥ 1`；`max_iter ≥ 1`；`0 ≤ fit_highpass_hz < sfreq/2`；method ∈ {infomax, fastica, picard}；`min_channels ≥ 1`。`n_components` 超过可用通道/秩时**显式降级并记录**（`requested_n_components` + reason），不静默 |
| S09 `run_classify` | `0 ≤ ic_threshold ≤ 1`；`0 ≤ rule_corr_threshold ≤ 1`；`rule_kurtosis_threshold ≥ 0`；`iclabel_min_channels ≥ 1` |
| S11 `run_epoch` | `tmin < tmax`；`baseline[0] < baseline[1]` 且落在 `[tmin, tmax]`；`reject_peak_to_peak_uv ≥ 0`；`event_repeated ∈ {drop, merge, error}` |
| S12 `spectrum.run` | `0 < fmin < fmax ≤ sfreq/2`；`window_s > 0`；各频段 low < high；`peak_threshold ≥ 0`；`max_n_peaks ≥ 1`；`peak_width_limits` low < high；`alpha_peak_search` low < high 且落在 `[fmin, fmax]` |
| S13 `erp.run` | `min_trials ≥ 1`；`baseline[0] < baseline[1]`；`peak_search_window[0] < peak_search_window[1]`；基线窗超出数据范围仍按既有降级规则处理，不抛错 |

UI 专家模式须给 `number_input` 设置合理 min/max（与上表一致）；捕获 `ParamError/InputError` 后用 `st.error` 显示中文消息，不泄露 traceback。

## 4. 频谱分析（FR-04）

- 方法：Welch（`spectrum.method=welch`），窗长 `window_s`（占位 4 s），`fmin` 1 Hz、`fmax` 40 Hz。
- 五频段定义（**占位**，计划书未给具体范围，OI-03）：

| 频段 | 范围 (Hz) | 备注 |
| --- | --- | --- |
| delta | 1–4 | |
| theta | 4–8 | |
| alpha | 8–12 | R-PSD-01 的谱峰搜索窗 |
| beta | 12–30 | |
| gamma | 30–40 | **OI-03 已裁决（用户 2026-11-26）：gamma 定义为 30–40 Hz**。受 40 Hz 低通截断，报告必须注明截断，不得声称完整 gamma |

- 输出：PSD 矩阵、绝对功率（频段内 PSD 梯形积分，报告用 µV²）、相对功率、频段拓扑图。
- **通道对齐（用户 2026-11-28 真实 BDF/BrainVision 越界）**：S12 先固定 `picks = mne.pick_types(data.info, eeg=True, exclude="bads")`，PSD 计算必须显式传入该 picks；`ch_names`、频段功率、1/f 拟合、alpha 峰、拓扑图、报告逐通道表、S12 `metrics_after` 全部使用同一 picks，长度必须一致。若存在未插值或仍被标记的坏道，必须写入 `excluded_bads`（通道名列表）与 `n_excluded_bads`，reason 注明「N 个坏道未参与频谱」；不得用全部 EEG 通道名去索引排除坏道后的 PSD。无可用 picks 时按既有「无可用 EEG 通道」降级，不崩溃。
- **相对功率分母口径（阶段 2 实测确定）**：分母 = **五频段绝对功率之和**，不是 1–40 Hz 全积分。原因：频率栅格未必与频段边界对齐（如 Epochs 短窗导致 n_fft 受限、分辨率约 1 Hz），相邻频段掩码之间会留下未被任何频段覆盖的缝隙，用全积分作分母会使相对功率之和显著小于 1（实测约 0.81）。改用五频段之和后恒等于 1。
- **空 Epochs 健壮性**：分段后无保留 epoch 时，频谱步骤 `status=degraded`，M-PSD-01/02 标不可用，不得崩溃（阶段 2 半合成验证实测触发并修复）。
- **零功率/全平坦（审查 03 M4）**：五频段绝对功率之和 ≤ 0（或 PSD 无正值）时，相对功率数学上未定义，**不得用 0.0 填充**；逐通道 `band_power_relative` 标为 `None`/不可用，S12 `status=degraded`，reason 注明「五频段总功率为 0，相对功率不可用」。报告频段表显示「不可用」，不得显示 `0.00%`。
- 谱参数化：**改用 `fooof==1.1.1`（稳定版），不再用 specparam**（OI-08 已裁决，用户 2026-11-26）。
  - 裁决依据：PyPI 上 specparam 只有 2.0.0rc0–rc7 预发布版，无稳定版；fooof 1.1.1 是稳定版、纯 Python wheel、依赖仅 numpy + scipy>=0.19（已满足）。
  - **实测确认（2026-11-27 复算持久化）**：fooof 1.1.1 在 EEGLAB 前 30 s、跨通道平均 PSD 上跑通，`FOOOF.fit` 得 r²=0.9850、error=0.0668、exponent=1.651、检出 6 个峰。证据：`outputs/calibration_stage1.json#fooof_example`。2026-11-26 曾记录 r²=0.9842 / error=0.0682 / exponent=1.656，该组数值未持久化且当前代码无法精确复算，**已由持久化值取代**。
  - **已知局限（实测）**：fooof 导入时打印弃用声明——「被 specparam 取代，1.1 功能完整但不再更新」。即所选稳定版是**冻结版本**。适配器封装正是为隔离此风险：将来换后端只改适配器。
  - **必须用适配器封装**：`src/analysis/spectral_param.py` 对外暴露与后端无关的接口，内部调用 fooof。更换后端只改适配器，不影响 FR-04 与指标计算。
  - 实现前必须在已安装版本上跑通小例子确认 API，不凭记忆写。
- 拓扑图需电极位置；缺失 → 降级为不可用并说明，功率表仍输出。
- **已分段输入的截断状态（审查 01 L10）**：`meta.is_epoched=true` 的输入未由本工具滤波，**不得用 config 的 h_freq 推断截断**；`truncated_bands=None`、`truncation_status="unknown"`，reason 与报告注明「输入已分段，未由本工具滤波，截断状态未知」。由本工具从 Raw 分段得到的 Epochs（`meta.is_epoched=false`）仍按 config 低通判断截断。
- 指标：`M-PSD-01` 1/f 拟合优度、`M-PSD-02` 谱峰是否清晰。
- **S12 步骤记录数值（审查 02 批次 3 打底）**：`metrics_after` 必须写入 `band_power_absolute_uv2`（五频段逐通道，µV²）、`band_power_relative`（五频段逐通道；零功率通道写 `None`）、`aperiodic_fit`（逐通道 r² / exponent / error / peaks）、`alpha_peaks`、`bands`，使报告数值可从步骤记录复核；不可用时写空结构或显式 `None`，不得用 0 填充相对功率。
- 频段定义必须写入报告（FR-04 验收硬要求）。

---

## 5. ERP 分析（FR-05）

- **无可用 EEG 通道（审查 03 S1）**：ERP 分半信度/SME 在排除坏道后无 EEG 通道时返回 `None`，不调用 `get_data(picks="eeg")` 崩溃；结果按不可用降级。
- 按条件平均：`erp.event_id` 映射事件类型到条件；未映射的事件不参与平均并记录。
- **空条件（用户 2026-11-28 实测）**：`len(epochs[cond]) == 0` 时不得调用 `average()`；该条件在 `per_condition` 写 `n_trials=0`、`M-ERP-01/02=None`、`peaks=[]`，并在 S13 记录 `empty_conditions`；其他条件正常计算，整体 `status="degraded"`。报告 ERP 图跳过空条件。
- 基线校正：`erp.baseline`（占位 [-0.2, 0.0] s）。**基线来源由 pipeline 显式传递（审查 02 M5）**：
  - **Raw 输入**：S11 已按 `preprocess.epoch.baseline` 施加，S11 记录 `baseline_source="tool_applied"`、`baseline_applied_by_tool=true` 与实际窗口；S13 接收该上下文，写同样来源并注明「S11 已施加，未重复施加」。
  - **已分段输入且无基线标记**：S13 按配置施加，写 `baseline_source="tool_applied"`、`baseline_applied_by_tool=true`。
  - **已分段输入且自带基线标记**：不重复施加，写 `baseline_source="input"`。
  - **基线窗超出数据时间范围**：不施加、不崩溃，写 `baseline_source="unavailable"` 且状态降级。
  - 禁止仅凭 `Epochs.baseline` 非空判定为 `input`；步骤记录与报告均须注明来源与窗口。
- 峰值与潜伏期：在 `erp.peak_search_window`（占位 [0.05, 0.6] s）内搜索；成分名与搜索窗须按数据集校准，窗内无极值则记为不可用。
- 最小 trial 数 `erp.min_trials`（占位 30，来自计划书 R-ERP-01）→ 低于则拒绝解读。
- 指标：`M-ERP-01` 奇偶 trial 分半信度、`M-ERP-02` 标准化测量误差 SME。**聚合口径（审查 02 M3）**：顶层 `M-ERP-01/02` 为跨条件均值，质量表必须标注「跨条件均值」；单条件值写入 `per_condition.<cond>.M-ERP-01/02`，规则只使用单条件值。
- **事件语义（审查 02 M6）**：S13 结果与记录须包含 `event_semantics`（`kind`、`stimulus_locked`、逐条件说明与 `note`）。至少识别：PhysioNet EEGMMIDB 的 T0/T1/T2 为运动想象指令、非刺激锁定；EEGLAB `rt` 为反应时事件（反应锁定、非刺激锁定）、`square` 为视觉刺激事件；未识别时如实标注未知，报告第 5 节展示该说明，不做因果或认知表述。
- **S13 步骤记录数值（审查 02 批次 3 打底）**：`metrics_after` 必须写入顶层跨条件均值、`per_condition.<cond>`（`M-ERP-01/02`、`n_trials`、`meets_min_trials`、`peaks` 含通道/幅度/潜伏期/极性）、`peak_search_window`、`event_semantics`、`baseline_source`、`baseline_applied_by_tool`、`baseline_applied`。
- **M-ERP-01 口径（阶段 2 确定）**：奇数 trial 平均与偶数 trial 平均在搜索窗内逐通道 Pearson 相关后取均值；**不做 Spearman-Brown 校正**（规范允许但须写明，此处选择未校正）。trial 数 < 4 时不可用。
- **M-ERP-02 口径（阶段 2 确定）**：采用**平均波幅口径的解析 SME** = 单 trial 窗内平均波幅的样本标准差（ddof=1）/ sqrt(N)，逐通道后取均值，单位 µV。这是均值标准误的定义式，已用独立 numpy 复算比对验证（`test_fr05_sme_matches_standard_error_definition`）。**峰值口径 SME 需 bootstrap，本阶段不实现**，报告须注明口径为平均波幅。
- **峰值搜索口径**：在 `erp.peak_search_window` 内取**绝对值最大点**，记录幅度、潜伏期与极性。成分特异性搜索窗（如 P300、N170）待按数据集校准，当前为通用窗。
- 无事件 → 跳过并说明；运动想象事件非刺激锁定 → 报告注明事件语义，不做因果或认知表述（OI-06）。

---

## 6. 配置 schema（`config/default.yaml`）

顶层键：`meta`（config_version, seed）、`io`、`performance`（NFR-01 验收上限）、`healthcheck`、`preprocess`（drop_channels / notch / bandpass / bads / rereference / ica / epoch）、`spectrum`（bands, `spectral_param`）、`erp`、`metrics`（阈值表）、`interpret`、`dl`、`repro`。

约束：
- 代码中不得出现魔法数字；所有阈值从配置读取（P2）。
- 每个占位阈值在 YAML 中必须带 `# 占位，未校准` 注释，并在 03-validation.md 登记校准状态。
- 随机种子只在 `meta.seed` 定义一处，其他位置引用，不得各自写死。
- 配置加载失败或键缺失 → 明确报错，不使用隐式默认值兜底。

---

## 7. 实现索引（步骤 → 模块）

本索引只用于代码追溯，不复制计划书技术方案；模块与函数名以实际代码为准。

| 步骤 | 实现 | 规范 |
| --- | --- | --- |
| S01_read | `src/reading/loader.py::load` | §1 |
| S02_healthcheck | `src/healthcheck/checks.py::run` | §2 |
| S03_notch | `src/preprocess/filters.py::run_notch` | §3.1 |
| S04_bandpass | `src/preprocess/filters.py::run_bandpass` | §3.2 |
| S05_bads_detect | `src/preprocess/bads.py::run_detect` | §3.3 |
| S06_bads_interpolate | `src/preprocess/bads.py::run_interpolate` | §3.3 |
| S07_rereference | `src/preprocess/reference.py::run_rereference` | §3.4 |
| S08_ica_fit | `src/preprocess/ica/run.py::run_fit` | §3.5 |
| S09_ica_classify | `src/preprocess/ica/run.py::run_classify` | §3.5 |
| S10_ica_apply | `src/preprocess/ica/run.py::run_apply` | §3.5 |
| S11_epoch | `src/preprocess/epoch.py::run_epoch` | §3.6 |
| S12_spectrum | `src/analysis/spectrum.py::run` | §4 |
| S13_erp | `src/analysis/erp.py::run` | §5 |
| S14_metrics | `src/metrics/rating.py::run` | 03-validation.md §1 |
| S15_interpret | `src/interpret/engine.py::interpret`（`with_record=True`） | 04-interpretation.md |
| S16_report | `src/export/report.py::build_report` | 05-ui-report.md §2 |
| S17_repro | `src/export/repro.py::build_bundle` | 05-ui-report.md §3、02 §0 |

已分段输入的步骤链见 §3.8。

---

## 8. 阶段 1 默认参数校准依据（实测）

证据文件：`outputs/calibration_stage1.json`（由 `scripts/calibrate_defaults.py` 生成，可复现）。
运行环境：CPython 3.12.16 / mne 1.13.2 / numpy 2.5.5 / scipy 1.18.1，Windows，CPU。
运行方式：默认配置、无人工干预、单次完整流水线。

### 8.1 实测结果汇总（v2.0 口径，2026-11-27 复跑）

| 数据集 | 总耗时 | M-FIL-01 (dB) | M-FIL-02 | M-BAD-01 | M-ICA-01 | M-ICA-03 方差下降比 | M-ICA-04 EOG方差剔除 | M-ICA-05 保留率 | M-HC-01 插值口径 | epoch 保留 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| PhysioNet S001R01 | 7.14 s | 35.53 | 1.000 | 0.955 | 2 | 0.856 | 不可用（无 EOG） | 0.570 | 0.0312 | 0/1 = 0.00 |
| PhysioNet S001R04 | 16.83 s | 36.93 | 1.000 | 0.947 | 2 | 0.771 | 不可用（无 EOG） | 0.741 | 0.0156 | 26/30 = 0.867 |
| EEGLAB sample | 4.59 s | 32.19 | 1.000 | 无坏道 | 1 | 0.667 | 4.91e-13 V² | 0.886 | 0.0000 | 154/154 = 1.00 |

三者均 < NFR-01 占位上限 120 s（2026-11-27 复跑值；耗时随机器负载波动，指标确定不变）。M-FIL-02 达 1.000 说明 1–40 Hz 带通对通带内谱形几乎无失真。

**口径变更效果对比**：旧相关系数口径在 EEGLAB 上给出 **−0.0938**（误导为「不降反升」）；新方差下降比口径给出 **0.667**，与 FPz 方差实际降约 3 倍一致。PhysioNet 旧口径恒为 0.0（无信息量），新口径为 0.856 / 0.771，并强制附「前额方差下降不能区分眼电与脑活动」注明。

**坏道两口径实测差异（OI-25）**：S001R04 初筛 [AF7, Fp1] → 插值口径 [Fp1]；EEGLAB 初筛 [Fpz] → 插值口径 []。只有插值口径进入 M-HC-01 评级。

### 8.2 已校准参数

| 参数 | 原占位值 | 校准值 | 依据 |
| --- | --- | --- | --- |
| `preprocess.epoch.reject_peak_to_peak_uv` | 150 | **250（已校准：6 被试合并）** | 多被试合并校准：13 个文件（6 被试 × R01/R04 + EEGLAB）；其中 R01 无可用 epoch，有效样本为 6 个 R04 + EEGLAB 共 **328 epochs**；合并 p90 = **194.2 µV**，250 µV 合并保留率 **96.55%**、最差被试 **89.66%**。证据：`outputs/calibration_multisubject.json` |

**阶段 1 单记录历史观察（已由 6 被试合并校准取代，不再作为 250 µV 的依据）**：S001R04 的 per-epoch 最大峰峰值中位数 190.2 µV、p90 250.8 µV，150 µV 保留 3/29、250 µV 保留 26/29；该单记录 p90 偏高。证据：`outputs/calibration_stage1.json` 的 `datasets.physionet_S001R04.epoch_ptp_uv`。

**校准说明**：阈值依据实测分布的分位数确定，不是为了让保留率达标而反推。样本为 6 个被试的 12 个 PhysioNet 文件 + EEGLAB（共 13 文件）；R01 仅有 1 个起点事件、无可用 epoch，峰峰值有效样本为 6 个 R04 + EEGLAB（328 epochs）。人群与采集条件仍有限，泛化性未验证。

### 8.3 保留为占位的参数（未校准，附实测观察）

| 参数 | 当前值 | 实测观察 |
| --- | --- | --- |
| 带通 1–40 Hz、陷波 50 Hz | 计划书 5.3 原值 | M-FIL-01 32–37 dB、M-FIL-02 1.000，表现良好，暂不改 |
| `ica.n_components` 20 | 20 | 两数据集均拟合成功；PhysioNet 剔除 2 个、EEGLAB 剔除 1 个，均为 eye blink / muscle artifact |
| `dl.ic_threshold` 0.8 | 0.8 | 剔除成分概率 0.929–0.997，均远高于阈值；未观察到阈值敏感性，暂不改 |
| `healthcheck.noisy_z_threshold` 3.0 | 3.0 | 实测最大 z：3.58 / 3.72 / 3.97，均判为高噪声通道（前额为主），符合预期 |
| `dl.iclabel_min_channels` 16 | 16 | 未做阈值敏感性测试，保持占位 |
| epoch `tmin/tmax/baseline` | −0.2 / 0.8 / [−0.2, 0] | EEGLAB 保留率 100%；PhysioNet 事件非刺激锁定，窗口合理性待阶段 2 ERP 校准时一并确认 |

### 8.4 实测发现的口径问题（已登记 open-issues）

1. **S001R01 epoch 保留率 0.00**：该文件只有 1 个 T0 事件且位于记录起点，[−0.2, 0.8] s 窗口缺少事件前数据，被 MNE 判为 `NO_DATA`。流水线正常跑完并如实记录，不崩溃。属数据本身特性，非缺陷。
2. **体检坏道与滤波后坏道不一致**（OI-25 **已裁决**）：S001R04 初筛 [AF7, Fp1]，插值口径 [Fp1]；EEGLAB 初筛 [Fpz]，插值口径 []。裁决为**保留两口径并改名**：「原始数据初筛」（S02，不评级）与「用于插值的坏道」（S05，评级）。已落地。
3. **M-ICA-03 旧相关系数口径缺陷**（OI-23 **已裁决**）：无 EOG 时前额代理与目标同源使相关系数恒为 1；有 EOG 时因尺度无关出现负值 −0.0938。裁决为**改方差/功率口径**，已落地：M-ICA-03 方差下降比、M-ICA-04 被剔除的 EOG 相关方差、M-ICA-05 剩余方差保留率。
4. **无 EOG 时的强制注明**：PhysioNet 两个文件的步骤记录均带 `no_eog_limitation_note = "前额方差下降不能区分眼电与脑活动"`；EEGLAB 有真实 EOG，该字段为 None。已由测试断言。
5. **fooof 弃用声明**（OI-08）：所选 fooof 1.1.1 导入时声明「被 specparam 取代、功能完整但不再更新」。适配器已隔离此后端风险。specparam 当前仍安装在环境中但**未被使用**，是否移除待用户确认。

## 9. 变更记录

| 日期 | 版本 | 变更 | 原因 | 影响范围 |
| --- | --- | --- | --- | --- |
| 2026-11-26 | v1.0 | 从计划书 v0.2 第 5 节拆出；定义 StepRecord schema 与 17 步步骤链；补全五频段占位定义、陷波/带通顺序、各项降级策略与配置 schema | 阶段 0 规范定稿；填补计划书未给出的参数与顺序 | FR-01~05, FR-11；全部参数待校准 |
| 2026-11-26 | v1.1 | 新增 1.2 通道名规范化与电极位置、1.3 EOG 通道识别（原 1.2/1.3/1.4 顺延为 1.4/1.5/1.6）；元信息增加 `ch_name_mapping`、`eog_channels`，`montage_available` 改为规范化后判定 | 阶段 0 实测发现：PhysioNet 通道名带尾点且大小写不匹配标准 montage（去尾点后仍 28 个落空，大小写归一化后 64 全匹配）；EEGLAB 默认把 EOG1/EOG2 读为 eeg，需 `eog='auto'`。原假设「PhysioNet 无电极位置」错误 | FR-01、FR-03 插值、FR-04 拓扑图、FR-12 降级判据、M-ICA-03；登记 OI-20 / OI-21 |
| 2026-11-26 | v1.2 | 3.5 写入 OI-02 裁决（默认 ICLabel）与 3.5.1 实测 API 事实、3.5.2 剔除策略；新增第 8 节阶段 1 校准依据；`reject_peak_to_peak_uv` 由占位 150 改为已校准 250 | 用户裁决 OI-02；阶段 1 在三个真实数据文件上实测校准，证据见 outputs/calibration_stage1.json | FR-03、FR-07、M-ICA-03、M-EPO-01；新登记 OI-23 / OI-24 / OI-25 / OI-26 |
| 2026-11-26 | v2.0 | 落实用户 7 项裁决与计划书 v0.2 变更：①ICA 指标改 5 项方差/功率口径（M-ICA-03/04/05）；②新增 3.8 已分段输入只读取+体检+分析、不做预处理，阶段 2 频谱/ERP 须支持 Epochs；③坏道两口径改名「原始数据初筛」/「用于插值的坏道」，只有后者评级；④MNE 锁定 1.13.2，standard_1020 弃用暂不处理；⑤reject 250 标注「临时值：单记录校准，待扩样」；⑥gamma 定为 30–40 Hz；⑦谱参数化改用 fooof 1.1.1 稳定版并要求适配器封装 | 用户 2026-11-26 裁决 OI-23/24/25/26/03/08 及 reject 临时值；计划书 v0.2 第 6.1 节已改 ICA 指标并新增说明「specs/ 为现行权威版本」 | FR-02/03/04/07、M-HC-01、M-ICA-03/04/05、阶段 2 验收条件、依赖锁文件；**含破坏性编号与字段名变更** |
| 2026-11-26 | v2.1 | 第 8.1 节按新口径重跑并更新实测表（M-ICA-03 方差下降比 0.856/0.771/0.667，M-ICA-04 EEGLAB 4.91e-13 V²、PhysioNet 不可用）；8.4 改为裁决落地记录并新增 fooof 弃用声明事实；8.2 reject 250 标注临时值 | 代码与测试同步新口径后重跑校准，证据 outputs/calibration_stage1.json；全量 68 passed | 第 8 节实测数据；无新增需求变更 |
| 2026-11-26 | v2.2 | 第 4 节补相对功率分母口径（改为五频段之和，原因：频率栅格与频段边界不对齐产生缝隙，实测原口径和为 0.81）与空 Epochs 降级要求；第 5 节补 M-ERP-01 未做 Spearman-Brown 校正、M-ERP-02 采用平均波幅口径解析 SME（峰值口径需 bootstrap，本阶段不实现）、峰值取窗内绝对值最大点 | 阶段 2 实现中实测发现并确定口径；SME 与分半信度均有独立 numpy 复算比对测试 | FR-04、FR-05、M-PSD-*、M-ERP-01/02；报告须注明 SME 口径 |
| 2026-11-27 | v2.3 | 审查 01 M6：§4 fooof 示例值改为持久化复算值（r²=0.9850 / error=0.0668 / exponent=1.651，证据 `calibration_stage1.json#fooof_example`）；§8.1 耗时更新为 2026-11-27 复跑值；§8.2 reject 依据补 `epoch_ptp_uv` 逐分位数与保留计数指针 | 审查 01 M6 指出引用数值无持久化证据；`scripts/calibrate_defaults.py` 现输出 `epoch_ptp_uv` 与 `fooof_example` 并已重跑 | §4、§8.1、§8.2；其余指标数值未变，仅耗时与证据指针更新 |
| 2026-11-27 | v2.4 | 审查 01 M14：删除头部「所有数值均为占位」全称声明，改为「除注明已校准者外」；删除 reject 的「临时值 / 单记录校准」标签，统一为「已校准：6 被试」；§8.2 校准说明改为 6 被试样本并保留泛化性限制 | 与 S2 更正后的样本描述一致；逐项校准状态登记在 03-validation.md 第 3 节并由测试守卫 | 头部、3.6、8.2；无参数值变更 |
| 2026-11-27 | v2.5 | 审查 01 M8：§2 有效时长口径写明「滑窗内平坦通道占比 < `healthcheck.flat_majority_fraction`（占位 0.5）的时间累计」，0.5 移入 config | 审查 01 M8 指出 0.5 为硬编码魔法数字且规范口径与代码不一致 | §2、M-HC-04；口径参数变为可配置 |
| 2026-11-27 | v2.6 | 审查 01 M9：§3.3 明确 z 阈值统一来自 `healthcheck.noisy_z_threshold`，删除冗余 `preprocess.bads.z_threshold`；S05 参数记录 `z_threshold_source` | 审查 01 M9 指出该键是死参数，专家模式改它不生效且步骤记录与实际不符 | §3.3、config；新增专家模式阈值生效测试 |
| 2026-11-27 | v2.7 | 审查 01 M10：§5 写明已分段输入的基线规则——无基线标记按 config 施加并记 `baseline_source=config`；已有标记不重复施加；窗超出范围不施加并降级；Raw 由 S11 施加 | 审查 01 M10 指出已分段输入 ERP `baseline_applied=None` 却列基线窗 | §5；新增 3 项基线测试；S13 记录新增 baseline_source/applied_by_tool |
| 2026-11-27 | v2.8 | 审查 01 L7：补第 7 节「实现索引（步骤 → 模块）」；§8.1 标题日期更新为 2026-11-27 复跑 | 章节号缺 §7，且 M6 复跑后标题日期未同步 | 第 7 节新增、8.1 标题；内容无实质变更 |
| 2026-11-27 | v2.9 | 审查 01 L10：§4 写明已分段输入不套用 config 低通结论，`truncated_bands=None`、`truncation_status=unknown` 并注明「输入已分段，未由本工具滤波，截断状态未知」；Raw 分段来的 Epochs 仍按 config 判断 | 审查 01 L10 指出已分段输入实际未滤波却声称受 40 Hz 截断 | §4；新增 `test_fr04_epoched_input_truncation_unknown` |
| 2026-11-27 | v2.10 | 审查复核遗留 R1：§8.2 的 reject 250 依据改为 6 被试合并校准（13 文件；R01 无可用 epoch，有效样本 6 个 R04 + EEGLAB 共 328 epochs；合并 p90 194.2 µV；250 µV 保留 96.55% / 最差 89.66%；证据 `outputs/calibration_multisubject.json`）；S001R04 数值降级为「阶段 1 单记录历史观察」；§3.6 引用同步为「6 被试合并」；README 首段改「不用于临床判断」 | 原 §8.2 仍以单记录数值支撑已标注 6 被试的阈值，口径混写 | §3.6、§8.2、README；**阈值取值 250 未变，无代码/配置/产物变更** |
| 2026-11-27 | v2.11 | 审查 02 批次 2（M12/M5/M3/M6）：§2 写明已分段输入 M-HC-04 取总数据时长并进入 S02 记录与评级；§3.6 S11 显式记录 baseline_source=tool_applied 与窗口；§5 基线来源改为 tool_applied/input/unavailable 并由 pipeline 传递，M-ERP 顶层为跨条件均值、单条件写 per_condition，新增事件语义与 S13/S12 记录数值字段 | 审查 02 M12 摘要与指标矛盾、M5 Raw 基线误标、M3 指标口径混写、M6 低信度肯定句与事件语义缺失 | §2、§3.6、§4、§5；无阈值变更 |
| 2026-11-27 | v2.12 | 审查 02 批次 3 M13：§0 增补 S15–S17 导出步骤记录定义（生成位置、内容、挂载方式）；manifest 写 S01–S16，S17 随返回值提供以规避自引用；§7 实现索引补 S15–S17 | 规范 17 步链此前只有 S01–S14 实际记录，审计缺口 | §0、§7；无阈值/代码行为变更（记录新增） |
| 2026-11-27 | v2.13 | 审查 02 批次 4 M11：新增 §3.9 参数校验表（S03–S13 全部专家参数、ParamError/中文消息/不静默）；明确 ICA n_components 超可用通道时显式降级记录 | 专家模式非法参数曾抛未处理 ValueError/AssertionError；UI 显示 traceback | §3.9；无阈值变更 |
| 2026-11-27 | v2.14 | 审查 02 批次 4 M10：S06 补 `preprocess.bads.interpolate_method`（spline/MNE，默认 spline）与非法值校验；§3.9 表同步 | 专家模式缺插值方法控件；config 与步骤参数未含方法 | §3.3/3.9、config、UI；默认值 spline，现有结果不变 |
| 2026-11-27 | v2.15 | 审查 02 批次 5（L3）：头部版本号由 v2.13 同步到当前变更记录版本 v2.15（v2.14 内容变更见上一条） | 文档状态漂移清理；无规范内容变更 | 仅头部版本号；无阈值/代码变更 |
| 2026-11-27 | v2.16 | 审查 02 复核 M2/M12：§0 增加 StepRecord 深拷贝快照约束（切断与 analysis 的共享引用）；§2 登记已分段 M-HC-04 报告注记的回归测试名 | 复核发现原地篡改 analysis 会同步改写来源记录，交叉校验失效；规范注记未落地且无测试 | §0、§2；**无阈值/算法变更** |
| 2026-11-27 | v2.17 | 阶段 4：§6 顶层配置补 `performance.max_runtime_s`（NFR-01 验收上限，实测约 13.3 s（两轮 13.33 / 13.81 s），上限 120 s） | 性能阈值从测试硬编码移入配置，避免魔法数字 | §6、config；无算法/阈值取值变更 |
| 2026-11-29 | v2.24 | §1.6 新增用户剔除无用电极：`preprocess.drop_channels`、Raw/Epochs 读取后剔除、缺失项安全忽略、少于 2 个 EEG 报 `ParamError`、S01/报告/复现包记录；§6 配置 schema 同步 | 用户要求在专家模式剔除无用电极并贯通全流水线与复现包 | §1.6、§6、config；**默认空列表行为不变，250 µV/算法/历史数值未改** |
| 2026-11-28 | v2.18 | 审查 03 批次 1（M4/S1）：§4 明确零功率/全平坦时相对功率标不可用、S12 degraded、报告显示「不可用」；§0 明确报告生成异常统一转 `ReportError` | 审查 03 S1/M4 实测：平坦/全坏/全拒时解读引用不存在频段路径，报告与 UI 崩溃；零功率被静默填 0.0% | §0、§4；**无阈值/算法变更** |
| 2026-11-28 | v2.19 | 审查 03 S1 单通道全平坦补丁：§5 明确无可用 EEG 通道时 ERP 分半信度/SME 返回 None，不崩溃 | 单通道全平坦输入在 `get_data(picks="eeg")` 抛 ValueError，阻断报告 | §5；无阈值/算法变更 |
| 2026-11-28 | v2.20 | §3.6 新增同采样点重复事件规则：默认 `event_repeated="drop"`，保留首个、丢弃后续；`n_repeated_events`/`n_repeated_event_samples`/`repeated_event_labels` 检测字段，drop 时写 `n_repeated_events_dropped` 并在 S11 reason/status 显式说明；merge/error 行为与空 event_id 安全过滤；§3.9 补齐合法值校验 | 用户真实上传数据时 MNE 抛 `Event time samples were not unique`，阻断分段；不得静默丢弃或把原生异常抛给界面 | §3.6、§3.9、config、UI 专家控件、S11 记录与报告标签；**不修改 250 µV 校准值或历史验证数值** |
| 2026-11-28 | v2.21 | §3.6/§5 新增空 Epochs 与单条件空规则：整体为空时 S11 degraded、M-EPO-01=0.0、完整 M-EPO-02、拒绝原因图与中文建议；单条件为空时 S11 标 empty_conditions、S13/报告跳过 average 并写 n_trials=0 | 用户外部 Practice 数据中的 `empty`/`[]` 条件在起点被 NO_DATA 丢弃，S13 对空条件调用 `subset.average()` 崩溃；S11 本身仍有 196–200 个 epoch | §3.6、§5；**不修改 250 µV 或历史验证数值** |
| 2026-11-28 | v2.22 | §1.1 扩展 EDF/BDF/SET/BrainVision/FIF/GDF/CNT；补 BDF Status/STIM 事件回退、BrainVision .eeg 自动切换/缺伴随文件提示、多主文件优先级与 manifest 多伴随文件规则 | 用户要求支持常见脑电格式并避免事件静默丢失 | §1.1、S01 读取层、UI 上传与复现包；**不修改算法与阈值** |
| 2026-11-28 | v2.23 | 新增 §0.1 通道索引契约；§4 明确 S12 PSD/names/频段/1/f/拓扑/报告统一使用 `pick_types(..., exclude="bads")` 的同一 picks，残留坏道写入 `excluded_bads`/`n_excluded_bads`；前后对比按公共通道名对齐 | 用户真实 BrainVision/BDF 触发 `index 63/62 out of bounds`；复现为 S12 `compute_psd(picks="eeg")` 默认排除坏道、`eeg_names` 仍含坏道，`psd_eeg[index]` 越界 | §0.1、§4、S12 记录、报告/UI 通道表、对比图；**不修改 250 µV、指标算法或历史验证数值** |