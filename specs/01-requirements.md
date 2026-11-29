# 01 需求规格（FR / NFR）

版本 v2.18 ｜ 日期 2026-11-29 ｜ 来源：计划书 v0.2 第 4 节 ｜ 状态：已定稿，含待决冲突标注

编号与优先级沿用计划书，不擅自改动。每条需求补充：输入、输出、边界情况、测试名、模块、阶段。
标注含义：**占位** = 初始值待校准；**未验证** = 尚未实际运行验证；**待决** = 与计划书存在冲突，见 `specs/open-issues.md`，需用户裁决后才改规范。

测试命名约定：`tests/test_<编号小写>_<主题>.py::test_<编号小写>_<场景>`。全部测试名登记在 `specs/traceability.md`，矩阵不得留空行；状态为「未实现」的需求，其测试名为计划项。

---

## 1. 功能需求

### FR-01 读取 EDF、BDF、SET、BrainVision、FIF、GDF、CNT 文件（含 Neuracle 双 BDF）

- **优先级**：P0 ｜ **阶段**：1 ｜ **模块**：`src/reading/` ｜ **规范细化**：02-pipeline.md 第 1 节
- **验收标准（原文）**：PhysioNet EDF 和 EEGLAB 示例 SET 均可读取；不支持的格式给出明确提示。**v1.0 前扩展为**：EDF/BDF/SET/BrainVision/FIF/GDF/CNT 均可读取，继续使用统一 Raw/Epochs 结构与 S01 记录。
- **输入**：本地文件路径或上传字节流；扩展名 `.edf`、`.bdf`、`.set`（需同名 `.fdt`）、BrainVision `.vhdr`（需 `.eeg`，`.vmrk` 可选）、`.fif`（连续或已分段）、`.gdf`、`.cnt`。`.eeg` 为 BrainVision 数据文件，可自动切换同目录 `.vhdr`，单独无头文件时拒绝。Neuracle/博睿康 BDF 支持 `data.bdf` 波形主文件 + `evt.bdf`（或 `*evt*.bdf` / `*event*.bdf`）事件伴随文件联合导入。
- **输出**：统一的数据对象（MNE `Raw` 或 `Epochs`）+ 读取元信息（格式、通道数、采样率、时长、是否已分段、事件数、电极位置是否可用）。
- **边界情况**：
  - 不支持的扩展名（如 `.txt` / `.bmp`）→ 明确提示支持的格式，不抛未处理异常。
  - `.set` 缺少 `.fdt`、`.vhdr` 缺少 `.eeg`、孤立 `.fdt`/`.vmrk`/`.eeg` → 提示缺失或补传的伴随文件。
  - BDF annotation 未解析出事件 → 检查 `Status`/`STIM` 刺激通道并用 `mne.find_events` 转为统一事件；不得静默丢失。
  - **Neuracle 双 BDF**：同时选中 `data.bdf` + `evt.bdf` 时，`evt.bdf` 只作为事件伴随文件，不参与主文件计数；主 BDF 无有效事件时读取 `mne.read_annotations(evt.bdf)` 并按 `meas_date` 校准相对起始时间后合并；若主 BDF 已有有效事件且未显式指定事件文件，不做自动合并。S01 必须记录事件文件名、事件条数与时间偏移。
  - **单独上传 `evt.bdf`** → 可读中文 `InputError`：「检测到事件文件 evt.bdf，请同时选中对应的脑电数据文件（如 data.bdf）一起上传」；不得把它当主数据读取。
  - **用户剔除电极**（`preprocess.drop_channels`，默认空）→ 读取后、S02 前剔除 Raw/Epochs 指定通道；缺失名称安全忽略并记录；剔除后 EEG < 2 抛中文 `ParamError`；S01/报告/复现包保留请求、实际、忽略项；空列表与既有行为完全一致（见 02-pipeline §1.6）。
  - `.fif` 自动区分 Raw 与 Epochs；`.gdf`/`.cnt` 读取异常统一为中文 `InputError`。
  - 多个主文件同时上传 → 中文冲突提示，不猜测分析哪个。
  - EDF 含 annotation 通道 → 转为事件，不混入 EEG 通道。
  - SET 已是分段数据 → 标记 `is_epoched=True`，供 FR-03 跳过分段。
  - 电极位置缺失 → **先按 02-pipeline.md 1.2 做通道名规范化**（去尾点 + 大小写不敏感匹配 standard_1020）；规范化后仍缺失才标 `montage_available=False`，供 FR-03 / FR-04 / FR-12 降级。
  - 通道名带尾点或大小写不一致（PhysioNet 实测 `Fc5.`、`C3..`）→ 规范化并记录映射，不静默丢弃通道。
  - SET 的 EOG 通道默认被读为 `eeg`（实测 EOG1/EOG2）→ 必须显式识别（`eog='auto'`），否则 M-ICA-03 误走代理路径。
  - 文件损坏 / 截断 → 归 FR-11 处理。
- **测试名**：
  - `tests/test_fr01_io.py::test_fr01_read_physionet_edf`
  - `tests/test_fr01_io.py::test_fr01_read_eeglab_set`
  - `tests/test_fr01_io.py::test_fr01_unsupported_format_message`
  - `tests/test_fr01_io.py::test_fr01_set_missing_fdt_message`
  - `tests/test_fr01_io.py::test_fr01_epoched_set_flag`
  - `tests/test_fr01_io.py::test_fr01_channel_name_normalization`
  - `tests/test_fr01_io.py::test_fr01_montage_after_normalization`
  - `tests/test_fr01_io.py::test_fr01_eog_channels_identified`
  - `tests/test_fr01_io.py::test_fr01_edf_with_only_bad_acq_skip_annotation_reads_as_no_events`
  - `tests/test_fr01_reading.py::test_fr01_extended_formats_full_flow`（BDF/BrainVision/FIF Raw/FIF Epochs 参数化）
  - `tests/test_fr01_reading.py::test_fr01_nonterminal_eog_full_flow`
  - `tests/test_fr01_reading.py::test_fr01_brainvision_eeg_auto_switch`
  - `tests/test_fr01_reading.py::test_fr01_bdf_status_channel_events`
  - `tests/test_fr01_reading.py::test_fr01_neuracle_bdf_pair_upload_and_merge`
  - `tests/test_fr01_reading.py::test_fr01_neuracle_bdf_event_time_alignment`
  - `tests/test_fr01_reading.py::test_fr01_neuracle_bdf_full_flow_report_bundle`
  - `tests/test_fr01_reading.py::test_fr01_drop_channels_applied_missing_and_report`
  - `tests/test_fr01_reading.py::test_fr01_drop_channels_too_few_raises`
  - `tests/test_fr01_reading.py::test_fr01_drop_channels_empty_is_noop`
  - `tests/test_fr01_reading.py::test_fr01_drop_channels_missing_is_ignored`
  - `tests/test_fr01_reading.py::test_fr01_brainvision_companions_in_manifest`
  - `tests/test_fr01_reading.py::test_fr01_corrupt_bdf_readable_error`
  - `tests/test_fr01_reading.py::test_fr01_gdf_cnt_dispatch_pipeline`（GDF/CNT 读取分发与接线）
  - `tests/test_fr01_reading.py::test_fr01_streamlit_brainvision_multiupload`
  - `tests/test_data_availability.py::test_fr01_dataset_available_and_readable`
  - `tests/test_data_availability.py::test_fr01_fetch_script_verify_only_does_not_write_manifest`
- **状态**：**已验证**（2026-11-29，FR-01 文件测试 28 项 + 数据可用性 5 项通过；含 BDF/BrainVision/FIF 全流程、非末尾 EOG 64 通道全流程、BDF Status 事件回退、Neuracle 双 BDF 事件合并/时间校准、drop_channels 剔除/忽略/不足/默认空列表、伴随文件 manifest 与 GDF/CNT 分发接线）。数据源可达性见 `scripts/fetch_test_data.py`；`--verify-only` 为严格只读。

### FR-02 数据体检

- **优先级**：P0 ｜ **阶段**：1 ｜ **模块**：`src/healthcheck/` ｜ **规范细化**：02-pipeline.md 第 2 节、03-validation.md 第 1.1 节
- **验收标准（原文）**：上传后显示体检摘要，字段齐全。需求列明字段：通道数、采样率、时长、事件数、平坦或高噪声通道。
- **输入**：FR-01 输出的数据对象 + `config.healthcheck` 阈值。
- **输出**：体检摘要字典，必含字段：`n_channels`、`sfreq`、`duration_s`、`n_events`、`event_types`、`raw_screen_flat_channels`、`raw_screen_noisy_channels`（方差 z 分数）、`raw_screen_channels`、`effective_duration_s`、`montage_available`、`is_epoched`、`eog_channels`。
- **口径（OI-25 已裁决）**：体检产出叫「**原始数据初筛**」，**不进入评级**；进入评级的是 S05 滤波后的「用于插值的坏道」（`bads_for_interpolation`），M-HC-01 在 S05 取值。
- **边界情况**：
  - 0 通道或 0 采样率 → 拒绝并提示，不进入流水线。
  - 全平坦数据 → `bad_channel_ratio=1.0`，后续步骤降级并说明。
  - 无事件 → `n_events=0`，FR-05 置灰。
  - 通道数 < 4 → 标记「通道过少」，影响 ICA 与拓扑图。
  - 体检**只报告不修改数据**（坏道判定与插值在 FR-03，共用同一阈值函数，见 OI-05）。
- **测试名**：
  - `tests/test_fr02_healthcheck.py::test_fr02_healthcheck_fields_complete`
  - `tests/test_fr02_healthcheck.py::test_fr02_detect_flat_channel`
  - `tests/test_fr02_healthcheck.py::test_fr02_detect_noisy_channel`
  - `tests/test_fr02_healthcheck.py::test_fr02_no_events_summary`
  - `tests/test_fr02_healthcheck.py::test_fr02_mhc03_unavailable_when_fewer_than_three_channels`（1/2 通道参数化）
  - `tests/test_fr02_healthcheck.py::test_fr02_mhc03_unavailable_when_variances_equal`
  - `tests/test_fr02_healthcheck.py::test_fr02_epoched_summary_uncomputed_fields_none`
  - `tests/test_fr02_healthcheck.py::test_fr02_epoched_m_hc_04_matches_summary`
  - `tests/test_fr02_healthcheck.py::test_fr02_effective_duration_uses_configured_flat_fraction`
- **状态**：**已验证**（2026-11-27，14 项通过）。M-HC-03 在通道数 < 3 或方差全相等时返回 None 并标 unavailable；已分段输入 M-HC-04 写入 S02 记录。

### FR-03 预处理

- **优先级**：P0 ｜ **阶段**：1 ｜ **模块**：`src/preprocess/` ｜ **规范细化**：02-pipeline.md 第 3 节
- **验收标准（原文）**：默认配置下无需人工干预即可跑完；每步参数可在专家模式修改。子步骤：滤波与工频陷波、坏道检测与插值、重参考、ICA 去伪迹、分段。
- **输入**：原始数据对象 + 体检摘要 + `config.preprocess`。
- **输出**：处理后数据对象 + 每步一条「步骤记录」（schema 见 02-pipeline.md 第 0 节）。
- **边界情况**：
  - 无事件 → 跳过分段，`status=skipped` 并写明原因。
  - 同采样点重复事件 → 默认 `event_repeated="drop"`，保留首个、丢弃后续；S11 必须写 `n_repeated_events_dropped`、涉及标签与中文原因，`status=degraded`，不得静默丢弃。非法策略值抛 `ParamError`（02-pipeline §3.6）。
  - 全部 epoch 被拒绝 → S11 `status=degraded`、`M-EPO-01=0.0`、完整 `M-EPO-02` 与非空拒绝原因图；S13 不得调用空 Epochs 的 `average()`（02-pipeline §3.6/§5）。
  - 单条件无保留 epoch → S11 写 `empty_conditions`，S13 跳过该条件平均/绘图并写 `n_trials=0`，其他条件继续。
  - SET 已分段 → **整个预处理链 S03~S11 不执行**（OI-24 已裁决，用户 2026-11-26；见 02-pipeline.md 3.8）。只做读取、体检与分析；报告注明无法评价其预处理质量。阶段 2 的频谱与 ERP **须支持 Epochs 输入**。
  - 电极位置缺失 → 坏道插值降级为「不插值，仅标记」，ICA 成分分类走规则法（FR-12）。
  - 通道数不足以支撑 ICA → 跳过 ICA 并说明。
  - 陷波频率 ≥ Nyquist → 自动禁用该陷波并说明（见 OI-01 关于 50 Hz 与 1–40 Hz 带通的顺序冲突）。
  - 专家模式参数非法（如 l_freq ≥ h_freq）→ 校验失败并给可读提示，不静默纠正。
- **测试名**：
  - `tests/test_fr03_preprocess.py::test_fr03_default_pipeline_runs_unattended`
  - `tests/test_fr03_preprocess.py::test_fr03_filter_and_notch`
  - `tests/test_fr03_preprocess.py::test_fr03_bad_channel_interpolate`
  - `tests/test_fr03_preprocess.py::test_fr03_rereference_average`
  - `tests/test_fr03_preprocess.py::test_fr03_ica_artifact_removal`
  - `tests/test_fr03_preprocess.py::test_fr03_epoching`
  - `tests/test_fr03_preprocess.py::test_fr03_duplicate_event_samples_policy`（drop/merge 参数化）
  - `tests/test_fr03_preprocess.py::test_fr03_invalid_event_repeated_policy`
  - `tests/test_fr03_preprocess.py::test_fr03_all_epochs_rejected_s11_degraded_figure`
  - `tests/test_fr03_preprocess.py::test_fr03_single_empty_condition_erp_skips_average`
  - `tests/test_fr03_preprocess.py::test_fr03_expert_mode_param_override`
  - `tests/test_fr03_preprocess.py::test_fr03_skip_epoch_when_no_events`
  - `tests/test_fr03_preprocess.py::test_fr03_skip_epoch_when_already_epoched`
  - `tests/test_fr03_preprocess.py::test_fr03_invalid_param_rejected`
  - `tests/test_fr03_preprocess.py::test_fr03_all_channels_bad_degrades_without_crash`
  - `tests/test_fr03_preprocess.py::test_fr03_single_flat_channel_degrades_without_crash`
  - `tests/test_fr03_preprocess.py::test_fr03_independent_noise_all_low_correlation_degrades`
  - `tests/test_fr03_preprocess.py::test_fr03_real_epoched_set_analysis_still_runs`
  - `tests/test_fr03_preprocess.py::test_fr03_expert_mode_z_threshold_effective`
  - `tests/test_fr03_preprocess.py::test_fr03_invalid_ica_components`
  - `tests/test_fr03_preprocess.py::test_fr03_invalid_epoch_window_and_reject`
  - `tests/test_fr03_preprocess.py::test_fr03_invalid_ic_threshold`
  - `tests/test_fr03_preprocess.py::test_fr03_invalid_other_step_params`
- **状态**：**已验证**（2026-11-28，45 项通过；含全通道判坏降级、已分段输入路径、4 组非法参数 ParamError、同采样点重复事件 drop/merge 与空 Epochs/空条件降级）。ICA 成分分类默认 **ICLabel**，电极位置缺失或通道太少退回规则法（OI-02 已裁决，用户 2026-11-26）；ICLabel 默认路径在阶段 1 落地，FR-12 的并列对比留阶段 5。

### FR-04 频谱分析

- **优先级**：P0 ｜ **阶段**：2 ｜ **模块**：`src/analysis/spectrum.py` ｜ **规范细化**：02-pipeline.md 第 4 节
- **验收标准（原文）**：输出图表和数值表，频段定义写入报告。需求列明：PSD、五个频段功率、频段拓扑图。
- **输入**：预处理后数据 + `config.spectrum`（频段定义、Welch 参数、谱参数化设置）。
- **输出**：PSD（通道 × 频率）、五频段绝对/相对功率表、频段拓扑图、1/f 拟合结果与拟合优度、谱峰清单；对应步骤记录。
- **边界情况**：
  - 电极位置缺失 → 拓扑图降级为「不可用」并说明，功率表仍输出。
  - **残留坏道（用户 2026-11-28 实测越界）**：PSD 排除坏道后，`ch_names`、频段功率、1/f 拟合、拓扑图与报告逐通道表必须使用同一可用通道清单；S12 写 `excluded_bads`/`n_excluded_bads`，不得用全部 EEG 通道名索引少一行的 PSD。无可用通道时按既有降级返回，不崩溃。
  - 频段上限超过低通截止 → 该频段标注「受滤波截断」，不报告虚假功率（见 OI-03：gamma 与 40 Hz 低通）。
  - 已分段输入未由本工具滤波 → 不套用 config 低通结论，标「截断状态未知」（审查 01 L10）。
  - 数据过短导致 Welch 窗不足 → 降级窗长并记录。
  - 1/f 拟合不收敛 → 拟合优度记为不可用，R-PSD-01 拒绝触发。
  - 五频段总功率 ≤ 0 / PSD 无正值 → 相对功率标 `None`/不可用，S12 degraded，报告显示「不可用」（审查 03 M4）。
- **测试名**：
  - `tests/test_fr04_spectrum.py::test_fr04_psd_shape_and_values`
  - `tests/test_fr04_spectrum.py::test_fr04_five_band_power_table`
  - `tests/test_fr04_spectrum.py::test_fr04_band_topomap`
  - `tests/test_fr04_spectrum.py::test_fr04_band_definitions_in_report`
  - `tests/test_fr04_spectrum.py::test_fr04_topomap_unavailable_without_montage`
  - `tests/test_fr04_spectrum.py::test_fr04_gamma_truncation_flagged`
  - `tests/test_fr04_spectrum.py::test_fr04_supports_epochs_input`
  - `tests/test_fr04_spectrum.py::test_fr04_aperiodic_fit_uses_adapter_backend`
  - `tests/test_fr04_spectrum.py::test_fr04_epoched_input_truncation_unknown`
  - `tests/test_fr04_spectrum.py::test_fr04_s12_record_contains_report_sources`
  - `tests/test_fr04_spectral_param.py::test_fr04_spectral_param_backend_is_fooof`
  - `tests/test_fr04_spectral_param.py::test_fr04_spectral_param_adapter_fits_real_psd`
  - `tests/test_fr04_spectral_param.py::test_fr04_spectral_param_adapter_reports_unavailable_on_flat_spectrum`
  - `tests/test_fr04_spectral_param.py::test_fr04_spectral_param_adapter_rejects_empty_input`
- `tests/test_fr04_spectrum.py::test_fr04_zero_total_relative_unavailable`
- `tests/test_fr04_spectrum.py::test_fr04_remaining_bad_channel_psd_alignment`
- **状态**：**已验证**（2026-11-28，频谱 12 项 + 适配器 4 项通过；S12 记录承载报告数值；零总功率相对功率为不可用；残留坏道时 PSD/通道名/拟合/拓扑同源不越界）。**频段定义已裁决**（OI-03，用户 2026-11-26）：delta 1–4 / theta 4–8 / alpha 8–12 / beta 12–30 / **gamma 30–40**，gamma 受低通截断须注明。谱参数化改用 **fooof 1.1.1 稳定版 + 适配器封装**（OI-08 已裁决）。**支持 Raw 与 Epochs 两种输入**（OI-24）。

### FR-05 ERP 分析

- **优先级**：P1（原文）｜ **阶段**：2 ｜ **模块**：`src/analysis/erp.py` ｜ **规范细化**：02-pipeline.md 第 5 节
- **验收标准（原文）**：有事件时输出；无事件时该步骤置灰并说明原因。需求列明：按条件平均、基线校正、峰值与潜伏期。
- **输入**：分段后数据 + 事件条件映射 + `config.erp`（基线窗口、最小 trial 数、峰值搜索窗）。
- **输出**：各条件平均波形、基线来源（`tool_applied` / `input` / `unavailable`）与窗口、峰值幅度与潜伏期、单条件 `per_condition.<cond>.M-ERP-01/02`、顶层跨条件均值、事件语义 `event_semantics`；对应步骤记录。
- **边界情况**：
  - 无事件 → `status=skipped`，界面置灰，报告 ERP 章节写「无事件标记，未执行」。
  - 某条件 trial 数 < `min_trials`（占位 30）→ 该条件拒绝解读（R-ERP-01）。
  - 某条件 `per_condition.<cond>.M-ERP-02 > 2.0` 或 `M-ERP-01` 落红档（<0.40）→ 该条件拒绝肯定性峰值句（R-ERP-02 / R-ERP-05），即使跨条件均值未红档。
  - 全部条件 trial 不足 → ERP 数值仍输出但整体标注「数据不足，不予解读」。
  - 峰值搜索窗内无极值 → 峰值记为不可用，不强行取值。
  - 运动想象 / 反应时等事件非刺激锁定 → 报告注明事件语义，不做 ERP 因果表述（见 OI-06）。
- **测试名**：
  - `tests/test_fr05_erp.py::test_fr05_condition_average_and_baseline`
  - `tests/test_fr05_erp.py::test_fr05_peak_and_latency`
  - `tests/test_fr05_erp.py::test_fr05_disabled_when_no_events`
  - `tests/test_fr05_erp.py::test_fr05_refuse_when_trials_below_min`
  - `tests/test_fr05_erp.py::test_fr05_sme_matches_standard_error_definition`
  - `tests/test_fr05_erp.py::test_fr05_split_half_needs_four_trials`
  - `tests/test_fr05_erp.py::test_fr05_split_half_is_uncentered_correlation`
  - `tests/test_fr05_erp.py::test_fr05_metrics_present`
  - `tests/test_fr05_erp.py::test_fr05_epoched_input_baseline_applied_from_config`
  - `tests/test_fr05_erp.py::test_fr05_baseline_outside_epochs_not_applied`
  - `tests/test_fr05_erp.py::test_fr05_raw_baseline_source_is_tool_applied`
  - `tests/test_fr05_erp.py::test_fr05_per_condition_metrics_and_mean`
  - `tests/test_fr05_erp.py::test_fr05_event_semantics`
- **状态**：**已验证**（2026-11-27，13 项通过）。P1 功能被 P0 的 FR-08 报告依赖，见 OI-04。

### FR-06 透明度开关

- **优先级**：P0 ｜ **阶段**：3 ｜ **模块**：`src/ui/` ｜ **规范细化**：05-ui-report.md 第 1 节
- **验收标准（原文）**：关闭时界面不渲染对应内容；开启时每步有前后对比图，日志含步骤名、参数、理由。两个开关：「显示每一步结果」「显示执行步骤」；初学者与专家两档。
- **输入**：步骤记录列表 + 用户开关状态 + 档位。
- **输出**：界面渲染决策 + 执行日志文本。
- **边界情况**：
  - 两开关全关 → 只显示概览与质量评级，不渲染步骤图与日志。
  - 初学者档 → 隐藏参数编辑控件，只读展示；专家档 → 可编辑参数并触发重跑。
  - 专家档「剔除无用电极」→ 上传后仅读文件头列出全部通道，提供搜索 multiselect、常见辅助通道自动勾选和逗号分隔手动兜底；失败时回退手动输入，不阻断主流程。
  - 步骤被跳过 → 开启时显示跳过原因，不显示空图。
  - 开关只影响界面渲染，**不影响报告内容与复现包**（见 OI-07）。
  - v1.0 前结果区须全量展示：全部体检/18 项指标、S01–S17 参数与前后指标、逐通道频谱、ERP 全部条件与峰值、全部规则/证据/局限性；图片 200 DPI、全宽、可放大/下载；不得隐式截断。
- **测试名**：
  - `tests/test_fr06_transparency.py::test_fr06_toggle_off_renders_nothing`
  - `tests/test_fr06_transparency.py::test_fr06_toggle_on_before_after_figures`
  - `tests/test_fr06_transparency.py::test_fr06_log_contains_name_params_rationale`
  - `tests/test_fr06_transparency.py::test_fr06_novice_hides_param_controls`
  - `tests/test_fr06_transparency.py::test_fr06_expert_allows_param_edit`
  - `tests/test_fr06_transparency.py::test_fr06_streamlit_app_smoke`
  - `tests/test_fr06_transparency.py::test_fr06_streamlit_end_to_end`
  - `tests/test_fr06_transparency.py::test_fr06_streamlit_toggles_off_hide_sections`
  - `tests/test_fr06_transparency.py::test_fr06_expert_controls_cover_all_steps`
  - `tests/test_fr06_transparency.py::test_fr06_invalid_expert_param_shows_readable_error`
  - `tests/test_fr06_transparency.py::test_fr06_all_flat_streamlit_exports`
  - `tests/test_fr06_transparency.py::test_fr06_readable_overview_and_metric_tables`
  - `tests/test_fr06_transparency.py::test_fr06_streamlit_toolbar_config`
  - `tests/test_fr06_transparency.py::test_fr06_full_spectrum_and_erp_rows_are_not_truncated`
  - `tests/test_fr06_transparency.py::test_fr06_streamlit_full_data_tables_render`
  - `tests/test_fr06_transparency.py::test_fr06_upload_entry_selection_and_companion_messages`
  - `tests/test_fr06_transparency.py::test_fr06_multichannel_comparison_annotation`
  - `tests/test_fr06_transparency.py::test_fr06_drop_channel_helpers`
  - `tests/test_fr06_transparency.py::test_fr06_comparison_color_hierarchy`
  - `tests/test_fr06_interactive.py::test_fr06_interactive_robust_quantization_all_nonflat_channels`
- **状态**：**已验证**（2026-11-29，30 项通过；含 S03–S13 图表非空、专家全参数映射与剔除电极控件、非法参数可读提示、AppTest 解读/导出、全平坦输入两类导出、界面中文表格、200 DPI 工具栏配置、全量频谱/ERP/规则表格、多文件主入口识别、多通道抽样标注、暮蓝背景资产/CSS 回退、公共通道名对齐的 min-max 交互波形、稳健量化/平坦标记/窗口去直流/差值/增益、静态前后配色层级、图片灯箱与双不透明度滑块）。

### FR-07 质量评估

- **优先级**：P0 ｜ **阶段**：2 ｜ **模块**：`src/metrics/` ｜ **规范细化**：03-validation.md 第 1 节
- **验收标准（原文）**：指标覆盖第 6.1 节全部条目，并列出各子指标取值和阈值。**计划书 v0.2 已把 ICA 指标改为 5 项，总数 18 项**（体检 4、滤波 2、坏道插值 1、ICA 5、分段 2、频谱 2、ERP 2）。
- **输入**：各步骤记录中的前后数据与中间结果 + `config.metrics` 阈值表。
- **输出**：每步指标字典（取值 + 阈值 + 红黄绿评级 + 是否可配置标记），覆盖 03-validation.md 表 1 全部条目。
- **边界情况**：
  - 某指标依赖的输入缺失（如无 EOG 通道）→ 该指标标为「不可用」并说明代理策略，不填假值（见 OI-10）。
  - 步骤被跳过 → 该步指标标为「不适用」，不参与评级。
  - 阈值未校准 → 评级输出但必须带「阈值为占位值，未校准」标记。
  - 不给单一黑箱总分（计划书 6.1 明确禁止）。
- **测试名**：
  - `tests/test_fr07_metrics.py::test_fr07_metrics_cover_all_steps`
  - `tests/test_fr07_metrics.py::test_fr07_every_row_shows_value_threshold_rating`
  - `tests/test_fr07_metrics.py::test_fr07_rag_rating_boundaries`
  - `tests/test_fr07_metrics.py::test_fr07_unavailable_metric_not_faked`
  - `tests/test_fr07_metrics.py::test_fr07_informational_metrics_not_rated`
  - `tests/test_fr07_metrics.py::test_fr07_thresholds_flagged_uncalibrated`
  - `tests/test_fr07_metrics.py::test_fr07_no_single_blackbox_score`
  - `tests/test_fr07_metrics.py::test_fr07_m_hc_01_comes_from_interpolation_caliber`
  - `tests/test_fr07_metrics.py::test_fr07_coverage_on_physionet`
  - `tests/test_fr07_metrics.py::test_fr07_rating_boundaries_for_every_metric`
  - `tests/test_fr07_metrics.py::test_fr07_m_hc_02_yellow_upper_bound_is_two`
  - `tests/test_fr07_metrics.py::test_fr07_epoched_m_hc_04_rated_and_r_hc_02_consistent`
  - `tests/test_fr07_metrics.py::test_fr07_erp_metrics_labeled_cross_condition_mean`
- **状态**：**已验证**（2026-11-27，27 项通过，含逐指标端点参数化）。除 reject 外全部阈值为**占位、未校准**（逐项标记见 03-validation §3）。

### FR-08 报告导出

- **优先级**：P0 ｜ **阶段**：3 ｜ **模块**：`src/export/report.py` ｜ **规范细化**：05-ui-report.md 第 2 节
- **验收标准（原文）**：含概览、质量评级、预处理摘要、频谱、ERP、解读、方法描述、局限性。HTML，可转 PDF。
- **输入**：步骤记录 + 指标 + 解读结果 + 配置快照 + 环境版本。
- **输出**：自包含 HTML 报告（图内嵌）；浏览器打印/另存为 PDF 是唯一 PDF 路径，不再生成后端 PDF 文件。
- **边界情况**：
  - ERP 未执行 → **报告支持没有 ERP 部分**（OI-04 已裁决，用户 2026-11-26）：可省略 ERP 章节，但必须在概览或局限性注明「未执行 ERP + 原因」，不得静默缺失。
  - 输入已分段 → 报告必须注明「未对其做预处理，无法评价其预处理质量」（OI-24 已裁决）。
  - 报告数值与步骤记录交叉校验不一致 → **生成失败**并报错（计划书 6.3 硬要求）。
  - 局限性段落必须自动生成（通道数、单被试、未做统计检验、阈值未校准等）。
  - 打印/另存为 PDF → HTML 顶部按钮调用 `window.print()`；`beforeprint` 展开全部 `<details>`；`@media print` 使用 A4 页边距、固定表格、跨页重复表头、避免断行并隐藏灯箱/网页按钮。后端 PDF 引擎已移除，缺字体或排版引擎不再影响报告生成。
- **测试名**：
  - `tests/test_fr08_report.py::test_fr08_report_sections_complete`
  - `tests/test_fr08_report.py::test_fr08_report_numbers_match_step_record`
  - `tests/test_fr08_report.py::test_fr08_report_fails_on_mismatch`
  - `tests/test_fr08_report.py::test_fr08_limitations_section_present`
  - `tests/test_fr08_report.py::test_fr08_html_print_layout`
  - `tests/test_fr08_report.py::test_fr08_report_without_erp_section_noted`
  - `tests/test_fr08_report.py::test_fr08_erp_baseline_and_event_semantics_noted`
  - `tests/test_fr08_report.py::test_fr08_required_sections_content`
  - `tests/test_fr08_report.py::test_fr08_report_fails_on_section_tamper`
  - `tests/test_fr08_report.py::test_fr08_report_fails_when_metric_source_is_none`
  - `tests/test_fr08_report.py::test_fr08_interpretation_and_limitations_separated`
  - `tests/test_fr08_report.py::test_fr08_iclabel_disclosure_in_report`
  - `tests/test_fr08_report.py::test_fr08_audit_chain_records`
  - `tests/test_fr08_report.py::test_fr08_inplace_erp_peak_tamper_fails`
  - `tests/test_fr08_report.py::test_fr08_inplace_exponent_tamper_fails`
  - `tests/test_fr08_report.py::test_fr08_inplace_band_absolute_tamper_fails`
  - `tests/test_fr08_report.py::test_fr08_inplace_band_relative_tamper_fails`
  - `tests/test_fr08_report.py::test_fr08_epoched_health_note`
  - `tests/test_fr08_report.py::test_fr08_preprocess_labels_are_contextual`
  - `tests/test_fr08_report.py::test_fr08_semisynthetic_summary_in_limitations`
  - `tests/test_fr08_report.py::test_fr08_full_spectrum_and_erp_details`
- **状态**：**已验证**（2026-11-29，21 项通过）：HTML 报告 8 章节、M2 数值交叉校验、S15/S16 审计链保持；后端 PDF 已移除，改为 HTML 顶部「打印 / 另存为 PDF」与 `@media print`。

### FR-09 规则化解读

- **优先级**：P0 ｜ **阶段**：3 ｜ **模块**：`src/interpret/` ｜ **规范细化**：04-interpretation.md
- **验收标准（原文）**：每句解读对应一条规则并附证据；数据不足时输出拒绝解读。
- **输入**：指标字典 + 步骤记录 + 规则表（04-interpretation.md 第 2 节）。
- **输出**：解读句列表，每句含 `rule_id`、`text`、`evidence`（字段名 + 实测数值）、`is_refusal`。
- **边界情况**：
  - 触发条件不满足 → 不输出该句，不输出空句。
  - 拒绝条件满足 → 输出拒绝句，且抑制同主题的肯定性解读。
  - 证据字段缺失 → 拒绝解读，不得用默认值填充。
  - 证据的 `metric_id` 必须是 04-interpretation §1 登记的 18 项指标或合法派生路径，且 `field` 可解析出与 `value` 一致的值（审查 02 M7）。
  - 模板渲染后仍含禁用词 → 视为缺陷，测试断言失败。
  - 同一输入多次运行 → 输出完全一致（规则确定性）。
- **测试名**：
  - `tests/test_fr09_interpret.py::test_fr09_every_sentence_has_rule_and_evidence`
  - `tests/test_fr09_interpret.py::test_fr09_refuse_when_insufficient_data`
  - `tests/test_fr09_interpret.py::test_fr09_forbidden_words_absent`
  - `tests/test_fr09_interpret.py::test_fr09_numbers_only_from_step_record`
  - `tests/test_fr09_interpret.py::test_fr09_deterministic_output`
  - `tests/test_fr09_interpret.py::test_fr09_erp_skipped_outputs_refusal`
  - `tests/test_fr09_interpret.py::test_fr09_forbidden_check_is_strict`
  - `tests/test_fr09_interpret.py::test_fr09_conditional_forbidden_semantics`
  - `tests/test_fr09_interpret.py::test_fr09_engine_uses_copy_safe_config`
  - `tests/test_fr09_interpret.py::test_fr09_evidence_paths_resolve`
  - `tests/test_fr09_interpret.py::test_fr09_interpret_step_record`
  - `tests/test_fr09_rules.py` — 26 条规则各一（`test_rule_hc_01` … `test_rule_lim_07`，完整清单见 traceability.md）；其中 24 条为已实现规则，R-DL-01/02 为阶段 5 占位（仅断言不输出）；另含 `test_rule_lim_05_requires_denoise_record`
- **状态**：**已验证**（2026-11-28，39 项通过：框架 11 + 逐规则用例 26 + 1 边界 + 1 L5 触发用例）；逐规则用例中 24 条为已实现规则，R-DL-01/02 为阶段 5 占位（仅断言不输出）。

### FR-10 复现包导出

- **优先级**：P0 ｜ **阶段**：3 ｜ **模块**：`src/export/repro.py` ｜ **规范细化**：05-ui-report.md 第 3 节
- **验收标准（原文）**：含配置文件、环境版本、随机种子、复现脚本；在干净环境重跑，指标一致。
- **输入**：配置快照 + `requirements.lock.txt` + 步骤记录 + 输入文件哈希 + 随机种子。
- **输出**：zip 复现包，含 `config.yaml`、`environment.txt`、`seed.txt`、`reproduce.py`、`fetch_input.py`、`manifest.json`（输入哈希、来源 URL 或 `local_file` 标记、软件版本、权重哈希若启用 DL）、`README.md`。
- **边界情况**：
  - 输入数据不入库 → 复现包只存哈希 + 获取脚本 + 来源 URL，不存原始数据（版权与体积）。
  - 公开数据集 → `fetch_input.py` 按 manifest 的 URL 下载并校验 SHA256（含 `.fdt` 伴随文件）；本地/派生文件 → 打印放置与 `--check` 校验指引。
  - `requirements.lock.txt` 只含第三方依赖，不含本项目 editable 行或本机绝对路径；包内文件不得写入本机路径。
  - 「指标一致」需定义容差 → 见 OI-12，当前**待决**，暂按相对误差 ≤ 1e-6 占位。
  - 干净环境缺依赖 → 复现脚本先校验 lock 版本再运行，不一致则停止并提示。
  - 启用 DL → 权重版本与哈希必须写入 manifest（P7）。
  - 未调用 ICLabel（已分段/ICA 跳过/规则法）→ manifest `dl_weights` 写 `{"status": "not_used", "reason": ...}`，不得为 `null`。
- **测试名**：
  - `tests/test_fr10_repro.py::test_fr10_repro_bundle_contents`
  - `tests/test_fr10_repro.py::test_fr10_input_hash_recorded`
  - `tests/test_fr10_repro.py::test_fr10_dependency_mismatch_stops`
  - `tests/test_fr10_repro.py::test_fr10_input_source_for_public_dataset`
  - `tests/test_fr10_repro.py::test_fr10_fetch_input_local_and_check`
  - `tests/test_fr10_repro.py::test_fr10_fetch_input_downloads_and_verifies`
  - `tests/test_fr10_repro.py::test_fr10_no_machine_paths_in_bundle`
  - `tests/test_fr10_repro.py::test_fr10_isolated_clean_env_rerun_consistent`
  - `tests/test_fr10_repro.py::test_fr10_manifest_audit_chain`
  - `tests/test_fr10_repro.py::test_fr10_manifest_dl_weights`
  - `tests/test_fr10_repro.py::test_fr10_manifest_dl_weights_not_used`
  - `tests/test_fr10_repro.py::test_fr10_manifest_software_identity`
- **状态**：**已验证**（2026-11-28，12 项通过）。隔离目录从包内 lock 安装并重跑，指标一致、解读文本一致；manifest 记录 S01–S16，S17_repro 随返回值提供；未调用 ICLabel 时写 `not_used`，software 含 `project_version`/`git_commit`；容差仍为占位（OI-12）。

### FR-11 输入限制与错误提示

- **优先级**：P1（原文）｜ **阶段**：4（原文）｜ **模块**：`src/reading/` ｜ **规范细化**：02-pipeline.md 第 1.5 节
- **验收标准（原文）**：超过文件大小上限或读取失败时给出可读提示，不出现未处理的异常。
- **输入**：上传文件 + `config.io.max_file_size_mb`（**占位**，计划书未给初值，见 OI-13）。
- **输出**：校验结果 + 用户可读错误消息（含原因与建议动作）。
- **边界情况**：
  - 超过大小上限 → 拒绝读取，提示上限值与实际大小。
  - 空文件 / 截断文件 / 非 EEG 内容 → 可读提示，不抛 traceback 到界面。
  - 文件名含非 ASCII 或空格 → 正常处理（本项目路径含中文，必须覆盖）。
  - 单独上传 Neuracle 事件 BDF（`evt.bdf` / `*evt*.bdf` / `*event*.bdf`）→ 可读中文 `InputError`，提示同时选中 `data.bdf` 波形文件。
  - 读取超时 → 提示并允许重试。
- **测试名**：
  - `tests/test_fr11_input_limits.py::test_fr11_file_size_limit_message`
  - `tests/test_fr11_input_limits.py::test_fr11_corrupt_file_message`
  - `tests/test_fr11_input_limits.py::test_fr11_empty_file_message`
  - `tests/test_fr11_input_limits.py::test_fr11_non_ascii_path`
  - `tests/test_fr11_fragile_inputs.py::test_fr11_streamlit_corrupt_file_readable_error`
  - `tests/test_fr11_fragile_inputs.py::test_fr11_all_flat_8ch_interpret_report`
  - `tests/test_fr11_fragile_inputs.py::test_fr11_no_events_8ch_all_bad_interpret_report`
  - `tests/test_fr11_fragile_inputs.py::test_fr11_all_epochs_rejected_interpret_report`
  - `tests/test_fr11_fragile_inputs.py::test_fr11_single_flat_channel_interpret_report`
  - `tests/test_fr11_fragile_inputs.py::test_fr11_duplicate_events_full_flow_report`
  - `tests/test_fr11_fragile_inputs.py::test_fr11_all_epochs_rejected_full_flow_bundle`
  - `tests/test_fr11_fragile_inputs.py::test_fr11_single_empty_condition_full_flow_bundle`
  - `tests/test_fr11_fragile_inputs.py::test_fr11_isolated_eeg_readable_error`
  - `tests/test_fr11_fragile_inputs.py::test_fr11_brainvision_vhdr_missing_eeg`
  - `tests/test_fr11_fragile_inputs.py::test_fr11_isolated_companion_files`
  - `tests/test_fr11_fragile_inputs.py::test_fr11_neuracle_evt_bdf_only_readable_error`
  - `tests/test_fr11_fragile_inputs.py::test_fr11_nonterminal_status_bad_full_flow`
  - `tests/test_fr11_fragile_inputs.py::test_fr11_corrupt_bdf_gdf_cnt_readable_error`
  - `tests/test_fr11_fragile_inputs.py::test_fr11_streamlit_isolated_eeg_readable_error`
  - `tests/test_fr11_fragile_inputs.py::test_fr11_expert_invalid_param_readable_error`（5 参数化）
- **状态**：**已验证（核心验收，2026-11-29）**：6 项读取错误提示 + 28 项脆弱/非法参数/UI/解读报告探针通过（共 34 项）；全平坦、全坏道、全 epoch 被拒、单通道全平坦均能生成拒绝解读与报告；BDF Status 非末尾且残留坏道全流程不越界；单独 `evt.bdf`、同采样点重复事件、整体空 Epochs、单条件空、孤立 `.eeg/.fdt/.vmrk`、缺 `.eeg` 与损坏 BDF/GDF/CNT 均有可读中文 `InputError`；大小上限 200 MB 仍为占位（OI-13）；读取超时未实现（未验证）。

### FR-12 ICA 成分分类方法可选

- **优先级**：P1 ｜ **阶段**：5 ｜ **模块**：`src/preprocess/ica/` ｜ **规范细化**：06-deep-learning.md 第 1 节
- **验收标准（原文）**：默认使用 ICLabel，可切换到规则法；报告并列展示两种方法的剔除成分数和前后质量指标，并注明模型名称与版本。
- **输入**：ICA 分解结果 + 数据对象 + `config.dl.ic_method`（`iclabel` / `rule`）+ 剔除阈值。
- **输出**：每成分分类概率或规则判据、剔除成分列表、两种方法的并列对照表、模型名称与版本。
- **边界情况**：
  - 电极位置缺失或通道太少 → 自动降级规则法，日志与报告说明原因（计划书 5.4 / 9）。
  - ICLabel 权重下载失败 → 停止并上报，不得用随机分类替代（总则硬约束）。
  - 推理后端缺失（onnxruntime / torch 均未安装）→ 明确报错并提示安装 extra，见 OI-09。
  - 两方法剔除结果相同 → 对照表仍输出，如实标注「无差异」。
- **测试名**：
  - `tests/test_fr12_ic_methods.py::test_fr12_iclabel_default`
  - `tests/test_fr12_ic_methods.py::test_fr12_rule_method_switch`
  - `tests/test_fr12_ic_methods.py::test_fr12_side_by_side_report`
  - `tests/test_fr12_ic_methods.py::test_fr12_fallback_without_montage`
  - `tests/test_fr12_ic_methods.py::test_fr12_model_name_and_version_recorded`
  - `tests/test_fr12_ic_methods.py::test_fr12_iclabel_weight_pinned`
  - `tests/test_fr12_ic_methods.py::test_fr12_iclabel_fallback_8_to_15_channels`
  - `tests/test_fr12_ic_methods.py::test_fr12_input_band_disclosed`
- **状态**：**部分已验证**（2026-11-27）：默认 ICLabel 推理可用，权重文件可定位并写入 S09/manifest，8–15 通道降级与输入频带披露有测试；**阶段 5 未实现**：ICLabel vs 规则法并列对照与人工金标准准确率验证。

### FR-13 可选深度学习去噪

- **优先级**：P2 ｜ **阶段**：5 ｜ **模块**：`src/dl/` ｜ **规范细化**：06-deep-learning.md 第 2 节
- **验收标准（原文）**：默认关闭；开启后输出去噪前后对比；模型版本和权重哈希写入复现包；通道数或采样率无法适配时自动禁用并说明原因。
- **输入**：预处理后数据 + 权重文件 + `config.dl.denoise`（默认 `enabled=false`）。
- **输出**：去噪后数据、前后对比图与指标、权重版本与 SHA256、禁用原因（若适用）。
- **边界情况**：
  - 默认关闭 → 不加载 torch，不影响 P0 流程与依赖安装。
  - 单通道逐道处理；采样率先重采样到模型采样率 → 需记录是否重采样回原率，见 OI-15。
  - 无法适配 → `status=disabled` + 原因，经典流程结果不受影响。
  - 权重缺失或哈希不匹配 → 拒绝运行并提示。
  - 效果不如 ICA → 报告如实列出失败案例（计划书 6.4）。
- **测试名**：
  - `tests/test_fr13_dl_denoise.py::test_fr13_disabled_by_default`
  - `tests/test_fr13_dl_denoise.py::test_fr13_before_after_comparison`
  - `tests/test_fr13_dl_denoise.py::test_fr13_weight_hash_in_bundle`
  - `tests/test_fr13_dl_denoise.py::test_fr13_auto_disable_on_mismatch`
- **状态**：未实现（阶段 5）。torch **未安装**；EEGdenoiseNet 获取脚本留阶段 5。

---

## 2. 非功能需求

### NFR-01 性能

- **原文**：典型数据（约 64 通道、数分钟）的默认流程耗时以演示机实测为准，校准后写回本条。
- **可检验化（已实测，2026-11-27）**：在本机演示环境（Windows 11 10.0.22000、CPython 3.12.16、OpenBLAS 单线程）、PhysioNet S001 R01+R04 拼接（64 通道、160 Hz、186 s、约 30 事件、含图表）上，默认配置全流程 wall-clock **实测约 13.3 s（两轮 13.33 / 13.81 s）≤ 120 s**。120 s 为验收上限，写入 `config.performance.max_runtime_s`；未为达标削减步骤。2026-11-28 坏道 PSD 对齐修复后同一测试单独复测 **14.96 s**；2026-11-29 暮蓝界面/PDF 字体版本复测 **13.41 s**；图片灯箱/交互波形版本复测 **12.93 s**；PDF 排版/交互增益版本复测 **13.26 s**；后端 PDF 移除/Neuracle 双 BDF 版本复测 **14.24 s**，仍 ≤ 120 s。
- **输入**：典型规模数据 + 默认配置。**输出**：各步骤耗时与总耗时（写入步骤记录 `duration_s`）。
- **边界情况**：超过上限 → 如实报告实测值，不得为达标而削减步骤；大文件由 FR-11 上限拦截。
- **测试名**：`tests/test_nfr01_performance.py::test_nfr01_default_pipeline_runtime`
- **状态**：**已验证**（2026-11-27 约 13.3 s（两轮 13.33 / 13.81 s）；2026-11-28 复测 14.96 s；2026-11-29 复测 13.41 s / 12.93 s / 13.26 s / 14.32 s；均 ≤ 120 s，数据/机器见上）。

### NFR-02 可用性

- **原文**：零基础用户无需写代码即可完成全流程。
- **可检验化**：从启动界面到导出报告，全部操作可通过界面控件完成；默认配置下不需要编辑任何文件或命令行参数。
- **输入**：上传文件 + 一次「一键分析」点击。**输出**：完整报告 + 复现包。
- **边界情况**：专家模式为可选路径，不得成为默认流程的前置条件；错误提示必须是自然语言而非 traceback。
- **测试名**：`tests/test_nfr02_usability.py::test_nfr02_no_code_full_flow`（阶段 4 正式验收）；旁证：`tests/test_fr06_transparency.py::test_fr06_streamlit_end_to_end`
- **状态**：**已验证**（2026-11-27）：AppTest 上传→一键分析→体检/质量/解读/两类下载按钮；默认初学者档，不需要代码或参数编辑。

### NFR-03 可复现

- **原文**：固定依赖版本，同一输入同一配置多次运行结果一致。
- **可检验化**：同输入同配置连续运行 2 次，全部数值指标与解读文本一致（容差见 OI-12，占位相对误差 ≤ 1e-6）；随机种子统一来自配置。
- **输入**：同一文件 + 同一配置 + 同一 lock 环境。**输出**：两次运行的指标与解读。
- **边界情况**：ICA 等含随机性的步骤必须显式传种子；BLAS 多线程导致的浮点差异需在容差内；跨平台一致性不作为验收目标（未验证）。
- **测试名**：`tests/test_nfr03_reproducibility.py::test_nfr03_full_flow_two_runs`；阶段 1 已落地 `tests/test_fr03_preprocess.py::test_fr03_reproducible_two_runs`
- **状态**：**已验证**（2026-11-27）：两次全流程的步骤签名、指标表、解读文本与种子一致。

### NFR-04 可维护

- **原文**：每一步是独立函数，输入输出明确，可单独测试。
- **可检验化**：每个处理步骤为纯函数（不修改输入对象、不依赖全局状态、不直接读写界面），可单独调用并断言输出；步骤记录由函数返回值携带。
- **输入**：单步所需数据与参数。**输出**：新数据对象 + 步骤记录。
- **边界情况**：不得在步骤函数内直接渲染界面或写报告；副作用（落盘图）集中在导出层。
- **测试名**：`tests/test_nfr04_maintainability.py::test_nfr04_steps_are_pure_functions`；已落地 `tests/test_fr03_preprocess.py::test_fr03_steps_do_not_mutate_input`；文档一致性 `tests/test_nfr04_docs_consistency.py::test_nfr04_matrix_test_names_exist`、`::test_nfr04_rule_count_matches_spec`、`::test_nfr04_config_calibration_flags_match_spec`、`::test_nfr04_forbidden_words_match_spec`、`::test_nfr04_rule_templates_avoid_forbidden_words`、`::test_nfr04_conditional_forbidden_words_match_spec`
- **状态**：**已验证**（2026-11-27）：S02–S13 步骤函数逐步断言输入数据不变且返回独立记录；文档一致性 6 项通过。

---

## 3. 需求与阶段对照

| 阶段 | 需求 | 完成标准（计划书第 7 节） |
| --- | --- | --- |
| 0 | 全部（规范） | specs/ 就位，追溯矩阵建好 |
| 1 | FR-01, FR-02, FR-03 | 两个测试数据集默认配置跑通 |
| 2 | FR-04, FR-05, FR-07 | 指标齐全；验证脚本输出结果；阈值与目标值写回规范 |
| 3 | FR-06, FR-08, FR-09, FR-10 | 端到端从上传到报告可演示；复现包重跑一致 |
| 4 | FR-11, NFR-01~04 | 验收清单全部通过 |
| 5 | FR-12, FR-13 | 对照结果写入规范和报告；权重哈希写入复现包 |

## 4. 变更记录

| 日期 | 版本 | 变更 | 原因 | 影响范围 |
| --- | --- | --- | --- | --- |
| 2026-11-26 | v1.0 | 从计划书 v0.2 第 4 节拆出；为每条需求补输入/输出/边界/测试名/模块/阶段；NFR-01 补占位上限使其可检验；标注 16 项待决问题 | 阶段 0 规范定稿 | 全部实现与测试；优先级与验收标准原文未改动 |
| 2026-11-26 | v1.1 | FR-01 边界补通道名规范化、EOG 识别、montage 以规范化后判定；新增 3 个测试名（normalization / montage_after_normalization / eog_channels_identified）；FR-01 与 FR-11 模块由 `src/io/` 改为 `src/reading/`；FR-11 规范引用改为 02-pipeline 1.5 | 阶段 0 实测发现通道名与 EOG 问题（OI-20/OI-21）；`src/io/` 在 src 布局下会遮蔽 Python 标准库 `io` | FR-01、FR-11 的模块路径与测试清单；验收标准原文未改动 |
| 2026-11-26 | v1.2 | FR-03 状态由「待决 OI-02」改为已裁决：默认 ICLabel，电极位置缺失或通道太少退回规则法；ICLabel 默认路径提前到阶段 1，FR-12 并列对比仍留阶段 5 | 用户 2026-11-26 裁决 OI-02 | FR-03、FR-12 的阶段划分；**优先级与验收标准原文未改动** |
| 2026-11-26 | v2.0 | 落实用户裁决：FR-02 输出字段改名为 `raw_screen_*` 且初筛不评级；FR-03 已分段输入改为整链不预处理、阶段 2 须支持 Epochs；FR-04 gamma 定为 30–40 且改用 fooof 1.1.1 + 适配器；FR-07 指标总数 17→18；FR-08 报告支持没有 ERP 部分、已分段须注明无法评价预处理质量 | 用户 2026-11-26 裁决 OI-03/04/08/23/24/25；计划书 v0.2 第 6.1 节 ICA 指标改为 5 项 | FR-02/03/04/07/08；**FR-08 验收标准实质放宽（ERP 章节可省略）**，已记录原因与影响 |
| 2026-11-27 | v2.1 | 审查 01 L3：各 FR/NFR 状态与矩阵对齐（FR-01/02/03/04/05/07 已验证；FR-11、NFR-03/04 部分已验证；其余未实现）；同步 FR-01/02/03/04/05/07 测试名，删除不存在的 `test_fr07_rag_rating_and_thresholds`；NFR-03/04 的全流程测试标为计划项 | 审查 01 L3/M2 指出 01-requirements 状态与矩阵不一致、部分测试名不存在 | 各需求的「状态」行与测试清单；**验收标准原文未改动** |
| 2026-11-27 | v2.2 | 审查 02 批次 1（S1/M8/L4）：FR-10 输出补 `fetch_input.py`，边界补来源 URL/`local_file`、lock 不含 editable/绝对路径、包内无本机路径；测试名 4→8（新增公开来源、获取脚本下载/校验、无本机路径、隔离目录重跑）；FR-01 新增 `--verify-only` 只读回归测试 | 审查 02 S1/M8/L4 指出锁文件/复现包写死本机路径、缺来源与获取脚本、校验脚本改写 tracked 清单 | FR-10 输出、边界、测试清单；FR-01 测试与状态；**验收标准原文未改动** |
| 2026-11-27 | v2.3 | 审查 02 批次 2（M3/M5/M6/M7）：FR-05 输出补基线来源、单条件指标、事件语义，边界补低信度拒绝；FR-09 边界补证据路径合法性与可解析校验，规则 25→26；测试清单同步新增（FR-02/04/07/08 各补 1~2 项） | 审查 02 M3 口径混写、M5 基线误标、M6 低信度肯定句、M7 不存在证据编号 | FR-05、FR-09；**验收标准原文未改动** |
| 2026-11-27 | v2.4 | 审查 02 批次 3：FR-12 状态改为部分已验证，新增权重固定、8–15 通道降级、输入频带披露测试；FR-08 补 6 项报告内容/全量交叉校验/审计链测试；FR-09 补 S15 记录测试；FR-10 补 manifest 审计链测试 | 默认流程已调用 ICLabel 推理；M1/M2/M13 要求报告必需内容、全章节校验与 17 步审计 | FR-08/09/10/12 状态与测试清单；**验收标准原文未改动** |
| 2026-11-27 | v2.5 | 审查 02 批次 4（M9/M10/M11/L2）：FR-06 补每步图表、专家全参数映射、非法参数可读提示、开关隐藏与 AppTest 解读/导出测试；状态 8→10 项 | 每步图缺失、专家控件不全、非法参数 traceback、UI 无解读/进度 | FR-06 测试清单与状态；**验收标准原文未改动** |
| 2026-11-27 | v2.6 | 审查 02 批次 5（L3）：FR-06 计数经 `pytest --collect-only` 复核为 10 项；NFR-02 改为「未实现（阶段 4 正式验收）」，阶段 3 AppTest 仅作旁证、不提前勾选；FR-09 明确 26 条规则中 24 条已实现、R-DL-01/02 为阶段 5 占位；FR-11/12 与 NFR-03/04 补「阶段 4/5 完整验收未实现」 | 文档计数字段与实际 collect-only 对齐；避免把阶段 5 占位规则计入已实现，避免提前声称 NFR-02 通过 | FR-06/09/11/12、NFR-02/03/04 状态；**验收标准原文未改动** |
| 2026-11-27 | v2.7 | 审查 02 复核 M2/M12：FR-08 补 4 项原地篡改 + 1 项已分段 M-HC-04 注记测试（13→18）；FR-10 补未调用 ICLabel 的 `dl_weights=not_used` 测试（10→11） | 复核发现共享引用导致原地篡改静默通过、M-HC-04 注记缺失、manifest 仅 `null` | FR-08/FR-10 测试清单与状态；**验收标准原文未改动** |
| 2026-11-27 | v2.8 | 阶段 4：FR-11 补 UI 可读错误测试（18→19）并标核心验收通过；NFR-01 写入实测约 13.3 s（两轮 13.33 / 13.81 s）与 120 s 上限 + `performance.max_runtime_s`；NFR-02/03/04 落地正式测试并标已验证 | 阶段 4 联调、性能实测、全流程复现与步骤纯函数验收 | FR-11、NFR-01~04 状态与测试清单；**阈值与验收标准未放宽** |
| 2026-11-28 | v2.9 | 审查 03 批次 1：FR-04 14→15（零总功率相对功率不可用）；FR-06 10→12（全平坦 UI 导出、中文表格）；FR-08 18→20（上下文标签、工具基准摘要）；FR-09 38→39（R-LIM-05 实际记录触发）；FR-10 11→12（software 版本/commit）；FR-11 19→23（四类脆弱输入解读/报告） | 审查 03 S1/M1/M3/M4/L4/L5/L6 实测 | 上述需求测试清单与状态；**验收标准/阈值未改动** |
| 2026-11-28 | v2.10 | FR-03 40→43（重复事件 drop/merge 参数化 + 非法策略），补同采样点重复事件边界；FR-11 23→25（全流程重复事件报告 + 非法策略参数化） | 用户真实上传触发 MNE 重复事件异常；默认 drop 且须显式记录，不得静默丢弃 | FR-03/FR-11 的测试清单与状态；**验收标准与 250 µV 阈值未改动** |
| 2026-11-28 | v2.11 | FR-03 43→45（整体空 Epochs、单条件空）；FR-11 25→27（全空/单空全流程报告与复现包）；边界补 S11 降级图与 S13 跳过空条件 | 用户外部 Practice 数据 `empty`/`[]` 条件无 epoch，S13 `average()` 崩溃 | FR-03/FR-11 测试清单与状态；**250 µV 未改** |
| 2026-11-28 | v2.12 | FR-06 12→15（工具栏配置、全量频谱/ERP 行、全量 UI 表格）；FR-08 20→21（逐通道/全部峰值明细与灯箱）；FR-06 边界补全量展示与 200 DPI | v1.0 前界面/报告呈现优化，消除局部截断 | FR-06/FR-08 测试清单与状态；**验收标准/阈值未改动** |
| 2026-11-28 | v2.13 | FR-01 扩展 BDF/BrainVision/FIF/GDF/CNT 与 `.eeg` 自动切换；FR-06 补全通道交互；FR-11 补格式错误探针；测试清单与状态同步 | 用户要求常见脑电格式与 62 通道图透明展示 | FR-01/06/11；**算法/250 µV 未改** |
| 2026-11-28 | v2.14 | FR-01 20→21（非末尾 EOG 64 通道全流程）；FR-04 15→16（残留坏道 PSD/通道名对齐）；FR-11 32→33（非末尾 Status + 残留坏道 BDF 全流程）；FR-04 边界补残留坏道规则 | 用户真实 BrainVision/BDF 触发 `index 63/62 out of bounds`；根因为 PSD 排除坏道后仍用全部 EEG 通道名索引 | FR-01/04/11 测试清单与状态；**验收标准/250 µV/历史验证数值未改动** |
| 2026-11-28 | v2.15 | NFR-01 补 2026-11-28 修复后复测 14.96 s（仍 ≤120 s），保留既有 13.3/13.92 s 历史记录 | 坏道 PSD 对齐修复后重新单独实测 NFR-01，如实更新当前值 | NFR-01 状态；**120 s 验收上限未改** |
| 2026-11-29 | v2.16 | FR-06 17→18（暮蓝背景资产/CSS 回退）；FR-08 21→22（PDF CJK 真字体嵌入与符号提取）；NFR-01 补 2026-11-29 复测 13.41 s / 12.93 s / 13.26 s，保留历史 13.3/13.92/14.96 s | 用户反馈 PDF 中文乱码并提供背景图要求美化工作台/报告；字体链与主题变更后重新回归 | FR-06/FR-08/NFR-01 状态；**验收标准/120 s 上限/250 µV/算法未改** |
| 2026-11-29 | v2.17 | FR-01 增加 Neuracle `data.bdf` + `evt.bdf` 联合导入、事件合并与时间校准边界；FR-08 移除后端 PDF，改为 HTML 打印/另存为 PDF；FR-11 增加单独 `evt.bdf` 的可读错误；测试清单同步 | 用户要求支持博睿康双 BDF，并移除排版不可靠的后端 PDF 生成 | FR-01/08/11 输入、边界、输出与测试清单；**算法/250 µV/历史验证数值未改** |
| 2026-11-29 | v2.18 | FR-01 增加 `preprocess.drop_channels` 剔除/忽略/不足校验；FR-06 专家模式新增读头 multiselect、辅助通道自动勾选、手动兜底，交互波形增强稳健量化/窗口去直流/平坦标记/配色层级；测试清单同步 | 用户要求剔除无用电极、优化前后配色并修复增益对部分通道无效 | FR-01/FR-06 边界与测试；**默认空剔除、250 µV/算法/历史数值未改** |
