# 追溯矩阵

版本 v3.41 ｜ 日期 2026-11-29 ｜ 要求来源：计划书 8.1 / 8.2 ｜ 规则：**矩阵不得留空行**，每行必须有规范、测试名、模块。

**测试名登记规则**：状态含「已验证 / 部分已验证」的行，登记的 node ID 必须在 `pytest --collect-only` 中存在（测试 `test_nfr04_matrix_test_names_exist` 守卫）；状态为「未实现」的行，测试名为计划项，以「计划（阶段 N）」标注，不参与存在性校验。

状态含义：`未实现` = 规范已定稿但代码未写；`未验证` = 已实现但未跑通验收；`已验证` = 测试实际运行通过；`skip(待决)` = 依赖或验收目标待用户裁决。
**截至 2026-11-29（v1.2 维护版）：FR-01~FR-11、NFR-01~04 已验证；FR-12 部分已验证；FR-13 未实现，阶段 5 按可选规划暂缓。**

---

## 1. 功能需求 FR-01 ~ FR-13

| 需求 | 优先级 | 规范文件 | 测试（文件::用例） | 模块 | 阶段 | 状态 |
| --- | --- | --- | --- | --- | --- | --- |
| FR-01 | P0 | 01-requirements.md#FR-01；02-pipeline.md 第 1 节 | `tests/test_fr01_io.py::test_fr01_read_physionet_edf`<br>`::test_fr01_read_eeglab_set`<br>`::test_fr01_unsupported_format_message`<br>`::test_fr01_set_missing_fdt_message`<br>`::test_fr01_epoched_set_flag`<br>`::test_fr01_channel_name_normalization`<br>`::test_fr01_montage_after_normalization`<br>`::test_fr01_eog_channels_identified`<br>`::test_fr01_edf_with_only_bad_acq_skip_annotation_reads_as_no_events`<br>`tests/test_fr01_reading.py::test_fr01_extended_formats_full_flow`（4 格式参数化）<br>`::test_fr01_nonterminal_eog_full_flow`<br>`::test_fr01_brainvision_eeg_auto_switch`<br>`::test_fr01_bdf_status_channel_events`<br>`::test_fr01_neuracle_bdf_pair_upload_and_merge`<br>`::test_fr01_neuracle_bdf_event_time_alignment`<br>`::test_fr01_neuracle_bdf_full_flow_report_bundle`<br>`::test_fr01_drop_channels_applied_missing_and_report`<br>`::test_fr01_drop_channels_too_few_raises`<br>`::test_fr01_drop_channels_empty_is_noop`<br>`::test_fr01_drop_channels_missing_is_ignored`<br>`::test_fr01_brainvision_companions_in_manifest`<br>`::test_fr01_corrupt_bdf_readable_error`<br>`::test_fr01_gdf_cnt_dispatch_pipeline`（2 格式参数化）<br>`::test_fr01_streamlit_brainvision_multiupload`<br>`tests/test_data_availability.py::test_fr01_dataset_available_and_readable`（4 文件参数化）<br>`tests/test_data_availability.py::test_fr01_fetch_script_verify_only_does_not_write_manifest` | `src/reading/loader.py`、`src/ui/app.py` | 1 | **已验证**（FR-01 文件测试 28 项 + 数据可用性 5 项通过）；EDF/BDF/SET/BrainVision/FIF/GDF/CNT 分发；BDF Status 回退；Neuracle 双 BDF 事件合并/时间校准；drop_channels 剔除/忽略/不足/默认空；非末尾 EOG 64 通道全流程不越界；`--verify-only` 只读 |
| FR-02 | P0 | 01-requirements.md#FR-02；02-pipeline.md 第 2 节；03-validation.md 1.1 | `tests/test_fr02_healthcheck.py::test_fr02_healthcheck_fields_complete`<br>`::test_fr02_detect_flat_channel`<br>`::test_fr02_detect_noisy_channel`<br>`::test_fr02_no_events_summary`<br>`::test_fr02_healthcheck_does_not_modify_data`<br>`::test_fr02_few_channels_degraded`<br>`::test_fr02_raw_screen_not_rated`<br>`::test_fr02_two_calibers_named_and_distinguished`<br>`::test_fr02_mhc03_unavailable_when_fewer_than_three_channels`（1/2 通道参数化）<br>`::test_fr02_mhc03_unavailable_when_variances_equal`<br>`::test_fr02_epoched_summary_uncomputed_fields_none`<br>`::test_fr02_epoched_m_hc_04_matches_summary`<br>`::test_fr02_effective_duration_uses_configured_flat_fraction` | `src/healthcheck/checks.py` | 1 | **已验证**（14 项通过）；初筛不评级，M-HC-01 在 S05；M-HC-03 不可用时返回 None 并标 unavailable |
| FR-03 | P0 | 01-requirements.md#FR-03；02-pipeline.md 第 3 节 | `tests/test_fr03_preprocess.py::test_fr03_default_pipeline_runs_unattended`<br>`::test_fr03_filter_and_notch`<br>`::test_fr03_bad_channel_interpolate`<br>`::test_fr03_rereference_average`<br>`::test_fr03_ica_artifact_removal`<br>`::test_fr03_epoching`<br>`::test_fr03_duplicate_event_samples_policy`（drop/merge 参数化）<br>`::test_fr03_invalid_event_repeated_policy`<br>`::test_fr03_all_epochs_rejected_s11_degraded_figure`<br>`::test_fr03_single_empty_condition_erp_skips_average`<br>`::test_fr03_expert_mode_param_override`<br>`::test_fr03_skip_epoch_when_no_events`<br>`::test_fr03_skip_epoch_when_already_epoched`<br>`::test_fr03_invalid_param_rejected`<br>`::test_fr03_invalid_param_above_nyquist`<br>`::test_fr03_notch_disabled_above_nyquist`<br>`::test_fr03_interpolate_degraded_without_montage`<br>`::test_fr03_ica_fallback_without_montage`<br>`::test_fr03_ica_fallback_when_few_channels`<br>`::test_fr03_ica_skipped_when_too_few_channels`<br>`::test_fr03_step_record_fields_complete`（两数据集参数化）<br>`::test_fr03_steps_do_not_mutate_input`<br>`::test_fr03_reproducible_two_runs`<br>`::test_fr03_expert_mode_override_every_step`（7 个参数点参数化，覆盖 S03/S04/S05/S08/S09/S11）<br>`::test_fr03_ica_variance_caliber_not_correlation`<br>`::test_fr03_ica_no_eog_marks_limitation`<br>`::test_fr03_epoched_input_skips_whole_preprocess_chain`<br>`::test_fr03_all_channels_bad_degrades_without_crash`<br>`::test_fr03_single_flat_channel_degrades_without_crash`<br>`::test_fr03_independent_noise_all_low_correlation_degrades`<br>`::test_fr03_real_epoched_set_analysis_still_runs`<br>`::test_fr03_expert_mode_z_threshold_effective`<br>`::test_fr03_invalid_ica_components`<br>`::test_fr03_invalid_epoch_window_and_reject`<br>`::test_fr03_invalid_ic_threshold`<br>`::test_fr03_invalid_other_step_params` | `src/preprocess/`（filters / bads / reference / epoch / ica）、`src/core/step_record.py`、`src/core/pipeline.py` | 1 | **已验证**（45 项通过）；全通道判坏时 S05/S06/S07 降级、S08 skipped、S12 degraded；已分段输入按 OI-24 裁决整链不预处理；同采样点重复事件 drop/merge 显式记录；整体空 Epochs 与单条件空不崩溃 |
| FR-04 | P0 | 01-requirements.md#FR-04；02-pipeline.md 第 4 节 | `tests/test_fr04_spectrum.py::test_fr04_psd_shape_and_values`<br>`::test_fr04_five_band_power_table`<br>`::test_fr04_band_topomap`<br>`::test_fr04_band_definitions_in_report`<br>`::test_fr04_topomap_unavailable_without_montage`<br>`::test_fr04_gamma_truncation_flagged`<br>`::test_fr04_supports_epochs_input`<br>`::test_fr04_aperiodic_fit_uses_adapter_backend`<br>`::test_fr04_epoched_input_truncation_unknown`<br>`::test_fr04_s12_record_contains_report_sources`<br>`tests/test_fr04_spectral_param.py::test_fr04_spectral_param_backend_is_fooof`<br>`::test_fr04_spectral_param_adapter_fits_real_psd`<br>`::test_fr04_spectral_param_adapter_reports_unavailable_on_flat_spectrum`<br>`::test_fr04_spectral_param_adapter_rejects_empty_input`<br>`tests/test_fr04_spectrum.py::test_fr04_zero_total_relative_unavailable`<br>`tests/test_fr04_spectrum.py::test_fr04_remaining_bad_channel_psd_alignment` | `src/analysis/spectrum.py`、`src/analysis/spectral_param.py`（适配器已交付） | 2 | **已验证**（16 项通过：频谱 12 + 适配器 4）；gamma 30–40，支持 Raw 与 Epochs；零总功率相对功率不可用；残留坏道 PSD/通道名/拟合同源 |
| FR-05 | P1 | 01-requirements.md#FR-05；02-pipeline.md 第 5 节；03-validation.md 1.7 | `tests/test_fr05_erp.py::test_fr05_condition_average_and_baseline`<br>`::test_fr05_peak_and_latency`<br>`::test_fr05_disabled_when_no_events`<br>`::test_fr05_refuse_when_trials_below_min`<br>`::test_fr05_sme_matches_standard_error_definition`<br>`::test_fr05_split_half_needs_four_trials`<br>`::test_fr05_split_half_is_uncentered_correlation`<br>`::test_fr05_metrics_present`<br>`::test_fr05_epoched_input_baseline_applied_from_config`<br>`::test_fr05_baseline_outside_epochs_not_applied`<br>`::test_fr05_raw_baseline_source_is_tool_applied`<br>`::test_fr05_per_condition_metrics_and_mean`<br>`::test_fr05_event_semantics` | `src/analysis/erp.py` | 2 | **已验证**（13 项通过）；SME 与分半信度口径有独立复算比对 |
| FR-06 | P0 | 01-requirements.md#FR-06；05-ui-report.md 第 1 节 | `tests/test_fr06_transparency.py::test_fr06_toggle_off_renders_nothing`<br>`::test_fr06_toggle_on_before_after_figures`<br>`::test_fr06_log_contains_name_params_rationale`<br>`::test_fr06_novice_hides_param_controls`<br>`::test_fr06_expert_allows_param_edit`<br>`::test_fr06_streamlit_app_smoke`<br>`::test_fr06_streamlit_end_to_end`<br>`::test_fr06_streamlit_toggles_off_hide_sections`<br>`::test_fr06_expert_controls_cover_all_steps`<br>`::test_fr06_invalid_expert_param_shows_readable_error`<br>`::test_fr06_all_flat_streamlit_exports`<br>`::test_fr06_readable_overview_and_metric_tables`<br>`::test_fr06_streamlit_toolbar_config`<br>`::test_fr06_full_spectrum_and_erp_rows_are_not_truncated`<br>`::test_fr06_streamlit_full_data_tables_render`<br>`::test_fr06_upload_entry_selection_and_companion_messages`<br>`::test_fr06_multichannel_comparison_annotation`<br>`::test_fr06_drop_channel_helpers`<br>`::test_fr06_comparison_color_hierarchy`<br>`::test_fr06_background_theme_assets_and_css`<br>`tests/test_fr06_interactive.py::test_fr06_interactive_alignment_uses_common_channel_names`<br>`::test_fr06_interactive_minmax_preserves_spikes`<br>`::test_fr06_interactive_short_single_channel_does_not_crash`<br>`::test_fr06_interactive_component_contract_and_no_external_assets`<br>`::test_fr06_interactive_payload_estimate_62x440`<br>`::test_fr06_interactive_capture_step_raws`<br>`::test_fr06_image_lightbox_contract`<br>`::test_fr06_interactive_dc_removal_and_difference_metadata`<br>`::test_fr06_interactive_robust_quantization_all_nonflat_channels`<br>`tests/test_fr06_transparency.py::test_fr06_opacity_sliders_render_and_apply` | `src/ui/` | 3 | **已验证**（30 项通过；S03–S13 图表非空、专家全参数映射与剔除电极控件、UI 可读错误、全平坦两类导出、中文表格、工具栏配置、全量频谱/ERP/规则表格、多文件主入口与多通道抽样标注、稳健量化/平坦标记/窗口去直流/配色层级）；AppTest 端到端实测 |
| FR-07 | P0 | 01-requirements.md#FR-07；03-validation.md 第 1 节 | `tests/test_fr07_metrics.py::test_fr07_metrics_cover_all_steps`<br>`::test_fr07_every_row_shows_value_threshold_rating`<br>`::test_fr07_rag_rating_boundaries`<br>`::test_fr07_unavailable_metric_not_faked`<br>`::test_fr07_informational_metrics_not_rated`<br>`::test_fr07_thresholds_flagged_uncalibrated`<br>`::test_fr07_no_single_blackbox_score`<br>`::test_fr07_m_hc_01_comes_from_interpolation_caliber`<br>`::test_fr07_coverage_on_physionet`<br>`::test_fr07_rating_boundaries_for_every_metric`<br>`::test_fr07_m_hc_02_yellow_upper_bound_is_two`<br>`::test_fr07_epoched_m_hc_04_rated_and_r_hc_02_consistent`<br>`::test_fr07_erp_metrics_labeled_cross_condition_mean` | `src/metrics/rating.py`、`src/metrics/values.py` | 2 | **已验证**（27 项通过，含逐指标端点参数化）：18 项全覆盖 + 红黄绿 + 取值/阈值展示，无黑箱总分。**5 项指标实测低于占位阈值，如实标红/黄，未降阈值**（03-validation 3.1.3） |
| FR-08 | P0 | 01-requirements.md#FR-08；05-ui-report.md 第 2 节 | `tests/test_fr08_report.py::test_fr08_report_sections_complete`<br>`::test_fr08_report_numbers_match_step_record`<br>`::test_fr08_report_fails_on_mismatch`<br>`::test_fr08_limitations_section_present`<br>`::test_fr08_html_print_layout`<br>`::test_fr08_report_without_erp_section_noted`<br>`::test_fr08_erp_baseline_and_event_semantics_noted`<br>`::test_fr08_required_sections_content`<br>`::test_fr08_report_fails_on_section_tamper`<br>`::test_fr08_report_fails_when_metric_source_is_none`<br>`::test_fr08_interpretation_and_limitations_separated`<br>`::test_fr08_iclabel_disclosure_in_report`<br>`::test_fr08_audit_chain_records`<br>`::test_fr08_inplace_erp_peak_tamper_fails`<br>`::test_fr08_inplace_exponent_tamper_fails`<br>`::test_fr08_inplace_band_absolute_tamper_fails`<br>`::test_fr08_inplace_band_relative_tamper_fails`<br>`::test_fr08_epoched_health_note`<br>`::test_fr08_preprocess_labels_are_contextual`<br>`::test_fr08_semisynthetic_summary_in_limitations`<br>`::test_fr08_full_spectrum_and_erp_details` | `src/export/report.py`、`src/export/templates/` | 3 | **已验证**（21 项通过；含 S15/S16 审计链、4 项原地篡改、已分段 M-HC-04 注记、上下文标签、工具基准摘要、逐通道频谱/全部 ERP 峰值与本地灯箱）；8 章节、数值交叉校验、HTML 打印均实测；后端 PDF 已移除 |
| FR-09 | P0 | 01-requirements.md#FR-09；04-interpretation.md 全文 | `tests/test_fr09_interpret.py::test_fr09_every_sentence_has_rule_and_evidence`<br>`::test_fr09_refuse_when_insufficient_data`<br>`::test_fr09_erp_skipped_outputs_refusal`<br>`::test_fr09_forbidden_words_absent`<br>`::test_fr09_forbidden_check_is_strict`<br>`::test_fr09_conditional_forbidden_semantics`<br>`::test_fr09_numbers_only_from_step_record`<br>`::test_fr09_deterministic_output`<br>`::test_fr09_engine_uses_copy_safe_config`<br>`::test_fr09_evidence_paths_resolve`<br>`::test_fr09_interpret_step_record`<br>`tests/test_fr09_rules.py::test_rule_hc_01`<br>`::test_rule_hc_02`<br>`::test_rule_fil_01`<br>`::test_rule_bad_01`<br>`::test_rule_ica_01`<br>`::test_rule_ica_02`<br>`::test_rule_ica_03`<br>`::test_rule_ica_04`<br>`::test_rule_epo_01`<br>`::test_rule_psd_01`<br>`::test_rule_psd_02`<br>`::test_rule_psd_03`<br>`::test_rule_erp_01`<br>`::test_rule_erp_02`<br>`::test_rule_erp_03`<br>`::test_rule_erp_04`<br>`::test_rule_erp_05`<br>`::test_rule_erp_02_condition_red_but_mean_not_red`<br>`::test_rule_dl_01`<br>`::test_rule_dl_02`<br>`::test_rule_lim_01`<br>`::test_rule_lim_02`<br>`::test_rule_lim_03`<br>`::test_rule_lim_04`<br>`::test_rule_lim_05`<br>`::test_rule_lim_06`<br>`::test_rule_lim_07`<br>`::test_rule_lim_05_requires_denoise_record` | `src/interpret/` | 3 | **已验证**（39 项通过：框架 11 + 逐规则用例 26 + 1 边界 + 1 L5 触发用例）；其中 24 条规则已实现，R-DL-01/02 为阶段 5 占位（仅断言不输出）；证据路径运行时校验 |
| FR-10 | P0 | 01-requirements.md#FR-10；05-ui-report.md 第 3 节 | `tests/test_fr10_repro.py::test_fr10_repro_bundle_contents`<br>`::test_fr10_input_hash_recorded`<br>`::test_fr10_dependency_mismatch_stops`<br>`::test_fr10_input_source_for_public_dataset`<br>`::test_fr10_fetch_input_local_and_check`<br>`::test_fr10_fetch_input_downloads_and_verifies`<br>`::test_fr10_no_machine_paths_in_bundle`<br>`::test_fr10_isolated_clean_env_rerun_consistent`<br>`::test_fr10_manifest_audit_chain`<br>`::test_fr10_manifest_dl_weights`<br>`::test_fr10_manifest_dl_weights_not_used`<br>`::test_fr10_manifest_software_identity` | `src/export/repro.py` | 3 | **已验证**（12 项通过；manifest S01–S16 + S17 返回值 + dl_weights/not_used + project_version/git_commit）：隔离目录从包内 lock 安装并重跑，指标相对误差 ≤ 1e-6、解读文本一致；lock 与包内文件无本机路径；容差仍为占位（OI-12） |
| FR-11 | P1 | 01-requirements.md#FR-11；02-pipeline.md 1.5 | `tests/test_fr11_input_limits.py::test_fr11_file_size_limit_message`<br>`::test_fr11_corrupt_file_message`<br>`::test_fr11_empty_file_message`<br>`::test_fr11_non_ascii_path`<br>`::test_fr11_missing_file_message`<br>`::test_fr11_unsupported_extension_lists_supported`<br>`tests/test_fr11_fragile_inputs.py::test_fr11_probe_empty_file_readable_error`<br>`::test_fr11_probe_single_channel_runs`<br>`::test_fr11_probe_single_channel_flat_runs`<br>`::test_fr11_probe_very_short_set_runs`<br>`::test_fr11_probe_very_short_edf_with_bad_acq_skip_runs`<br>`::test_fr11_probe_no_events_8_channels_runs`<br>`::test_fr11_probe_no_events_16_channels_runs`<br>`::test_fr11_probe_all_flat_runs`<br>`::test_fr11_streamlit_corrupt_file_readable_error`<br>`::test_fr11_all_flat_8ch_interpret_report`<br>`::test_fr11_no_events_8ch_all_bad_interpret_report`<br>`::test_fr11_all_epochs_rejected_interpret_report`<br>`::test_fr11_single_flat_channel_interpret_report`<br>`::test_fr11_duplicate_events_full_flow_report`<br>`::test_fr11_all_epochs_rejected_full_flow_bundle`<br>`::test_fr11_single_empty_condition_full_flow_bundle`<br>`::test_fr11_isolated_eeg_readable_error`<br>`::test_fr11_brainvision_vhdr_missing_eeg`<br>`::test_fr11_isolated_companion_files`<br>`::test_fr11_neuracle_evt_bdf_only_readable_error`<br>`::test_fr11_corrupt_bdf_gdf_cnt_readable_error`<br>`::test_fr11_streamlit_isolated_eeg_readable_error`<br>`::test_fr11_nonterminal_status_bad_full_flow`<br>`::test_fr11_expert_invalid_param_readable_error`（5 参数化） | `src/reading/loader.py`、`src/ui/app.py`、`src/analysis/spectrum.py`、`src/analysis/erp.py`、`src/interpret/engine.py` | 4 | **已验证（核心验收）**：6 项读取错误提示 + 28 项脆弱/非法参数/UI/解读报告探针通过（共 34 项）；四类脆弱输入均能生成拒绝解读与报告；非末尾 Status + 残留坏道 BDF 全流程不越界；重复/空条件/单独 evt.bdf/孤立 .eeg/.fdt/.vmrk/损坏 BDF/GDF/CNT 均有中文 InputError；200 MB 仍为占位（OI-13）；读取超时未实现（未验证） |
| FR-12 | P1 | 01-requirements.md#FR-12；06-deep-learning.md 第 1 节 | `tests/test_fr12_ic_methods.py::test_fr12_iclabel_default`<br>`::test_fr12_rule_method_switch`<br>`::test_fr12_fallback_without_montage`<br>`::test_fr12_model_name_and_version_recorded`<br>`::test_fr12_iclabel_fallback_8_to_15_channels`<br>`::test_fr12_iclabel_weight_pinned`<br>`::test_fr12_input_band_disclosed` | `src/preprocess/ica/` | 5 | **部分已验证**（7 项通过）：默认 ICLabel、规则法切换、8–15 通道降级、权重 SHA256 与输入频带披露；**并列对照 `test_fr12_side_by_side_report` 留阶段 5** |
| FR-13 | P2 | 01-requirements.md#FR-13；06-deep-learning.md 第 2 节 | `tests/test_fr13_dl_denoise.py::test_fr13_disabled_by_default`<br>`::test_fr13_before_after_comparison`<br>`::test_fr13_weight_hash_in_bundle`<br>`::test_fr13_auto_disable_on_mismatch` | `src/dl/` | 5 | 未实现（torch 未安装） |

## 2. 非功能需求

| 需求 | 规范文件 | 测试 | 模块 | 阶段 | 状态 |
| --- | --- | --- | --- | --- | --- |
| NFR-01 性能 | 01-requirements.md#NFR-01 | `tests/test_nfr01_performance.py::test_nfr01_default_pipeline_runtime` | `src/core/`（步骤记录 duration_s）、全流程 | 4 | **已验证**（约 13.3 s（两轮 13.33 / 13.81 s）；2026-11-28 复测 14.96 s；2026-11-29 复测 13.41 s / 12.93 s / 13.26 s / 14.24 s / 14.32 s；64 通道、186 s 拼接数据、含图表；上限 120 s，配置 `performance.max_runtime_s`） |
| NFR-02 可用性 | 01-requirements.md#NFR-02；05-ui-report.md 1.3 | `tests/test_nfr02_usability.py::test_nfr02_no_code_full_flow`<br>旁证：`tests/test_fr06_transparency.py::test_fr06_streamlit_end_to_end` | `src/ui/` | 4 | **已验证**：AppTest 上传→一键分析→体检/质量/解读/两类下载；默认初学者档，无需代码或参数编辑 |
| NFR-03 可复现 | 01-requirements.md#NFR-03；05-ui-report.md 3.2 | `tests/test_nfr03_reproducibility.py::test_nfr03_full_flow_two_runs`<br>`tests/test_fr03_preprocess.py::test_fr03_reproducible_two_runs`（阶段 1 步骤链） | `src/core/config.py`、`src/core/step_record.py`、`src/export/repro.py` | 4 | **已验证**：两次全流程步骤签名、指标表、解读文本与种子一致；容差仍为 OI-12 占位 |
| NFR-04 可维护 | 01-requirements.md#NFR-04；02-pipeline.md 第 0 节 | `tests/test_nfr04_maintainability.py::test_nfr04_steps_are_pure_functions`<br>`tests/test_fr03_preprocess.py::test_fr03_steps_do_not_mutate_input`<br>`tests/test_nfr04_docs_consistency.py::test_nfr04_matrix_test_names_exist`<br>`::test_nfr04_rule_count_matches_spec`<br>`::test_nfr04_config_calibration_flags_match_spec`<br>`::test_nfr04_forbidden_words_match_spec`<br>`::test_nfr04_rule_templates_avoid_forbidden_words`<br>`::test_nfr04_conditional_forbidden_words_match_spec` | 全部步骤模块 | 4 | **已验证**：S02–S13 逐步断言输入数据不变；文档一致性 6 项通过 |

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
| 数据获取与校验 | 01-requirements.md FR-01 | `tests/test_data_availability.py::test_fr01_dataset_available_and_readable`<br>`tests/test_data_availability.py::test_fr01_fetch_script_verify_only_does_not_write_manifest` | `scripts/fetch_test_data.py`、`scripts/test_data_manifest.json` | 见第 6 节实测记录 |
| 依赖锁定 | 00-constitution.md P2 | 由环境重建验证（阶段 3 复现包测试覆盖） | `requirements.in`、`requirements.lock.txt` | **已生成**（94 个第三方包，Python 3.12.16；不含本项目 editable 行） |

## 5. 验收清单映射（计划书 8.3）

| 验收项 | 对应测试 | 状态 |
| --- | --- | --- |
| 所有 P0 需求验收标准通过 | FR-01/02/03/04/06/07/08/09/10 全部测试 | **已验证**（2026-11-29）：全量 320 passed, 0 failed, 0 skipped（278.30 s）；P0 对应测试全部通过 |
| 默认配置下两个测试数据集均能生成完整报告 | `test_fr03_default_pipeline_runs_unattended` + `test_fr08_report_sections_complete`（EDF 与 SET 各参数化一次） | **已验证（报告可生成）**（阶段 4）：`scripts/demo_stage4.py` 实跑 SET 与 EDF 各生成 HTML 报告，另含无事件 EDF 路径；8 章节与交叉校验测试通过。OI-06（运动想象 ERP 语义）仍待裁决，不影响「报告可生成」验收 |
| 复现包在干净环境重跑，指标一致 | `test_fr10_isolated_clean_env_rerun_consistent` | **已验证**（隔离目录重跑；容差仍为占位 OI-12） |
| 半合成验证结果已写入规范和报告 | `test_v01`~`test_v04` + 03-validation.md 变更记录 | **部分完成**：V-01 达标；V-02/03/04 未达标（漏检 Oz，OI-27）；结果已写入规范和报告第 8 节工具基准摘要，但验收目标未全部达标 |
| 所有解读句子可追溯到规则编号和证据数值 | `test_fr09_every_sentence_has_rule_and_evidence` | **已验证（24 条已实现规则）**（审查 03 批次 2）：FR-09 39 项通过；R-DL-01/02 为阶段 5 占位 |
| 启用 DL 时与经典方法对照结果已写入规范和报告 | `test_fr12_side_by_side_report`、`test_dv02`~`test_dv04` | 未实现（阶段 5） |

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
| 全量测试 | **206 passed, 0 failed**（126.28 s），无额外环境变量；含隔离目录干净环境复现测试） | `pytest -q` |
| 批次 A（S1/S3/M1/M11/M12 + 8 项脆弱输入探针） | 122 passed | 提交 3b17c01…47a81c6 |
| 批次 B（S2 补 S006R04 重跑） | 6 被试 13 文件、328 epochs；p90 194.2 µV；250 µV 保留 96.55% / 最差 89.66% | `outputs/calibration_multisubject.json` |
| 文档一致性 | 矩阵测试名存在、规则数 25、config 逐项校准标记、禁用词/模板/条件式登记一致 | `tests/test_nfr04_docs_consistency.py` 6 项 |

### 6.4 阶段 3 实测（2026-11-27）

| 项 | 实测结果 | 证据 |
| --- | --- | --- |
| 界面 | AppTest 上传→分析→导出端到端、开关关闭不渲染 | `tests/test_fr06_transparency.py` 10 项 |
| 解读 | FR-09 共 38 项：框架 11 + 逐规则用例 26 + 1 边界；24 条已实现，R-DL-01/02 为阶段 5 占位 | `tests/test_fr09_rules.py`、`tests/test_fr09_interpret.py` |
| 报告 | 8 章节、数值交叉校验、篡改即失败、PDF `%PDF`、基线/事件语义注、已分段 M-HC-04 注记 | `tests/test_fr08_report.py` 18 项 |
| 示例报告 | EEGLAB HTML 1,264,731 B / PDF 1,047,870 B / 复现包 25,071 B；PhysioNet HTML 1,842,969 B / PDF 1,470,261 B / 复现包 38,107 B（2026-11-27 封版重新生成） | `scripts/demo_stage3.py`（产物 `outputs/demo/`，不入库） |
| 复现包 | 11 项测试；隔离目录从包内 lock 安装后重跑，指标相对误差 ≤ 1e-6、解读文本完全一致（27 s）；包内无本机路径；下载校验用本地 file:// 源实测；未调用 ICLabel 时 `dl_weights=not_used` | `tests/test_fr10_repro.py` |

### 6.5 审查 02 批次 2 实测（2026-11-27）

| 项 | 实测结果 | 证据 |
| --- | --- | --- |
| 全量测试 | **217 passed, 0 failed**（137.75 s，最终状态复跑） | `pytest -q` |
| M12 已分段输入 | `summary.effective_duration_s=239.375`，质量表 `M-HC-04=239.375`、评级 green，无 R-HC-02 拒绝句 | `eeglab_data_epochs_ica.set` 实跑 |
| EEGLAB rt/square | 顶层 `M-ERP-01=0.5813`（yellow）；单条件 rt `0.3418` 落红档 → R-ERP-05 拒绝；square `0.8209` 输出 R-ERP-03 肯定句 | `eeglab_data.set` 实跑 |
| 基线来源 | Raw 路径 `baseline_source=tool_applied`、`baseline_applied=[-0.2, 0.0]`；已分段输入同样为 `tool_applied` | S11/S13 记录与报告 |
| 事件语义 | Raw EEGLAB 识别为 `mixed_reaction_time`（rt 反应锁定、square 刺激锁定）；PhysioNet 识别为 `motor_imagery`（非刺激锁定） | `test_fr05_event_semantics`、报告第 5 节 |
| 证据路径 | `test_fr09_evidence_paths_resolve` 逐条校验 metric_id 合法且 field 解析值与 value 一致 | 框架 10 项 |
| S12/S13 记录 | S12 含五频段绝对/相对功率、逐通道 1/f 拟合与 alpha 峰；S13 含 per_condition 指标、峰值、事件语义、基线来源 | `test_fr04_s12_record_contains_report_sources`、`test_fr05_per_condition_metrics_and_mean` |

### 6.6 审查 02 批次 3 实测（2026-11-27）

| 项 | 实测结果 | 证据 |
| --- | --- | --- |
| 全量测试 | **233 passed, 0 failed**（最终状态复跑） | `pytest -q` |
| 报告实际生成 | EEGLAB HTML 946 KB / PDF 721 KB / 复现包 24 KB；PhysioNet R04 HTML 1381 KB / PDF 1032 KB / 复现包 37 KB；M1 必需字段 token 全部存在 | 临时目录实跑（未入库） |
| M2 篡改检测 | ERP 峰值、1/f exponent、频段绝对/相对功率任一篡改均抛 `ReportError`；来源 None 改非 None 亦失败 | `test_fr08_report_fails_on_section_tamper`、`test_fr08_report_fails_when_metric_source_is_none` |
| M4/L5 | M-ICA-04 显示 `4.913e-13`；信息项标注「信息项（不评级/无阈值）」；阈值中文不等式；无 `higher/lower` 与裸 dict | `test_fr08_required_sections_content` |
| M13 审计链 | 报告链 S01–S16；复现包 manifest 记录 S01–S16、返回值含 S17_repro；S17 output_hash = zip SHA256 | `test_fr08_audit_chain_records`、`test_fr10_manifest_audit_chain` |
| M14 ICLabel | 权重 `ICLabelNet.onnx` SHA256 `b7dc72bc3fa5960b2843fc6d5ba60add842b0a240c6371598be09b595182c04b`；S09 与 manifest `dl_weights` 含库版本/后端/文件名/哈希；报告披露 1–100 vs 1–40 Hz 与未做人工金标准验证；8–15 通道退回规则法 | `test_fr12_iclabel_weight_pinned`、`test_fr12_iclabel_fallback_8_to_15_channels`、`test_fr12_input_band_disclosed`、`test_fr10_manifest_dl_weights` |
| L1/L6 | 概览区分指纹与文件 SHA256；第 6 节无 R-LIM，第 8 节统一展示并注明免责声明位置 | `test_fr08_required_sections_content`、`test_fr08_interpretation_and_limitations_separated` |

### 6.7 审查 02 批次 4 实测（2026-11-27）

| 项 | 实测结果 | 证据 |
| --- | --- | --- |
| 全量测试 | **243 passed, 0 failed**（156.88 s，最终状态复跑） | `pytest -q` |
| M9 每步图 | S03/S04/S05/S06/S07/S08/S09/S10/S11/S12/S13 在 ok/degraded 时均有非空 `figures`；S05 z/相关阈值图、S08 地形图/方差、S09 概率堆叠/规则判据、S11 保留/拒绝、S12 PSD/频段、S13 波形 | `test_fr06_toggle_on_before_after_figures` |
| M10 专家控件 | 39 个控件分 10 组覆盖 S03–S13；全部覆盖写入对应 `StepRecord.params` | `test_fr06_expert_controls_cover_all_steps` |
| M11 非法参数 | `n_components=0/-1`、`tmin=tmax`、`reject=-100`、`ic_threshold=2`、带通/陷波/坏道/插值/重参考/频谱/ERP 非法值均抛中文 `ParamError`；UI `st.error` 可读、无 traceback | `test_fr03_invalid_*`、`test_fr11_expert_invalid_param_readable_error`、`test_fr06_invalid_expert_param_shows_readable_error` |
| L2 UI 流程 | AppTest 端到端断言「规则化解读」、三下载按钮、进度条 100 与 status | `test_fr06_streamlit_end_to_end` |

### 6.8 审查 02 批次 5 实测（2026-11-27）

| 项 | 实测结果 | 证据 |
| --- | --- | --- |
| 全量测试 | **243 passed, 0 failed, 15 warnings**（261.26 s，最终状态复跑） | `pytest -q` |
| collect-only | **243 项**；FR-06 10、FR-08 13、FR-09 38、FR-10 10、FR-11 18 | `pytest --collect-only -q` |
| demo 产物 | EEGLAB HTML 1,264,351 B / PDF 1,048,009 B / 复现包 25,065 B；PhysioNet HTML 1,842,456 B / PDF 1,470,482 B / 复现包 38,123 B | `scripts/demo_stage3.py`（`outputs/demo/`，不入库） |
| demo 报告检查 | 两份 HTML 严格禁用词命中 0；体检摘要、配置快照、双坏道口径、平均绝对功率、基线来源、事件语义、ICLabel 1–100 vs 1–40 Hz 披露均存在；EEGLAB 含「信度不足，不予解读」，PhysioNet 含「运动想象 / 非刺激锁定」 | 实测脚本（2026-11-27） |
| 复现包检查 | 包内无本机绝对路径；含 `fetch_input.py`、uv/pip 双路径 README；manifest 含公开来源 URL 与 `dl_weights`（SHA256 `b7dc72bc…c04b`）；审计链 S01–S16 | 实测脚本（2026-11-27） |
| 数据校验 | `fetch_test_data.py --verify-only` 输出 `ALL OK`，manifest 保持只读未改写 | 命令输出 |
| 文档一致性 | 6 项通过；修正测试名存在性守卫：部分已验证行即使注明「阶段 4/5 未实现」仍强制核对 collect-only；FR-06 计数 10 与 collect-only 一致；OI-11 状态统一；NFR-02 未提前勾选 | `tests/test_nfr04_docs_consistency.py` |
| 工作树 | 仅预期修改；`outputs/reference_comparison.json` 与 `scripts/test_data_manifest.json` 无 diff；`outputs/demo/` 未入库 | `git status --short`、`git diff --stat` |

### 6.9 审查 02 复核收尾·阶段 3 封版实测（2026-11-27）

| 项 | 实测结果 | 证据 |
| --- | --- | --- |
| 全量测试 | **249 passed, 0 failed, 0 skipped, 15 warnings**（306.92 s；`env -u OPENBLAS_NUM_THREADS`） | `pytest -q` |
| collect-only | **249 项**；FR-08 18、FR-10 11 | `pytest --collect-only -q` |
| M2 共享引用 | S12/S13 记录与 `result.analysis` 的 `is` 为 False；4 项原地篡改（ERP 峰值、1/f exponent、频段绝对/相对功率）全部抛 `ReportError` | `test_fr08_inplace_*` 4 项 |
| M12 已分段注记 | 已分段报告体检摘要含「已分段输入，按总数据时长计，未做平坦修正」 | `test_fr08_epoched_health_note` |
| 呈现微调 | 整数计数无 `.0000`；空平坦/高噪声通道显示「无」；`M-HC-03_unavailable_reason`/`z_threshold_source` 已中文化；拒绝解读峰值旁标「（信度不足，仅供参考）」（PhysioNet 3 处、EEGLAB 1 处） | `test_fr08_required_sections_content`、demo 复检 |
| manifest dl_weights | 未调用 ICLabel（已分段）时写 `{"status":"not_used","reason":...}`，不再为 `null` | `test_fr10_manifest_dl_weights_not_used` |
| demo 产物 | EEGLAB HTML 1,264,731 B / PDF 1,047,870 B / 复现包 25,071 B；PhysioNet HTML 1,842,969 B / PDF 1,470,261 B / 复现包 38,107 B；禁用词命中 0；复现包无本机路径、含 `fetch_input.py` 与 uv/pip 说明、manifest 来源 URL 与权重哈希 | `scripts/demo_stage3.py` 实跑与脚本复检 |
| 数据与洁净度 | `fetch_test_data.py --verify-only` 输出 `ALL OK`、manifest 只读；两个受控证据文件无 diff；`outputs/demo/` 未入库 | 命令输出、`git diff --stat` |
| 文档一致性 | 6 项通过（矩阵测试名、规则数、校准标记、禁用词） | `tests/test_nfr04_docs_consistency.py` |

### 6.10 阶段 4 实测（2026-11-27）

| 项 | 实测结果 | 证据 |
| --- | --- | --- |
| 全量测试 | **254 passed, 0 failed, 0 skipped, 17 warnings**（233.20 s） | `pytest -q` |
| collect-only | **254 项**；本阶段新增 5 项：FR-11 UI 可读错误、NFR-01/02/03/04 各 1 项 | `pytest --collect-only -q` |
| 典型性能 | PhysioNet S001 R01+R04 拼接（64 通道、160 Hz、186 s、约 30 事件）默认流程含图表 **约 13.3 s（两轮 13.33 / 13.81 s）≤ 120 s** | `test_nfr01_default_pipeline_runtime` |
| 无代码可用性 | AppTest 上传→一键分析→体检/质量/解读/两类下载；默认初学者档 | `test_nfr02_no_code_full_flow` |
| 全流程复现 | 两次运行的步骤签名、指标表、解读文本、种子一致 | `test_nfr03_full_flow_two_runs` |
| 步骤纯函数 | S02–S13 逐步断言输入数据不变、记录返回值携带 | `test_nfr04_steps_are_pure_functions` |
| FR-11 异常 | 超大（配置缩限）、损坏、空文件、格式不支持均 `InputError`；UI 损坏文件只显示自然语言错误 | `tests/test_fr11_input_limits.py`、`tests/test_fr11_fragile_inputs.py` |
| 阶段 4 demo | SET：HTML 1,265,581 B / PDF 1,049,755 B / 复现包 25,169 B；EDF：HTML 1,843,813 B / PDF 1,471,430 B；无事件 EDF：HTML 1,744,876 B / PDF 1,359,815 B，S11/S13 skipped（2026-11-28 v1.0 前重新生成后的 200 DPI/全量明细大小见 6.15） | `outputs/demo/stage4/summary.json`（不入库） |
| 洁净度 | `fetch_test_data.py --verify-only` = ALL OK；两个证据文件 SHA256 未变；`outputs/demo/` 未入库 | 命令输出、`git diff --stat` |

### 6.11 审查 03 批次 1 实测（2026-11-28）

| 项 | 实测结果 | 证据 |
| --- | --- | --- |
| 全量测试 | **265 passed, 0 failed, 0 skipped, 17 warnings**（203.44 s） | `pytest -q` |
| S1/M4 四类脆弱输入 | 全平坦 8 通道、无事件 8 通道全坏、真实 EEGLAB `reject=1 µV` 全拒、真实派生单通道全平坦：`interpret` 均返回 R-PSD-03 拒绝句，`build_report` 均成功；频段表相对功率均为「不可用」 | `tests/test_fr11_fragile_inputs.py::test_fr11_*_interpret_report` 4 项 |
| 全平坦 UI | AppTest 一键分析无 `exception`，HTML 报告/复现包两按钮均渲染 | `test_fr06_all_flat_streamlit_exports` |
| M4 零功率 | 单通道全平坦的 S12 相对功率为 `None`，不再出现 `0.0%` 肯定句；报告频段表显示「不可用」；直接零功率单测覆盖 `_band_powers` | 同上；`test_fr04_zero_total_relative_unavailable` |
| M1 标签 | EEGLAB 报告无「通道总数: 154」「M-HC-02 初筛坏道比例」「M-EPO-01 保留 trial 数」；显示「候选 epoch 数」「平坦通道数」「epoch 保留率」「拒绝原因分布: 无」 | `test_fr08_preprocess_labels_are_contextual` |
| M3 基准摘要 | 第 8 节显示 V-01 1.0000 / V-02 0.7500 / V-03 0.5019 / V-04 3.2113×，注明 OI-27 与数据来源，严格禁用词 0 | `test_fr08_semisynthetic_summary_in_limitations`；demo 复检 |
| L4 源码版本 | manifest `software.project_version=0.0.0`、`git_commit=dd15a4b…` | `test_fr10_manifest_software_identity`；demo manifest |
| L5 R-LIM-05 | 仅配置开关开启无输出；存在 S18 `status=ok` 记录时才输出 | `test_rule_lim_05`、`test_rule_lim_05_requires_denoise_record` |
| L6 UI 表格 | 体检/质量表无 `raw_screen_*`、无 Python dict 阈值；评级为中文 | `test_fr06_readable_overview_and_metric_tables` |
| demo | SET HTML 1,265,581 B / PDF 1,049,755 B / 复现包 25,169 B；EDF HTML 1,843,813 B / PDF 1,471,430 B；无事件 HTML 1,744,876 B / PDF 1,359,815 B | `outputs/demo/stage4/summary.json`（不入库） |

### 6.12 审查 03 批次 2 实测（2026-11-28）

| 项 | 实测结果 | 证据 |
| --- | --- | --- |
| 全量测试 | **265 passed, 0 failed, 0 skipped, 17 warnings**（241.03 s；`env -u OPENBLAS_NUM_THREADS`） | `pytest -q` |
| collect-only | **265 项** | `pytest --collect-only -q` |
| M5 持久化 | `outputs/semisynthetic_validation.json` 新增 `post_ica_variance_z`（30 通道）、`post_ica_max_variance_z=5.385053`、`post_ica_oz_z=5.385053`；V-01~V-04、detection、per_channel_rmse、rmse_attribution 与改前逐字段一致 | `scripts/semisynthetic_validation.py`、JSON 对比 |
| M2 校准叙述 | M-HC-03：12/13 max z>3，`S005R04=2.7995` 绿档；M-ICA-05：中位数 0.467、均值 0.516 | `outputs/calibration_multisubject.json` |
| L1 | NFR-03 测试名改为 `test_nfr03_full_flow_two_runs`，状态已验证；参数扰动标「计划（未实现）」 | `specs/03-validation.md` §2.3 |
| L2 | FR-09 规则测试 28 + 框架 11 = 39 项 | `pytest --collect-only -q` |
| L3 | `requirements.in` 注释改为 r²=0.9850（`outputs/calibration_stage1.json#fooof_example`） | `requirements.in:17` |
| demo | 见 6.10 当前字节数（2026-11-28 重生成） | `outputs/demo/stage4/summary.json` |
| 数据/证据 | `fetch_test_data.py --verify-only` ALL OK；`outputs/reference_comparison.json`、`scripts/test_data_manifest.json` SHA256 未变 | 命令输出、`git diff` |

### 6.13 同采样点重复事件修复实测（2026-11-28）

| 项 | 实测结果 | 证据 |
| --- | --- | --- |
| 全量测试 | **270 passed, 0 failed, 0 skipped, 17 warnings**（214.04 s） | `pytest -q` |
| 非慢速回归 | **266 passed, 4 deselected, 16 warnings**（174.15 s） | `pytest -m "not slow" -q` |
| collect-only | **270 项** | `pytest --collect-only -q` |
| 默认 drop 全流程 | 真实 EEGLAB 派生 SET（5 事件，1 个同采样点重复）：S11 `status=degraded`；`n_repeated_events=1`、`n_repeated_event_samples=1`、`repeated_event_labels=["T0","T1"]`、`n_repeated_events_dropped=1`；`interpret`、`build_report`、`build_view` 均通过 | `test_fr11_duplicate_events_full_flow_report` |
| drop/merge 单元 | 8 通道派生 3 事件：drop 与 merge 均保留 2 epochs；merge 生成组合事件标签且不写 `n_repeated_events_dropped`；非法 `skip` 与 `error` 遇重复均抛中文 `ParamError` | `test_fr03_duplicate_event_samples_policy`、`test_fr03_invalid_event_repeated_policy` |
| 报告与界面 | 报告显示「同采样点重复事件策略」「同采样点丢弃重复事件数」与中文原因；界面步骤区显示同一原因 | 同上；`src/export/report.py` 中文标签 |
| 阈值/历史 | `reject_peak_to_peak_uv=250` 未改；本次改动未触碰半合成/校准文件，V-01=1.0、V-02=0.75、V-03=0.50189、V-04=3.21129× 保持持久化值 | `config/default.yaml:56`、`outputs/semisynthetic_validation.json:81-85`、`git diff --name-only` |

### 6.14 空 Epochs/空条件与外部 Practice 实测（2026-11-28）

| 项 | 实测结果 | 证据 |
| --- | --- | --- |
| 根因 | 7 个连续 Raw 均在 onset=0.0 同时含有 `empty`/`[]` 与 `boundary`；S11 drop_log 直跑为 `NO_DATA=1`（起点空条件）、`DROP DUPLICATE=1`（boundary 同采样点），并不是单位或事件解析 Bug；7 个已分段 SET 的 drop_log 为空 | `E:\Practise\EEG DateLearn\Practice` 只读诊断；`src/analysis/erp.py:233` 原 traceback |
| 空条件处理 | Raw 全流程 S11 保留 200/202（99.01%）；`empty`/`[]` 条件保留 0，S11 写 `empty_conditions`，S13 跳过该条件 `average()` 并继续处理其余 4 个条件；已分段 SET 的 S11 skipped，S13 的空条件列表为空（trial 数不足导致 degraded） | `%TEMP%\practice_verify\summary.json`、S11/S13 记录 |
| 外部全链路 | **14/14 `.set` 成功**：`run_pipeline → interpret → build_report(HTML) → build_bundle`；仅 `2.channel_locate\step01_channellocate.set` 的 S01 因 2 个通道未匹配标准电极位置而 degraded，不是读取/单位 Bug；其余 S15–S17 均 ok | `%TEMP%\practice_verify\summary.json`（HTML/PDF/zip 各 14 份） |
| 全量测试 | **274 passed, 0 failed, 0 skipped, 18 warnings**（246.06 s） | `pytest -q` |
| 非慢速回归 | **270 passed, 4 deselected, 17 warnings**（201.34 s） | `pytest -m "not slow" -q` |
| 文档一致性 | 6 项通过 | `tests/test_nfr04_docs_consistency.py` |
| 阈值/历史 | `reject_peak_to_peak_uv=250` 未改；V-01~V-04 持久化值未改 | `config/default.yaml:56`、`outputs/semisynthetic_validation.json:81-85` |

### 6.15 v1.0 前展示优化实测（2026-11-28）

| 项 | 实测结果 | 证据 |
| --- | --- | --- |
| 全量测试 | **278 passed, 0 failed, 0 skipped, 19 warnings**（281.18 s） | `pytest -q` |
| 非慢速回归 | **274 passed, 4 deselected, 18 warnings**（234.82 s） | `pytest -m "not slow" -q` |
| NFR-01 | **13.54 s**（64 通道、186 s、含 200 DPI 图表；上限 120 s） | `test_nfr01_default_pipeline_runtime -s` |
| 高分辨率 | 所有保存图统一 `FIGURE_DPI=200`；UI 全宽显示、高清原图预览与 PNG 下载 | `src/core/figures.py`、`src/analysis/spectrum.py`、`src/export/report.py` |
| 全量 UI | AppTest 实际渲染 54 个数据表：体检 16 行、18 项指标、17 步审计、频段均值、64 通道绝对/相对功率、64 通道 1/f、192 条 ERP 峰值、11 条规则、R-LIM 局限性；页面全宽、表格可展开全部行 | `test_fr06_streamlit_full_data_tables_render` |
| 报告 | 逐通道绝对/相对功率、全部 1/f offset/exponent/R²/error、全部 ERP 峰值与本地灯箱；`<details>` 明细；无外部 CDN；PDF 通过；禁用词 0；M2 台账校验通过 | `test_fr08_full_spectrum_and_erp_details`、`test_fr08_pdf_export` |
| Demo | `eeglab_set` HTML 3,566,279 B / PDF 2,751,523 B / 包 25,200 B（13.63 s）；`physionet_edf` 5,291,830 / 4,065,097 B（22.93 s）；无事件 4,977,285 / 3,695,695 B（11.97 s） | `scripts/demo_stage4.py`、`outputs/demo/stage4/summary.json` |
| 证据 | `outputs/reference_comparison.json`、`scripts/test_data_manifest.json` SHA256 未变；`fetch_test_data.py --verify-only` ALL OK | 命令输出 |

### 6.16 输入格式与多通道绘图扩展实测（2026-11-28）

| 项 | 实测结果 | 证据 |
| --- | --- | --- |
| 支持格式 | EDF、BDF、SET、BrainVision（.vhdr + .eeg + 可选 .vmrk）、FIF（Raw/Epochs）、GDF、CNT；`.eeg` 有同名 `.vhdr` 时自动切换，否则中文 `InputError` | `src/reading/loader.py`、`tests/test_fr01_reading.py` |
| 派生夹具 | 真实 EEGLAB 数据派生 BDF、BrainVision 三件套、FIF Raw、FIF Epochs；GDF/CNT 因 MNE 1.13.2 无写出器，用 Raw 注入验证分发与全流程接线，不冒充格式解码基准 | `tests/test_fr01_reading.py` |
| 全流程 | 上述 BDF/BrainVision/FIF 均通过 `run_pipeline → interpret → build_report → build_bundle`；BDF Status 事件回退实测提取事件 | 11 项 FR-01 扩展测试通过 |
| 伴随文件 | `.vhdr` manifest `input.companions` 实测登记 `.eeg`、`.vmrk` 名称/SHA256/大小；`fetch_input.py` 与 `reproduce.py` 均校验伴随哈希 | `test_fr01_brainvision_companions_in_manifest`、`tests/test_fr10_repro.py` |
| 多通道图 | 62 通道静态图均匀抽取 6 个索引（含首尾），标题写明「示意展示 6 / 62 通道，全部 62 通道均已处理」；时域截取 0–10 s；PSD 用全 EEG 通道全时长 | `test_fr06_multichannel_comparison_annotation`、`src/core/figures.py` |
| UI 交互 | 每个 comparison 步骤卡片有「查看全部通道 / 指定时间段」；默认关闭；分页 16 通道、展开全部、起点/时长可调，画布随通道数增加 | `test_fr06_streamlit_full_data_tables_render` |
| 全量测试 | **296 passed, 0 failed, 0 skipped, 20 warnings**（341.25 s）；非慢速 **292 passed, 4 deselected, 19 warnings**（289.61 s） | `pytest -q` / `pytest -m "not slow" -q` |
| NFR-01 | **13.92 s**（含 200 DPI 与新时域图；上限 120 s） | `test_nfr01_default_pipeline_runtime -s` |
| 证据 | 受控证据哈希未变；`--verify-only` ALL OK | 命令输出 |

### 6.17 通道索引越界修复实测（2026-11-28）

| 项 | 实测结果 | 证据 |
| --- | --- | --- |
| 根因 | S12 `compute_psd(picks="eeg")` 默认排除坏道，PSD 行数少于 `eeg_names`；`psd_eeg[index]` 用全局通道名数索引。BDF 夹具修复前精确复现 `IndexError: index 62 is out of bounds for axis 0 with size 62` | 修复前 `pytest tests/test_fr11_fragile_inputs.py::test_fr11_nonterminal_status_bad_full_flow` |
| 修复 | S12 固定可用 `picks`，`ch_names`/频段/1/f/alpha/拓扑/报告/S12 记录同一清单；`excluded_bads` 明示；前后对比按公共通道名对齐；报告与 UI 增加“坏道未参与频谱”注记 | `src/analysis/spectrum.py`、`src/core/figures.py`、`src/export/report.py`、`src/export/templates/report.html.j2`、`src/ui/app.py` |
| 回归 | 3 项新增：非末尾 EOG 64 通道 BrainVision 全流程、非末尾 Status + 残留坏道 BDF 全流程、S12 残留坏道对齐单测；均通过 | `test_fr01_nonterminal_eog_full_flow`、`test_fr11_nonterminal_status_bad_full_flow`、`test_fr04_remaining_bad_channel_psd_alignment` |
| 全量测试 | **299 passed, 0 failed, 0 skipped, 22 warnings**（372.92 s） | `pytest -q` |
| 非慢速 | **295 passed, 4 deselected, 21 warnings**（298.99 s） | `pytest -m "not slow" -q` |
| NFR-01 | **14.96 s**（同一 64 通道、186 s 数据；上限 120 s） | `pytest tests/test_nfr01_performance.py -q -s` |
| 文档与数据 | 文档一致性 6 passed；`fetch_test_data.py --verify-only` ALL OK；受控 JSON 与 lock 哈希未变 | 命令输出 |
| 证据哈希 | `reference_comparison.json` `ab5087016b...`；`test_data_manifest.json` `264551e4...`；`requirements.lock.txt` `0dcc48...` | `sha256sum` |

### 6.18 PDF 中文乱码与暮蓝主题实测（2026-11-29）

| 项 | 实测结果 | 证据 |
| --- | --- | --- |
| PDF 修复前 | 真实 SET 报告 21 页，字体仅 `Helvetica/Helvetica-Bold/Symbol/ZapfDingbats`；提取出 2728 个 `■`，无中文标题 | `%TEMP%\pdf_debug.pdf`（修复前代码导出） |
| 根因 | xhtml2pdf 0.2.17 对 `file:///` 字体地址未注册；本地路径字体复制到未关闭临时文件，Windows 下 ReportLab 重开失败；模板 body 字体规则覆盖注入字体；SimHei 缺 `µ/²/−` 且无粗体映射 | `%TEMP%\pdf_debug.pdf` 字体表、`src/export/report.py` 修复前实现 |
| PDF 修复后 | 真实 SET 报告 23 页；嵌入 `MicrosoftYaHei` 常规与 `MicrosoftYaHei-Bold` TrueType 子集；中文标题可提取；`■/□` 0 个；符号探针 `µV² ≤ ≥ −` 全部可提取 | `%TEMP%\pdf_verified.pdf`、`test_fr08_pdf_cjk_font_embedded_and_symbols`、`test_fr08_pdf_export` |
| 示例产物 | SET：HTML 3,824,734 B / PDF 3,235,984 B；EDF 有事件：HTML 5,044,217 B / PDF 4,099,388 B；EDF 无事件：HTML 4,995,964 B / PDF 3,950,296 B | `outputs/demo/stage4/`、`summary.json` |
| 背景资产 | 原图 2,962,041 B；Web 副本 2400×1600、296,461 B（< 1.5 MB），无外网 URL；CSS 回退渐变测试通过 | `src/ui/assets/`、`test_fr06_background_theme_assets_and_css` |
| UI 目视检查 | 1440×1200 真实 EDF 全流程截图检查：背景/侧栏/玻璃上传卡/KPI/18 项徽章/图表白卡/解读色条/导出三列均正常；632px 窄视口侧栏自动折叠 | 本会话 CDP 截图（临时文件，不计入自动化证据） |
| 全量测试 | **301 passed, 0 failed, 0 skipped, 10 warnings**（323.84 s） | `pytest -q` |
| 非慢速 | **297 passed, 4 deselected, 10 warnings**（269.59 s） | `pytest -m "not slow" -q` |
| NFR-01 | **13.41 s**（同一 64 通道、186 s 数据；上限 120 s） | `pytest tests/test_nfr01_performance.py -q -s` |
| 文档与数据 | 文档一致性 6 passed；`fetch_test_data.py --verify-only` ALL OK；受控 JSON 与 lock 哈希未变 | 命令输出 |
| Linux 字体 | 新增 `packages.txt` 声明 `fonts-noto-cjk`（Noto Sans CJK，SIL OFL 1.1）；仅代码级支持，本机未实机验证 | `packages.txt`、`specs/05-ui-report.md` §2.3 |

### 6.19 图片灯箱与交互波形重构实测（2026-11-29）

| 项 | 实测结果 | 证据 |
| --- | --- | --- |
| 图片预览 | 移除全部「高清原图预览与下载」和 PNG 下载；Streamlit 父页面单例灯箱已挂载，点击真实分析图后 `open=true`、100% → 滚轮 112%、双击 100%、Esc 关闭；HTML 报告灯箱同样通过点击/滚轮/双击/Esc 检查 | CDP 实测；`tests/test_fr06_interactive.py::test_fr06_image_lightbox_contract`、`test_fr08_report.py::test_fr08_full_spectrum_and_erp_details` |
| 交互波形 | 64 通道 / 61 s 真实 EDF：启动后 1 s 内生成 2.38 MiB Base64 包络；Canvas 872×478，虚拟区 5319×2400；滚动至 9–16 s、FC4 以下通道并重绘成功；未启动时不构建 | CDP 实测；`tests/test_fr06_interactive.py` 7 项 |
| 62×440 估算 | 60 桶/s、双信号、min/max、Int16：13,094,400 B 原始、17,459,200 Base64 字符，约 **16.65 MiB**（估算函数，不是实际 62×440 数据跑测） | `estimate_payload_bytes(62,440,60)` |
| 通道对齐 | before/after 按公共 `ch_names` 对齐；非连续/反向顺序测试通过，未使用裸下标 | `test_fr06_interactive_alignment_uses_common_channel_names` |
| 降采样 | 峰值保留测试通过；极短/单通道测试通过；无外部 URL | `test_fr06_interactive_minmax_preserves_spikes`、`test_fr06_interactive_short_single_channel_does_not_crash` |
| 全量测试 | **308 passed, 0 failed, 0 skipped, 10 warnings**（317.57 s） | `pytest -q` |
| 非慢速 | **304 passed, 4 deselected, 10 warnings**（263.84 s） | `pytest -m "not slow" -q` |
| NFR-01 | **12.93 s**（64 通道、186 s；上限 120 s） | `pytest tests/test_nfr01_performance.py -q -s` |
| 文档与数据 | 文档一致性 6 passed；`fetch_test_data.py --verify-only` ALL OK | 命令输出 |

### 6.20 PDF排版、交互波形与不透明度实测（2026-11-29）

| 项 | 实测结果 | 证据 |
| --- | --- | --- |
| PDF 表格 | 64 通道真实 EDF 报告 29 页；第 2 节质量表在第 3 页重复表头；三张逐通道表在第 14/16 页重复表头；列宽按表头百分比生效，未发现列间坐标重叠；无 `relative power` 孤立残留 | `%TEMP%\pdf_layout_check.pdf`、pypdf 文本坐标/页面检查、HTML 表格断言 |
| PDF PSD/网页文案 | `mean PSD` 0 次、`平均 PSD` 1 次、`图片可点击`/`灯箱` 0 次、`■/□` 0 个 | pypdf 文本提取 |
| PDF 图片 | `pad_inches=0.18`；S03/S04/S06 内嵌图 suptitle/子图标题完整；S03 波形逐通道去直流后不再压平 | PDF 内嵌 PNG 提取目视检查 |
| 交互模式 | 浏览器实测叠加/差值/双轨；差值模式为中心线，状态栏显示 `FC5 · 移除成分 · 逐通道自适应 · ±3.81 µV · 增益 1.00×`；256× 可用且泳道裁剪不串道 | 静态组件 CDP 截图与 DOM 检查 |
| 背景/不透明度 | 1440px 首页 `--card-bg-alpha=0.62`、`--bg-scrim-alpha=0.18`，背景 `center bottom`，主体人物可见；双滑块渲染并即时生效 | CDP 截图、`test_fr06_opacity_sliders_render_and_apply` |
| 全量测试 | **310 passed, 0 failed, 0 skipped, 10 warnings**（316.10 s） | `pytest -q` |
| 非慢速 | **306 passed, 4 deselected, 10 warnings**（281.48 s） | `pytest -m "not slow" -q` |
| NFR-01 | **13.26 s**（64 通道、186 s；上限 120 s） | `pytest tests/test_nfr01_performance.py -q -s` |
| 文档与数据 | 文档一致性 6 passed；`fetch_test_data.py --verify-only` ALL OK | 命令输出 |

### 6.21 Neuracle 双 BDF 与 HTML 打印实测（2026-11-29）

| 项 | 实测结果 | 证据 |
| --- | --- | --- |
| Neuracle 配对 | 8 通道/120 s/60 事件；`select_upload_entry([data.bdf, evt.bdf])` 返回 data.bdf；单独 evt.bdf 抛中文 InputError | `test_fr01_neuracle_bdf_pair_upload_and_merge`、`test_fr11_neuracle_evt_bdf_only_readable_error` |
| 事件合并 | 自动/显式合并均 60 事件；S01 params `event_file=evt.bdf`、`event_file_events=60`；事件文件 10 s 偏移时 onsets 11/13 s、55 个在范围内、`event_shift_s=10.0` | 上述测试、`test_fr01_neuracle_bdf_event_time_alignment` |
| 全流程 | `run_pipeline`（分段+ERP）→ `interpret` → `build_report` → `build_bundle`；复现包 companions 含 evt.bdf 与 SHA256/size | `test_fr01_neuracle_bdf_full_flow_report_bundle` |
| HTML 打印 | 报告含打印按钮/`window.print()`/`beforeprint`/`@page A4`/`@media print`/固定表格/`table-header-group`/`break-inside`；UI 仅有 HTML 与复现包两按钮 | `test_fr08_html_print_layout`、FR-06/NFR-02 下载断言 |
| 非慢速 | **309 passed, 4 deselected, 10 warnings**（229.81 s） | `pytest -m "not slow" -q` |
| NFR-01 | **14.24 s**（64 通道、186 s；上限 120 s） | `pytest tests/test_nfr01_performance.py -q -s` |
| 文档与数据 | 文档一致性 6 passed；`fetch_test_data.py --verify-only` ALL OK | 命令输出 |

| 完整证据 | 全量 **313 passed, 0 failed, 0 skipped**（264.42 s）；非慢速 309/4 deselected（229.81 s） | `pytest -q` / `pytest -m "not slow" -q` |

### 6.22 剔除无用电极与交互增益/配色实测（2026-11-29）

| 项 | 实测结果 | 证据 |
| --- | --- | --- |
| 剔除电极 | 8 通道合成数据请求 `C3` + `NOT_A_CHANNEL`：实际剔除 C3、忽略 NOT_A_CHANNEL，S01 params/metrics、HTML 概览/预处理摘要/配置快照、复现包 `config.yaml` 均记录；空列表无 drop 字段且通道不变 | `test_fr01_drop_channels_applied_missing_and_report`、`test_fr01_drop_channels_empty_is_noop`、`test_fr01_drop_channels_missing_is_ignored` |
| 通道不足 | 剔除后仅剩 1 个 EEG 通道，抛中文 `ParamError`（至少保留 2 个） | `test_fr01_drop_channels_too_few_raises` |
| 交互量化 | 4 通道混合输入（1000 µV 直流 + 单点 1000× 尖峰、微弱脑电、真平坦、慢漂移）：正常通道 Int16 非零、平坦通道 `is_flat=true` 且编码全 0、统一刻度取非平坦稳健幅值中位数 | `test_fr06_interactive_robust_quantization_all_nonflat_channels` |
| 前端链路 | 报告组件含 `beforeDash`/`windowDc`/`windowCenter`/`is_flat`、处理前虚线/窗口去直流开关与平坦标注；增益乘子对所有非平坦通道生效 | 组件契约测试、静态 HTML 检查；未做真实浏览器像素级断言 |
| 配色层级 | 交互叠加处理前 `#38BDF8` alpha .60 / 2.0 px 底层，处理后 `#F59E0B` alpha .95 / 1.25 px 顶层；静态图 `#64748B` alpha .55 / 1.25 与 `#EA580C` alpha .95 / .95 | `test_fr06_comparison_color_hierarchy`、组件契约测试 |
| 专家 UI | 上传后读头 multiselect、自动辅助通道按钮与手动输入均渲染；辅助通道匹配 ECG/EOG/EMG/M1/M2/A1/A2/Status/STI 等 | `test_fr06_invalid_expert_param_shows_readable_error` 中的 UI 断言、`test_fr06_drop_channel_helpers` |
| 回归 | 全量 **320 passed, 0 failed, 0 skipped**（278.30 s）；非慢速 **316 passed, 4 deselected**（230.39 s）；NFR-01 **13.90 s**；文档 7 passed；数据 ALL OK | `pytest -q` / `pytest -m "not slow" -q` 等 |

### 6.23 v1.2 发布前回归（2026-11-29）

| 项 | 实测结果 | 证据 |
| --- | --- | --- |
| 非慢速回归 | **316 passed, 4 deselected**（248.50 s）；显式取消 `OPENBLAS_NUM_THREADS` | `env -u OPENBLAS_NUM_THREADS ... pytest -m "not slow" -q` |
| NFR-01 | **14.32 s**（64 通道、186 s；上限 120 s） | `env -u OPENBLAS_NUM_THREADS ... pytest tests/test_nfr01_performance.py -q -s` |
| 文档/数据 | 文档一致性 **6 passed**；`verify-only` **ALL OK** | 命令输出 |
| 完整回归基线 | **320 passed, 0 failed, 0 skipped**（278.30 s；版本号更新前同一代码） | `pytest -q` |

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
| 2026-11-27 | v3.19 | 审查 02 批次 1（S1/M8/L4）：FR-10 测试 4→8（公开来源、fetch_input 下载/校验、无本机路径、隔离目录重跑）；8.3 验收行改为已验证；FR-01/数据获取行新增 `--verify-only` 只读测试；锁文件更正为 94 个第三方包、不含 editable；全量 206 passed（126.28 s） | 审查 02 S1/M8/L4 指出锁文件/复现包绝对路径、缺来源与获取脚本、测试改写 tracked 证据 | FR-01、FR-10、数据获取、依赖锁定行 |
| 2026-11-27 | v3.20 | 审查 02 批次 2（M12/M5/M3/M6/M7）：FR-02 14 项、FR-04 14 项、FR-05 13 项、FR-07 27 项、FR-08 7 项、FR-09 36 项；新增 6.5 实测（已分段 M-HC-04、rt 低信度拒绝、基线来源、事件语义、证据解析）；全量 217 passed（137.75 s） | 审查 02 口径矛盾、基线误标、低信度肯定句、证据编号不存在 | FR-02/04/05/07/08/09 行、6.4/6.5；规则 25→26 |
| 2026-11-27 | v3.21 | 审查 02 批次 3（M1/M2/M4/M13/M14/L1/L5/L6）：FR-08 13 项、FR-09 37 项、FR-10 10 项、FR-12 部分已验证 7 项；新增 6.6 实测（两份真实报告、篡改检测、S01–S17 审计链、ICLabel 权重/频带披露） | 报告必需内容与全章节校验缺失、17 vs 14 步、ICLabel 假设未披露 | FR-08/09/10/12 行、6.4/6.6；无阈值变更 |
| 2026-11-27 | v3.22 | 审查 02 批次 4（M9/M10/M11/L2）：FR-03 40 项、FR-06 10 项、FR-09 38 项（含 1 边界）、FR-11 18 项；新增 6.7 实测（每步图、38 个专家控件、非法 ParamError、AppTest 导出） | 每步图缺失、专家控件仅 6 个、非法参数 traceback、UI 无解读/进度 | FR-03/06/09/11 行、6.4/6.7；无阈值变更 |
| 2026-11-27 | v3.23 | 审查 02 批次 5（L3）：§5 验收清单按实际状态更新（P0/报告/解读已验证；半合成部分完成；DL 阶段 5 未实现）；NFR-02 明确阶段 4 正式验收未实现，阶段 3 AppTest 仅旁证；6.4 更新当前计数与 demo 字节大小；新增 6.8 批次 5 实测（243 passed/261.26 s、collect-only 243、demo 复检、数据校验、工作树）；加强矩阵测试名守卫（部分已验证行仍校验） | 文档/矩阵状态漂移；demo 已用修复后代码重生成；避免「阶段 4/5 未实现」字样导致测试名校验被跳过 | 全文状态行、§5、6.4、6.8；**无阈值/算法变更** |
| 2026-11-27 | v3.24 | 审查 02 复核收尾：FR-08 18 项（+4 原地篡改 +1 已分段注记）、FR-10 11 项（+not_used）；§5 全量 249；6.4 demo 字节更新；新增 6.9 封版实测（249 passed/0 skipped/306.92 s、demo 复检、呈现微调、数据校验） | 复核报告仅剩 M2 共享引用、M12 注记与 5 处呈现遗留；修复后重生成 demo 并封版 | FR-08/FR-10 行、§5、6.4、6.9；**无阈值/算法变更** |
| 2026-11-27 | v3.25 | 阶段 4：FR-11 19 项、NFR-01~04 全部登记并标已验证；§5 全量 254；新增 6.10（性能 约 13.3 s（两轮 13.33 / 13.81 s）、无事件/事件 demo、全流程复现、步骤纯函数、数据洁净度） | 阶段 4 联调、异常处理、性能实测与规范一致性验收 | §5、NFR-01~04、FR-11、6.10；**无阈值/算法变更** |
| 2026-11-28 | v3.26 | 审查 03 批次 1：FR-04 15、FR-06 12、FR-08 20、FR-09 39、FR-10 12、FR-11 23；§5 全量 265；新增 6.11（S1/M4 四类脆弱输入、UI 导出、M1 标签、M3 基准摘要、L4/L5/L6）；demo 字节更新 | 审查 03 报告 S1/M1/M3/M4/L4/L5/L6 实测 | FR-04/06/08/09/10/11 行、§5、6.10/6.11；**无阈值/算法变更** |
| 2026-11-28 | v3.27 | 审查 03 批次 2：新增 6.12（M5 z 持久化、M2/L1/L2/L3 修正、265 passed/241.03 s）；§5 半合成说明补报告第 8 节；FR-09 计数 39 | 审查 03 M5/M2/L1–L3 实测；阶段 4 封版 | §5、6.10/6.12；**无阈值/校准结论变更** |
| 2026-11-28 | v3.28 | 同采样点重复事件修复：FR-03 43、FR-11 25；新增 6.13（270 passed/214.04 s、非慢速 266/4 deselected、drop/merge/error 回归）；§5 更新 270；状态改为 v1.0 封版候选 | 用户真实上传触发 MNE `Event time samples were not unique`；显式 drop 记录与报告可见 | FR-03/FR-11 行、§5、6.13；**250 µV/历史数值未变** |
| 2026-11-28 | v3.29 | 空 Epochs/空条件修复：FR-03 45、FR-11 27；新增 6.14（外部 Practice 14/14、274 passed/246.06 s、非慢速 270/4 deselected、NO_DATA/DROP DUPLICATE 根因） | 用户外部 `empty`/`[]` 条件在 0 s 被 NO_DATA 丢弃，S13 空条件 average 崩溃 | FR-03/FR-11 行、§5、6.14；**250 µV/历史数值未变** |
| 2026-11-28 | v3.30 | v1.0 前展示优化：FR-06 15、FR-08 21；新增 6.15（278 passed/281.18 s、非慢速 274/4 deselected、NFR-01 13.54 s、200 DPI、全量 UI/报告、demo 新大小） | 用户要求隐藏 Deploy、提升图片清晰度/放大查看、消除 UI/报告局部截断 | FR-06/FR-08 行、§5、6.10/6.15；**250 µV/历史数值未变** |
| 2026-11-28 | v3.31 | 输入格式扩展：FR-01 20+5、FR-06 17、FR-11 32；新增 6.16（296 passed/341.25 s、非慢速 292/4 deselected、NFR-01 13.92 s、BDF/BrainVision/FIF/GDF/CNT、多伴随文件、多通道图/交互） | 用户要求支持常见脑电格式并修正 62 通道图只画 6 条无标签曲线 | FR-01/06/11 行、§5、6.16；**250 µV/历史数值未变** |
| 2026-11-28 | v3.32 | 通道索引越界修复：FR-01 21+5、FR-04 16、FR-11 33；新增 6.17（299 passed/372.92 s、非慢速 295/4 deselected/298.99 s、NFR-01 14.96 s、BDF 修复前精确复现 index 62/62、S12 坏道 PSD 对齐、前后公共通道名） | 用户真实 BrainVision/BDF 触发 `index 63/62 out of bounds`；PSD 排除坏道后仍用全部 EEG 名称索引 | FR-01/04/11 行、§5、6.17；**250 µV/历史数值未变** |
| 2026-11-28 | v3.33 | v1.0（阶段 0–4）签字封版：状态改为已封版交付、阶段 5 暂缓；`docs/reviews/` 归档 审查01/02/02复核/03；测试/需求状态不变 | 用户确认阶段 4 签字封版、阶段 5 暂缓，提交 v1.0.0 里程碑 | 顶部状态、变更记录、审查留痕；**未修改 src/config/outputs 或历史验证数值** |
| 2026-11-28 | v3.34 | 交付版补充：审查留痕移出 Git（本地保留）；新增同学安装/启动脚本与试用指南；`dist/` 试用包本地忽略；PDF 字体路径改为读取系统 `WINDIR`；按用户全局身份重写 v1.0.0 提交/标签 | 实验室同学试用与 Github 推送前清理；审查证据不进入仓库 | README、`.gitignore`、tasks、traceability、`src/export/report.py`（仅字体路径）；**未修改核心算法、config 阈值或历史验证数值** |
| 2026-11-29 | v3.35 | PDF 中文乱码修复与暮蓝主题：FR-06 18 项（+背景资产/CSS 回退）、FR-08 22 项（+PDF CJK 字体嵌入与 µ²≤≥− 提取）；新增 6.18 实测（真实 SET 修复前仅 Helvetica、修复后嵌入微软雅黑正/粗体；工作台 1440px 与真实 EDF 结果页目视检查）；`packages.txt` 声明 Linux Noto CJK | 用户 PDF 乱码反馈与提供背景图/界面美化要求 | FR-06/FR-08 行、§5、6.18；**250 µV、算法与历史验证数值未变** |
| 2026-11-29 | v3.36 | 图片灯箱与交互波形：FR-06 18→25（7 项交互/灯箱测试）；新增 6.19（308 passed/317.57 s、非慢速 304/4 deselected/263.84 s、NFR-01 12.93 s、64 通道/61 s 实际 2.38 MiB、62×440 估算 16.65 MiB、父页面灯箱与 HTML 报告灯箱实测） | 用户要求移除旧 PNG 下载、统一图片灯箱，并重构双滚动条全通道 Canvas 交互波形 | FR-06 行、6.19；**250 µV、算法与历史验证数值未变** |
| 2026-11-29 | v3.37 | PDF 排版/PSD/网页文案与交互波形增强：FR-06 27 项；新增 6.20（310 passed/316.10 s、非慢速 306/4 deselected/281.48 s、NFR-01 13.26 s、PDF 29 页/表头重复/PSD 去重、差值/256×/背景滑块实测） | 用户报告 PDF 表格重叠、重复 PSD、标题裁切、网页文案进入 PDF，以及交互波形增益/遮挡问题 | FR-06 行、6.20；**250 µV、算法与历史验证数值未变** |
| 2026-11-29 | v3.38 | v1.1.0 发布：同步远端 README 提交，版本号统一为 1.1.0；demo 与 v1.1.0 试用包重新生成；清理数据清单本机绝对路径并做路径断言；测试计数保持 310/306（全量 315.53 s）、NFR-01 13.26 s，需求验收标准未变 | 用户要求同步 Git 并发布 v1.1 | 顶部状态、`pyproject.toml`、`src/ui/app.py`、README、tasks、`tests/test_fr10_repro.py`；**250 µV、算法与历史验证数值未变** |
| 2026-11-29 | v3.39 | Neuracle 双 BDF 与 HTML 打印：FR-01 21+5→24+5、FR-08 22→21、FR-11 33→34；新增 6.21（全量 313 passed/264.42 s、非慢速 309/4 deselected/229.81 s、NFR-01 14.24 s、文档 6、数据 ALL OK）；后端 PDF 移除，报告改为 HTML 打印/另存为 PDF | 用户要求支持博睿康双 BDF，并移除排版不可靠的后端 PDF 生成 | FR-01/08/11 行、6.21；**250 µV、算法与历史验证数值未变** |
| 2026-11-29 | v3.40 | 剔除无用电极与交互配色/增益修复：FR-01 24+5→28+5、FR-06 27→30；新增 6.22（drop_channels、稳健量化、窗口去直流、配色层级实测；全量 320 passed/278.30 s、非慢速 316/4 deselected/248.50 s、NFR-01 14.32 s） | 用户要求在专家模式剔除电极、优化前后配色并修复增益对部分通道无效 | FR-01/06 行、6.22；**默认空剔除、250 µV/算法/历史数值未变** |
| 2026-11-29 | v3.41 | v1.2 发布收尾：版本号统一为 1.2.0/v1.2；新增 6.23（非慢速 316/4 deselected/248.50 s、NFR-01 14.32 s、文档 6、数据 ALL OK）；打包 v1.2 试用版并推送 GitHub | 用户要求 v1.2 收尾校验、试用包重打包与发布 | 顶部状态、6.23；**250 µV/算法/历史数值未变** |
