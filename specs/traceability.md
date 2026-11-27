# 追溯矩阵

版本 v3.18 ｜ 日期 2026-11-27 ｜ 要求来源：计划书 8.1 / 8.2 ｜ 规则：**矩阵不得留空行**，每行必须有规范、测试名、模块。

**测试名登记规则**：状态含「已验证 / 部分已验证」的行，登记的 node ID 必须在 `pytest --collect-only` 中存在（测试 `test_nfr04_matrix_test_names_exist` 守卫）；状态为「未实现」的行，测试名为计划项，以「计划（阶段 N）」标注，不参与存在性校验。

状态含义：`未实现` = 规范已定稿但代码未写；`未验证` = 已实现但未跑通验收；`已验证` = 测试实际运行通过；`skip(待决)` = 依赖或验收目标待用户裁决。
**阶段 0 时全部业务需求为「未实现」。阶段 1 后：FR-01 / FR-02 / FR-03 已验证，FR-11 与 NFR-03 / NFR-04 部分已验证，其余仍未实现。**

---

## 1. 功能需求 FR-01 ~ FR-13

| 需求 | 优先级 | 规范文件 | 测试（文件::用例） | 模块 | 阶段 | 状态 |
| --- | --- | --- | --- | --- | --- | --- |
| FR-01 | P0 | 01-requirements.md#FR-01；02-pipeline.md 第 1 节 | `tests/test_fr01_io.py::test_fr01_read_physionet_edf`<br>`::test_fr01_read_eeglab_set`<br>`::test_fr01_unsupported_format_message`<br>`::test_fr01_set_missing_fdt_message`<br>`::test_fr01_epoched_set_flag`<br>`::test_fr01_channel_name_normalization`<br>`::test_fr01_montage_after_normalization`<br>`::test_fr01_eog_channels_identified`<br>`::test_fr01_edf_with_only_bad_acq_skip_annotation_reads_as_no_events`<br>`tests/test_data_availability.py::test_fr01_dataset_available_and_readable`（4 文件参数化） | `src/reading/loader.py` | 1 | **已验证**（9 项 + 数据可用性 4 项通过）；仅含 BAD_ACQ_SKIP 的 EDF 按无事件降级 |
| FR-02 | P0 | 01-requirements.md#FR-02；02-pipeline.md 第 2 节；03-validation.md 1.1 | `tests/test_fr02_healthcheck.py::test_fr02_healthcheck_fields_complete`<br>`::test_fr02_detect_flat_channel`<br>`::test_fr02_detect_noisy_channel`<br>`::test_fr02_no_events_summary`<br>`::test_fr02_healthcheck_does_not_modify_data`<br>`::test_fr02_few_channels_degraded`<br>`::test_fr02_raw_screen_not_rated`<br>`::test_fr02_two_calibers_named_and_distinguished`<br>`::test_fr02_mhc03_unavailable_when_fewer_than_three_channels`（1/2 通道参数化）<br>`::test_fr02_mhc03_unavailable_when_variances_equal`<br>`::test_fr02_epoched_summary_uncomputed_fields_none`<br>`::test_fr02_effective_duration_uses_configured_flat_fraction` | `src/healthcheck/checks.py` | 1 | **已验证**（13 项通过）；初筛不评级，M-HC-01 在 S05；M-HC-03 不可用时返回 None 并标 unavailable |
| FR-03 | P0 | 01-requirements.md#FR-03；02-pipeline.md 第 3 节 | `tests/test_fr03_preprocess.py::test_fr03_default_pipeline_runs_unattended`<br>`::test_fr03_filter_and_notch`<br>`::test_fr03_bad_channel_interpolate`<br>`::test_fr03_rereference_average`<br>`::test_fr03_ica_artifact_removal`<br>`::test_fr03_epoching`<br>`::test_fr03_expert_mode_param_override`<br>`::test_fr03_skip_epoch_when_no_events`<br>`::test_fr03_skip_epoch_when_already_epoched`<br>`::test_fr03_invalid_param_rejected`<br>`::test_fr03_invalid_param_above_nyquist`<br>`::test_fr03_notch_disabled_above_nyquist`<br>`::test_fr03_interpolate_degraded_without_montage`<br>`::test_fr03_ica_fallback_without_montage`<br>`::test_fr03_ica_fallback_when_few_channels`<br>`::test_fr03_ica_skipped_when_too_few_channels`<br>`::test_fr03_step_record_fields_complete`（两数据集参数化）<br>`::test_fr03_steps_do_not_mutate_input`<br>`::test_fr03_reproducible_two_runs`<br>`::test_fr03_expert_mode_override_every_step`（7 个参数点参数化，覆盖 S03/S04/S05/S08/S09/S11）<br>`::test_fr03_ica_variance_caliber_not_correlation`<br>`::test_fr03_ica_no_eog_marks_limitation`<br>`::test_fr03_epoched_input_skips_whole_preprocess_chain`<br>`::test_fr03_all_channels_bad_degrades_without_crash`<br>`::test_fr03_single_flat_channel_degrades_without_crash`<br>`::test_fr03_independent_noise_all_low_correlation_degrades`<br>`::test_fr03_real_epoched_set_analysis_still_runs`<br>`::test_fr03_expert_mode_z_threshold_effective` | `src/preprocess/`（filters / bads / reference / epoch / ica）、`src/core/step_record.py`、`src/core/pipeline.py` | 1 | **已验证**（36 项通过）；全通道判坏时 S05/S06/S07 降级、S08 skipped、S12 degraded；已分段输入按 OI-24 裁决整链不预处理 |
| FR-04 | P0 | 01-requirements.md#FR-04；02-pipeline.md 第 4 节 | `tests/test_fr04_spectrum.py::test_fr04_psd_shape_and_values`<br>`::test_fr04_five_band_power_table`<br>`::test_fr04_band_topomap`<br>`::test_fr04_band_definitions_in_report`<br>`::test_fr04_topomap_unavailable_without_montage`<br>`::test_fr04_gamma_truncation_flagged`<br>`::test_fr04_supports_epochs_input`<br>`::test_fr04_aperiodic_fit_uses_adapter_backend`<br>`::test_fr04_epoched_input_truncation_unknown`<br>`tests/test_fr04_spectral_param.py::test_fr04_spectral_param_backend_is_fooof`<br>`::test_fr04_spectral_param_adapter_fits_real_psd`<br>`::test_fr04_spectral_param_adapter_reports_unavailable_on_flat_spectrum`<br>`::test_fr04_spectral_param_adapter_rejects_empty_input` | `src/analysis/spectrum.py`、`src/analysis/spectral_param.py`（适配器已交付） | 2 | **已验证**（13 项通过：频谱 9 + 适配器 4）；gamma 30–40，支持 Raw 与 Epochs |
| FR-05 | P1 | 01-requirements.md#FR-05；02-pipeline.md 第 5 节；03-validation.md 1.7 | `tests/test_fr05_erp.py::test_fr05_condition_average_and_baseline`<br>`::test_fr05_peak_and_latency`<br>`::test_fr05_disabled_when_no_events`<br>`::test_fr05_refuse_when_trials_below_min`<br>`::test_fr05_sme_matches_standard_error_definition`<br>`::test_fr05_split_half_needs_four_trials`<br>`::test_fr05_split_half_is_uncentered_correlation`<br>`::test_fr05_metrics_present`<br>`::test_fr05_epoched_input_baseline_applied_from_config`<br>`::test_fr05_baseline_outside_epochs_not_applied` | `src/analysis/erp.py` | 2 | **已验证**（10 项通过）；SME 与分半信度口径有独立复算比对 |
| FR-06 | P0 | 01-requirements.md#FR-06；05-ui-report.md 第 1 节 | `tests/test_fr06_transparency.py::test_fr06_toggle_off_renders_nothing`<br>`::test_fr06_toggle_on_before_after_figures`<br>`::test_fr06_log_contains_name_params_rationale`<br>`::test_fr06_novice_hides_param_controls`<br>`::test_fr06_expert_allows_param_edit`<br>`::test_fr06_streamlit_app_smoke`<br>`::test_fr06_streamlit_end_to_end`<br>`::test_fr06_streamlit_toggles_off_hide_sections` | `src/ui/` | 3 | **已验证**（8 项通过）；AppTest 端到端（上传→分析→概览/评级/步骤/日志）实测 |
| FR-07 | P0 | 01-requirements.md#FR-07；03-validation.md 第 1 节 | `tests/test_fr07_metrics.py::test_fr07_metrics_cover_all_steps`<br>`::test_fr07_every_row_shows_value_threshold_rating`<br>`::test_fr07_rag_rating_boundaries`<br>`::test_fr07_unavailable_metric_not_faked`<br>`::test_fr07_informational_metrics_not_rated`<br>`::test_fr07_thresholds_flagged_uncalibrated`<br>`::test_fr07_no_single_blackbox_score`<br>`::test_fr07_m_hc_01_comes_from_interpolation_caliber`<br>`::test_fr07_coverage_on_physionet`<br>`::test_fr07_rating_boundaries_for_every_metric`<br>`::test_fr07_m_hc_02_yellow_upper_bound_is_two` | `src/metrics/rating.py`、`src/metrics/values.py` | 2 | **已验证**（25 项通过，含逐指标端点参数化）：18 项全覆盖 + 红黄绿 + 取值/阈值展示，无黑箱总分。**5 项指标实测低于占位阈值，如实标红/黄，未降阈值**（03-validation 3.1.3） |
| FR-08 | P0 | 01-requirements.md#FR-08；05-ui-report.md 第 2 节 | `tests/test_fr08_report.py::test_fr08_report_sections_complete`<br>`::test_fr08_report_numbers_match_step_record`<br>`::test_fr08_report_fails_on_mismatch`<br>`::test_fr08_limitations_section_present`<br>`::test_fr08_pdf_export`<br>`::test_fr08_report_without_erp_section_noted` | `src/export/report.py`、`src/export/templates/` | 3 | **已验证**（6 项通过）；8 章节、数值交叉校验、PDF（xhtml2pdf）均实测 |
| FR-09 | P0 | 01-requirements.md#FR-09；04-interpretation.md 全文 | `tests/test_fr09_interpret.py::test_fr09_every_sentence_has_rule_and_evidence`<br>`::test_fr09_refuse_when_insufficient_data`<br>`::test_fr09_erp_skipped_outputs_refusal`<br>`::test_fr09_forbidden_words_absent`<br>`::test_fr09_forbidden_check_is_strict`<br>`::test_fr09_conditional_forbidden_semantics`<br>`::test_fr09_numbers_only_from_step_record`<br>`::test_fr09_deterministic_output`<br>`::test_fr09_engine_uses_copy_safe_config`<br>`tests/test_fr09_rules.py::test_rule_hc_01`<br>`::test_rule_hc_02`<br>`::test_rule_fil_01`<br>`::test_rule_bad_01`<br>`::test_rule_ica_01`<br>`::test_rule_ica_02`<br>`::test_rule_ica_03`<br>`::test_rule_ica_04`<br>`::test_rule_epo_01`<br>`::test_rule_psd_01`<br>`::test_rule_psd_02`<br>`::test_rule_psd_03`<br>`::test_rule_erp_01`<br>`::test_rule_erp_02`<br>`::test_rule_erp_03`<br>`::test_rule_erp_04`<br>`::test_rule_dl_01`<br>`::test_rule_dl_02`<br>`::test_rule_lim_01`<br>`::test_rule_lim_02`<br>`::test_rule_lim_03`<br>`::test_rule_lim_04`<br>`::test_rule_lim_05`<br>`::test_rule_lim_06`<br>`::test_rule_lim_07` | `src/interpret/` | 3 | **已验证**（34 项通过：框架 9 + 逐规则 25）；条件式禁用词语义判定已实现 |
| FR-10 | P0 | 01-requirements.md#FR-10；05-ui-report.md 第 3 节 | `tests/test_fr10_repro.py::test_fr10_repro_bundle_contents`<br>`::test_fr10_clean_env_rerun_consistent`<br>`::test_fr10_input_hash_recorded`<br>`::test_fr10_dependency_mismatch_stops` | `src/export/repro.py` | 3 | **已验证**（4 项通过）：干净 venv 重跑指标相对误差 ≤ 1e-6、解读文本一致；容差仍为占位（OI-12） |
| FR-11 | P1 | 01-requirements.md#FR-11；02-pipeline.md 1.5 | `tests/test_fr11_input_limits.py::test_fr11_file_size_limit_message`<br>`::test_fr11_corrupt_file_message`<br>`::test_fr11_empty_file_message`<br>`::test_fr11_non_ascii_path`<br>`::test_fr11_missing_file_message`<br>`::test_fr11_unsupported_extension_lists_supported`<br>`tests/test_fr11_fragile_inputs.py::test_fr11_probe_empty_file_readable_error`<br>`::test_fr11_probe_single_channel_runs`<br>`::test_fr11_probe_single_channel_flat_runs`<br>`::test_fr11_probe_very_short_set_runs`<br>`::test_fr11_probe_very_short_edf_with_bad_acq_skip_runs`<br>`::test_fr11_probe_no_events_8_channels_runs`<br>`::test_fr11_probe_no_events_16_channels_runs`<br>`::test_fr11_probe_all_flat_runs` | `src/reading/loader.py` | 1（读取失败提示）+ 4（完整验收） | **部分已验证**：6 项读取错误提示 + 8 项脆弱输入探针通过；大小上限 200 MB 仍为占位（OI-13） |
| FR-12 | P1 | 01-requirements.md#FR-12；06-deep-learning.md 第 1 节 | `tests/test_fr12_ic_methods.py::test_fr12_iclabel_default`<br>`::test_fr12_rule_method_switch`<br>`::test_fr12_side_by_side_report`<br>`::test_fr12_fallback_without_montage`<br>`::test_fr12_model_name_and_version_recorded` | `src/preprocess/ica/` | 5 | 未实现（后端已装，权重与推理未验证） |
| FR-13 | P2 | 01-requirements.md#FR-13；06-deep-learning.md 第 2 节 | `tests/test_fr13_dl_denoise.py::test_fr13_disabled_by_default`<br>`::test_fr13_before_after_comparison`<br>`::test_fr13_weight_hash_in_bundle`<br>`::test_fr13_auto_disable_on_mismatch` | `src/dl/` | 5 | 未实现（torch 未安装） |

## 2. 非功能需求

| 需求 | 规范文件 | 测试 | 模块 | 阶段 | 状态 |
| --- | --- | --- | --- | --- | --- |
| NFR-01 性能 | 01-requirements.md#NFR-01 | `tests/test_nfr01_performance.py::test_nfr01_default_pipeline_runtime` | `src/core/`（步骤记录 duration_s）、全流程 | 4 | 未实现（上限 120 s 为占位，OI-16） |
| NFR-02 可用性 | 01-requirements.md#NFR-02；05-ui-report.md 1.3 | `tests/test_nfr02_usability.py::test_nfr02_no_code_full_flow` | `src/ui/` | 3–4 | 未实现 |
| NFR-03 可复现 | 01-requirements.md#NFR-03；05-ui-report.md 3.2 | `tests/test_fr03_preprocess.py::test_fr03_reproducible_two_runs`（阶段 1 已落地，比对哈希+指标+参数）<br>计划（阶段 4）：全流程复现测试（`tests/test_nfr03_reproducibility.py`） | `src/core/config.py`、`src/core/step_record.py`、`src/export/repro.py` | 1（已部分）–4 | **部分已验证**：阶段 1 步骤链两次运行完全一致；容差待决 OI-12 |
| NFR-04 可维护 | 01-requirements.md#NFR-04；02-pipeline.md 第 0 节 | `tests/test_fr03_preprocess.py::test_fr03_steps_do_not_mutate_input`（阶段 1 已落地）<br>`tests/test_nfr04_docs_consistency.py::test_nfr04_matrix_test_names_exist`<br>`::test_nfr04_rule_count_matches_spec`<br>`::test_nfr04_config_calibration_flags_match_spec`<br>`::test_nfr04_forbidden_words_match_spec`<br>`::test_nfr04_rule_templates_avoid_forbidden_words`<br>`::test_nfr04_conditional_forbidden_words_match_spec`（文档一致性）<br>计划（阶段 4）：全步骤纯函数测试（`tests/test_nfr04_maintainability.py`） | 全部步骤模块 | 1（已部分）–4 | **部分已验证**：陷波/带通/重参考不修改输入；文档一致性 6 项通过；其余步骤待补 |

## 3. 工具验证（计划书 6.2 / 6.4）

| 验证项 | 规范文件 | 测试 | 模块 | 阶段 | 状态 |
| --- | --- | --- | --- | --- | --- |
| V-01 坏道检出精确率 | 03-validation.md 2.1 | `tests/test_validation_semisynthetic.py::test_v01_bad_channel_precision` | `scripts/semisynthetic_validation.py` | 2 | **已验证：实测 1.0000，达标** |
| V-02 坏道检出召回率 | 03-validation.md 2.1 | `::test_v02_bad_channel_recall` | `scripts/semisynthetic_validation.py` | 2 | **已验证：实测 0.7500，未达标**（漏检 Oz，OI-27） |
| V-03 恢复信号相关系数 | 03-validation.md 2.1 | `::test_v03_recovery_correlation` | `scripts/semisynthetic_validation.py` | 2 | **已验证：实测 0.5019，未达标** |
| V-04 恢复信号 RMSE | 03-validation.md 2.1 | `::test_v04_recovery_rmse` | `scripts/semisynthetic_validation.py` | 2 | **已验证：实测 3.2113× 干净标准差，未达标** |
| 参考结果对照 | 03-validation.md 2.2 | `tests/test_validation_reference.py::test_erp_peak_latency_vs_reference`<br>`::test_reference_is_real_eeglab_run`<br>`::test_reference_differences_are_disclosed`<br>`::test_square_condition_latency_matches_exactly`<br>`::test_latency_ambiguity_is_reported_not_hidden` | `scripts/eeglab_reference.m`、`scripts/compare_reference.py` | 2（原计划 4） | **已验证**：真实 EEGLAB 2026.1.0 运行；幅度差最大 0.393 µV，潜伏期 5/8 一致 |
| 半合成验证完整性 | 03-validation.md 2.1 | `tests/test_validation_semisynthetic.py::test_validation_records_injection_truth`<br>`::test_validation_reports_false_positives_openly`<br>`::test_validation_subprocess_limits_openblas_threads` | `scripts/semisynthetic_validation.py` | 2 | **已验证**：注入真值完整、假阳性公开、子进程线程受限 |
| 参数扰动稳健性 | 03-validation.md 2.3 | `tests/test_validation_robustness.py::test_param_perturbation_sensitivity` | `src/validation/` | 2–4 | 未实现 |
| DV-02/03/04 DL 对照 | 06-deep-learning.md 3.1 | `tests/test_dl_validation.py::test_dv02_denoise_correlation`<br>`::test_dv03_denoise_rmse`<br>`::test_dv04_unseen_artifact_behavior` | `src/dl/`、`src/validation/` | 5 | 未实现（目标占位） |

## 4. 骨架与基础设施（阶段 0，已交付）

| 项 | 规范文件 | 测试 | 模块/文件 | 状态 |
| --- | --- | --- | --- | --- |
| 配置管理 | 02-pipeline.md 第 6 节 | `tests/test_skeleton.py::test_skeleton_config_loads_required_sections`<br>`::test_skeleton_config_missing_key_raises`<br>`::test_skeleton_config_missing_file_raises`<br>`::test_skeleton_seed_has_single_source`<br>`::test_skeleton_snapshot_is_independent`<br>`::test_skeleton_thresholds_flagged_uncalibrated` | `src/core/config.py`、`config/default.yaml` | **已验证**（7 项中的 6 项，实际运行通过） |
| 日志 | 02-pipeline.md 第 0 节 | `tests/test_skeleton.py::test_skeleton_logging_setup_writes_file` | `src/core/logging_setup.py` | **已验证** |
| 数据获取与校验 | 01-requirements.md FR-01 | `tests/test_data_availability.py::test_fr01_dataset_available_and_readable` | `scripts/fetch_test_data.py`、`scripts/test_data_manifest.json` | 见第 6 节实测记录 |
| 依赖锁定 | 00-constitution.md P2 | 由环境重建验证（阶段 3 复现包测试覆盖） | `requirements.in`、`requirements.lock.txt` | **已生成**（63 个包，Python 3.12.16） |

## 5. 验收清单映射（计划书 8.3）

| 验收项 | 对应测试 | 状态 |
| --- | --- | --- |
| 所有 P0 需求验收标准通过 | FR-01/02/03/04/06/07/08/09/10 全部测试 | 未实现 |
| 默认配置下两个测试数据集均能生成完整报告 | `test_fr03_default_pipeline_runs_unattended` + `test_fr08_report_sections_complete`（EDF 与 SET 各参数化一次） | 未实现（「完整报告」定义待决 OI-06） |
| 复现包在干净环境重跑，指标一致 | `test_fr10_clean_env_rerun_consistent` | 未实现（容差待决 OI-12） |
| 半合成验证结果已写入规范和报告 | `test_v01`~`test_v04` + 03-validation.md 变更记录 | 未实现 |
| 所有解读句子可追溯到规则编号和证据数值 | `test_fr09_every_sentence_has_rule_and_evidence` | 未实现 |
| 启用 DL 时与经典方法对照结果已写入规范和报告 | `test_fr12_side_by_side_report`、`test_dv02`~`test_dv04` | 未实现 |

## 6. 阶段 0 实测记录

| 项 | 实测结果 | 证据 |
| --- | --- | --- |
| Python 解释器 | 项目 venv 使用 CPython 3.12.16（uv 管理）；本机另有 3.13.14 与 3.15.0 | `uv venv --python 3.12 .venv` 输出 |
| 核心栈导入 | mne 1.13.2 / numpy 2.5.5 / scipy 1.18.1 / matplotlib 3.11.2 / pandas 3.1.1 / streamlit 1.67.0 / specparam 2.0.0rc7 / mne-icalabel 0.10.0 全部导入成功 | venv 内 import 实测 |
| ICLabel 后端 | onnxruntime 1.32.0、scikit-learn 1.9.1、python-picard 0.8.2 已装 | `uv pip install "mne-icalabel[onnx,ica]"` 输出 |
| specparam 稳定版 | **不存在**，PyPI 仅 2.0.0rc0–rc7 | PyPI JSON API 实测 |
| 骨架测试 | 7 passed in 0.05s | `pytest tests/test_skeleton.py -q` |
| 数据下载与读取 | 见 `scripts/test_data_manifest.json` 与数据可用性测试运行结果 | 阶段 0 数据脚本实测 |

### 6.1 阶段 1 实测记录

| 项 | 实测结果 | 证据 |
| --- | --- | --- |
| 全量测试 | **68 passed, 0 failed**（41.18 s） | `pytest -q` |
| 默认配置无人工干预跑通 | PhysioNet S001R01 6.82 s / S001R04 12.15 s / EEGLAB 4.49 s，各 11 条步骤记录 | `scripts/calibrate_defaults.py` → `outputs/calibration_stage1.json` |
| 步骤记录字段齐全 | 14 字段全部存在，非 ok 状态均带 reason | `test_fr03_step_record_fields_complete`（两数据集参数化） |
| 同输入同配置两次运行一致 | 哈希 + 指标 + 参数逐项相同 | `test_fr03_reproducible_two_runs` |
| 降级路径 | 无事件 / 已分段 / 无电极位置 / 通道很少 / 文件损坏 / 格式不支持 / 空文件 / 超大小 / 陷波≥Nyquist / 非法参数 全部有测试且通过 | FR-01/02/03/11 测试文件 |
| ICLabel 默认路径 | 两数据集均成功；剔除成分概率 0.929–0.997 | 校准 JSON `ic_rejected` |
| 参数校准 | `reject_peak_to_peak_uv` 150 → 250（阶段 1 当时依据单记录 p90 250.8 µV；已由 6 被试合并校准取代，见 6.2 与 03-validation 3.1.1） | 02-pipeline.md 第 8.2 节 |
| 新增测试依赖 | eeglabio 0.1.4、edfio 0.4.18（导出夹具用）；锁文件 66 包 | `requirements.lock.txt` |

### 6.2 阶段 2 实测记录

| 项 | 实测结果 | 证据 |
| --- | --- | --- |
| 全量测试 | **105 passed, 0 failed**（64.69 s） | `pytest -q` |
| 指标覆盖 | **18/18**，评级分布（EEGLAB）green 11 / yellow 3 / red 0 / info 3 / unavailable 1 | `test_fr07_metrics_cover_all_steps` |
| 多被试校准 | 6 被试 × R01/R04 = 12 个 PhysioNet 文件 + EEGLAB = 13 文件，总 107.6 s，单文件最长 28.8 s | `outputs/calibration_multisubject.json` |
| reject 250 复核 | 合并 328 epochs（13 文件），p90=194.2 µV；250 µV 合并保留 96.55%、最差被试 89.66% → **升级为 6 被试校准** | 03-validation.md 3.1.1 |
| 半合成验证 | V-01 **1.0000 达标**；V-02 **0.7500**、V-03 **0.5019**、V-04 **3.2113×** 均**未达标** | `outputs/semisynthetic_validation.json` |
| 未达标归因 | 漏检 Oz 的 RMSE 4.158e-4 V，是次高通道的 18 倍；排除注入坏道后降至 0.66× 干净标准差 | 03-validation.md 2.1.1，OI-27 |
| EEGLAB 交叉验证 | MATLAB R2025b + EEGLAB 2026.1.0 真实运行；8 对：幅度差最大 0.393 µV、均值 0.192 µV；潜伏期 5/8 完全一致 | `outputs/reference_comparison.json` |
| 真实已分段数据 | `eeglab_data_epochs_ica.set` 80 epochs / 32 ch / 128 Hz，sha256 8aa47f3d… | `scripts/add_local_eeglab_samples.py` |
| 5 项指标低于占位阈值 | M-HC-03、M-ICA-05、M-PSD-02、M-ERP-01、M-ERP-02 —— **如实标红/黄，未降阈值** | 03-validation.md 3.1.3 |

### 6.3 审查 01 修复后实测（2026-11-27）

| 项 | 实测结果 | 证据 |
| --- | --- | --- |
| 全量测试 | **201 passed, 0 failed**（118.10 s），无额外环境变量；含干净环境复现测试） | `pytest -q` |
| 批次 A（S1/S3/M1/M11/M12 + 8 项脆弱输入探针） | 122 passed | 提交 3b17c01…47a81c6 |
| 批次 B（S2 补 S006R04 重跑） | 6 被试 13 文件、328 epochs；p90 194.2 µV；250 µV 保留 96.55% / 最差 89.66% | `outputs/calibration_multisubject.json` |
| 文档一致性 | 矩阵测试名存在、规则数 25、config 逐项校准标记、禁用词/模板/条件式登记一致 | `tests/test_nfr04_docs_consistency.py` 6 项 |

### 6.4 阶段 3 实测（2026-11-27）

| 项 | 实测结果 | 证据 |
| --- | --- | --- |
| 界面 | AppTest 上传→分析→导出端到端、开关关闭不渲染 | `tests/test_fr06_transparency.py` 8 项 |
| 解读 | 25 条规则逐条测试 + 框架 9 项 | `tests/test_fr09_rules.py`、`tests/test_fr09_interpret.py` |
| 报告 | 8 章节、数值交叉校验、篡改即失败、PDF `%PDF` | `tests/test_fr08_report.py` 6 项 |
| 示例报告 | EEGLAB HTML 943 KB / PDF 718 KB；PhysioNet HTML 1379 KB / PDF 1029 KB | `scripts/demo_stage3.py`（产物 `outputs/demo/`，不入库） |
| 复现包 | 4 项测试；干净 venv 从 lock 安装后重跑，指标相对误差 ≤ 1e-6、解读文本完全一致（50 s） | `tests/test_fr10_repro.py` |

## 7. 变更记录

| 日期 | 版本 | 变更 | 原因 | 影响范围 |
| --- | --- | --- | --- | --- |
| 2026-11-26 | v1.0 | 建立 FR-01~13、NFR-01~04、工具验证、骨架、验收清单五张映射表，无空行 | 阶段 0 完成标准 | 全部后续阶段 |
| 2026-11-26 | v1.1 | FR-01 行补 3 个规范化/EOG 测试名并更新状态；FR-11 规范引用改为 02-pipeline 1.5；修正 FR-13 行重复路径笔误；第 6 节补阶段 0 实测记录 | 与 01-requirements v1.1、02-pipeline v1.1 同步；stage-check 追溯检查 | FR-01、FR-11、FR-13 行；矩阵仍无空行（48 行 0 空格，实测） |
| 2026-11-26 | v1.2 | FR-01/02/03 状态改为已验证并补实际测试名；FR-11、NFR-03、NFR-04 改为部分已验证；新增 6.1 阶段 1 实测记录 | 阶段 1 实现完成，52 项测试实际通过 | FR-01/02/03/11、NFR-03/04；矩阵无空行 |
| 2026-11-26 | v2.0 | 落实裁决后同步：FR-02 补两口径测试（8 项）、FR-03 补方差口径与已分段整链测试（29 项）、FR-04 新增 fooof 适配器 4 项并改为部分已验证、FR-07 指标数 17→18；6.1 全量测试更新为 68 passed | 用户 7 项裁决 + 计划书 v0.2 变更；代码与测试同步后重跑 | FR-02/03/04/07；矩阵无空行 |
| 2026-11-26 | v3.0 | FR-04/05/07 改为已验证；V-01~V-04 与参考对照改为已验证并写入实测值（含 3 项未达标）；新增 6.2 阶段 2 实测记录（105 passed、6 被试校准、reject 复核、交叉验证） | 阶段 2 实现与验证完成，全部数值来自实际运行 | FR-04/05/07、工具验证 5 行；矩阵无空行 |
| 2026-11-27 | v3.1 | 补审查 01 批次 A 新增的测试名与实测项数：FR-01 9 项、FR-02 12 项、FR-03 35 项、FR-11 14 项；全量测试 122 passed | 修复 S1/S3/M1/M11/M12 并固化 8 项脆弱输入探针，按总则维护矩阵 | FR-01/02/03/11 行；矩阵无空行 |
| 2026-11-27 | v3.2 | 审查 01 M2/M3：以 `pytest --collect-only` 122 项为准同步——删除不存在的 `test_fr07_rag_rating_and_thresholds`，补齐 FR-03/04/05/07/参考对照/半合成完整性测试名；FR-04 改为已验证 12 项；FR-09 规则数 20→25 并改 `test_rule_lim_07`；NFR-03/04 的计划测试改为「计划（阶段 4）」标注；新增测试名登记规则 | 审查 01 M2 指出矩阵登记不存在测试、漏登新测试、FR-04 状态过期；M3 指出规则数三方不一致 | FR-03/04/05/07/09、NFR-03/04、工具验证表；矩阵无空行 |
| 2026-11-27 | v3.3 | 审查 01 第 7 项：新增 `tests/test_nfr04_docs_consistency.py` 3 项（矩阵测试名存在性、规则数一致、config 校准标记一致），登记到 NFR-04 行；新增 6.3 修复后实测记录（125 passed） | 使文档漂移由测试拦截，而不是靠人工复查 | NFR-04 行、6.3、全量计数 |
| 2026-11-27 | v3.4 | 审查 01 批次 C M4：新增禁用词一致性与规则模板禁用词扫描 2 项测试，登记到 NFR-04 行（文档一致性共 5 项） | R-LIM-01 旧模板含禁用词「诊断」；改为「不用于临床判断」并加测试防回归 | NFR-04 行；矩阵无空行 |
| 2026-11-27 | v3.5 | 审查 01 批次 C M5：FR-07 增补 2 项端点测试（逐指标 g/y、M-HC-02 黄档=2），状态 9→11 项 | M-HC-02 黄档上限改为 2，统一区间语义后需逐指标守卫端点 | FR-07 行；矩阵无空行 |
| 2026-11-27 | v3.6 | 审查 01 批次 C M8：FR-02 增补有效时长 config 生效测试，状态 12→13 项 | 0.5 硬编码移入 config，需测试证明参数生效 | FR-02 行；矩阵无空行 |
| 2026-11-27 | v3.7 | 审查 01 批次 C M9：FR-03 增补 z 阈值专家模式生效测试，状态 35→36 项 | 删除死参数 preprocess.bads.z_threshold 后需证明阈值改动确实影响 S05 | FR-03 行；矩阵无空行 |
| 2026-11-27 | v3.8 | 审查 01 批次 C M10：FR-05 增补已分段输入基线施加与超范围降级测试，状态 8→10 项 | 已分段输入此前未施加基线且 params 列基线窗 | FR-05 行；矩阵无空行 |
| 2026-11-27 | v3.9 | 审查 01 批次 C L12 与端点参数化：FR-07 状态 11→25 项（逐指标 15 个端点用例）；6.3 全量更新为 147 passed；文档一致性 5 项 | 端点测试改为逐指标参数化，失败可定位到具体指标；L12 仅规范口径无新增测试 | FR-07 行、6.3；矩阵无空行 |
| 2026-11-27 | v3.10 | 审查 01 批次 D L9：NFR-04 文档一致性增补条件式禁用词登记校验（6 项） | config 新增 conditional_forbidden 机制，需防漂移 | NFR-04 行；矩阵无空行 |
| 2026-11-27 | v3.11 | 审查 01 批次 D L10：FR-04 增补已分段输入截断未知测试，状态 12→13 项 | 已分段输入不得套用 config 低通结论 | FR-04 行；矩阵无空行 |
| 2026-11-27 | v3.12 | 批次 D 收尾：全量 149 passed（L9 一致性 +1、L10 频谱 +1）；L5/L6/L7 文档字符串与章节修正 | 审查 01 批次 D 完成 | 6.3、NFR-04/FR-04 已在上两条登记；矩阵无空行 |
| 2026-11-27 | v3.13 | 复核遗留 R1：6.1 阶段 1 参数校准行标注「单记录 p90 250.8 µV，已由 6 被试合并校准取代」 | 全局搜索残留旧口径，避免与 6 被试标签混写 | 6.1 一行；矩阵无空行，测试名未变 |
| 2026-11-27 | v3.14 | 阶段 3 FR-09：登记 9 项框架测试 + 25 项逐规则测试，状态改为已验证 | 规则引擎实现并实测通过 | FR-09 行；矩阵无空行 |
| 2026-11-27 | v3.15 | 阶段 3 FR-08：登记 6 项报告测试（含 PDF 与无 ERP 分支），状态改为已验证 | OI-11 处置为 xhtml2pdf；报告与 PDF 实测通过 | FR-08 行；矩阵无空行 |
| 2026-11-27 | v3.16 | 阶段 3 FR-10：复现包 4 项测试登记并改为已验证（干净 venv 实测通过） | FR-10 验收要求干净环境重跑一致 | FR-10 行；矩阵无空行 |
| 2026-11-27 | v3.17 | 阶段 3 FR-06：界面 7 项测试登记并改为已验证（含 AppTest 端到端） | Streamlit 界面实现并实测 | FR-06 行；矩阵无空行 |
| 2026-11-27 | v3.18 | 阶段 3 收尾：新增 6.4 实测（界面/解读/报告/复现包/示例报告）；FR-06 增补 UI 层开关关闭测试（8 项）；全量 201 passed | 阶段 3 完成 | 6.3/6.4；矩阵无空行 |