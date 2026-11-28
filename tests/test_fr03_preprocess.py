"""FR-03 预处理步骤链。规范：specs/01-requirements.md#FR-03、02-pipeline.md 第 3 节。

含全部降级路径测试与同输入同配置两次运行一致性（NFR-03）。
"""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import mne
import numpy as np
import pytest

from analysis.erp import run as run_erp
from analysis.spectrum import run as run_spectrum
from core.config import load_config
from core.pipeline import run_pipeline
from core.step_record import VALID_STATUS
from preprocess.bads import run_detect, run_interpolate
from preprocess.epoch import run_epoch
from preprocess.filters import ParamError, run_bandpass, run_notch
from preprocess.ica.classify import choose_method
from preprocess.ica.run import run_apply, run_classify, run_fit
from preprocess.reference import run_rereference
from reading.loader import eeg_names, load

RECORD_FIELDS = [
    "step_id", "order", "name", "requirement", "params", "status", "reason",
    "metrics_before", "metrics_after", "figures", "duration_s",
    "input_hash", "output_hash", "software",
]
STEP_IDS = [
    "S01_read", "S02_healthcheck", "S03_notch", "S04_bandpass",
    "S05_bads_detect", "S06_bads_interpolate", "S07_rereference",
    "S08_ica_fit", "S09_ica_classify", "S10_ica_apply", "S11_epoch",
    "S12_spectrum", "S13_erp", "S14_metrics",
]
PREPROCESS_IDS = STEP_IDS[:11]


@pytest.mark.parametrize("fixture_name", ["eeglab_pipeline", "physionet_pipeline"])
def test_fr03_default_pipeline_runs_unattended(request, fixture_name):
    result = request.getfixturevalue(fixture_name)
    assert [r.step_id for r in result.records] == STEP_IDS
    assert all(r.status in VALID_STATUS for r in result.records)
    assert all(r.status != "failed" for r in result.records)
    assert result.record("S08_ica_fit").status == "ok"
    assert result.record("S09_ica_classify").metrics_after["method"] == "iclabel"


@pytest.mark.parametrize("fixture_name", ["eeglab_pipeline", "physionet_pipeline"])
def test_fr03_step_record_fields_complete(request, fixture_name):
    result = request.getfixturevalue(fixture_name)
    for record in result.records:
        payload = record.to_dict()
        assert [f for f in RECORD_FIELDS if f not in payload] == []
        assert record.requirement.startswith(("FR-", "NFR-"))
        assert record.input_hash and record.output_hash
        assert record.software["mne"]
        assert record.duration_s >= 0.0
        if record.status in ("skipped", "degraded", "disabled"):
            assert record.reason


def test_fr03_filter_and_notch(eeglab_pipeline):
    bandpass = eeglab_pipeline.record("S04_bandpass")
    notch = eeglab_pipeline.record("S03_notch")
    assert notch.params["freqs"] == [50.0]
    assert notch.metrics_after["applied_freqs"] == [50.0]
    assert bandpass.params["l_freq"] == 1.0
    assert bandpass.params["h_freq"] == 40.0
    assert bandpass.metrics_after["M-FIL-01"] is not None
    assert bandpass.metrics_after["M-FIL-02"] is not None
    assert bandpass.metrics_after["M-FIL-02"] > 0.85


def test_fr03_notch_disabled_above_nyquist(eeglab_raw, default_config):
    raw, meta = eeglab_raw
    config = load_config()
    config["preprocess"]["notch"]["freqs"] = [200.0]
    working, record = run_notch(raw, config, order=3)
    assert record.status == "disabled"
    assert "Nyquist" in record.reason
    assert np.array_equal(working.get_data(), raw.get_data())


def test_fr03_bad_channel_interpolate(eeglab_raw, default_config):
    raw, meta = eeglab_raw
    data = raw.get_data().copy()
    target = eeg_names(raw)[8]
    data[raw.ch_names.index(target)] = 0.0
    injected = mne.io.RawArray(data, raw.info.copy(), verbose="ERROR")
    detected, detect_record, bads = run_detect(injected, default_config, order=5)
    assert target in bads
    interpolated, record = run_interpolate(detected, default_config, order=6, bads=bads)
    assert record.status == "ok"
    assert target in record.metrics_after["interpolated_channels"]
    assert record.metrics_after["M-BAD-01"] is not None
    assert float(interpolated.get_data(picks=[target]).std()) > 0.0


def test_fr03_interpolate_degraded_without_montage(eeglab_raw, default_config):
    raw, meta = eeglab_raw
    stripped = raw.copy()
    stripped.set_montage(None)
    detected, _, bads = run_detect(stripped, default_config, order=5)
    _, record = run_interpolate(detected, default_config, order=6, bads=bads or ["C3"])
    assert record.status == "degraded"
    assert "电极位置缺失" in record.reason


def test_fr03_expert_mode_z_threshold_effective(eeglab_raw, default_config):
    """审查 01 M9：z 阈值统一来自 healthcheck；改阈值后 S05 结果确实变化。"""
    raw, meta = eeglab_raw
    assert "z_threshold" not in default_config["preprocess"]["bads"]

    _, strict_record, strict_bads = run_detect(raw, load_config(), order=5)
    loose = load_config()
    loose["healthcheck"]["noisy_z_threshold"] = 1e9
    _, loose_record, loose_bads = run_detect(raw, loose, order=5)

    assert strict_record.params["z_threshold"] == default_config["healthcheck"]["noisy_z_threshold"]
    assert strict_record.params["z_threshold_source"] == "healthcheck.noisy_z_threshold"
    assert loose_record.params["z_threshold"] == 1e9
    assert strict_bads != loose_bads
    assert set(loose_bads) < set(strict_bads)


def test_fr03_rereference_average(eeglab_raw, default_config):
    raw, meta = eeglab_raw
    working, record = run_rereference(raw, default_config, order=7)
    assert record.params["method"] == "average"
    eeg = working.get_data(picks=mne.pick_types(working.info, eeg=True, exclude=[]))
    assert float(np.abs(eeg.mean(axis=0)).mean()) < 1e-12


def test_fr03_all_channels_bad_degrades_without_crash(make_synthetic_raw, default_config):
    """审查 01 S1：全部通道被判坏道时 S05/S06/S07 降级、依赖步骤跳过，不抛异常。"""
    raw = make_synthetic_raw(n_channels=8, kind="flat")
    detected, detect_record, bads = run_detect(raw, default_config, order=5)
    assert len(bads) == 8
    assert detect_record.status == "degraded"
    assert "无可用 EEG 通道" in detect_record.reason

    _, interpolate_record = run_interpolate(detected, default_config, order=6, bads=bads)
    assert interpolate_record.status == "degraded"
    assert "无可用" in interpolate_record.reason

    working, reference_record = run_rereference(detected, default_config, order=7)
    assert reference_record.status == "degraded"
    assert "跳过重参考" in reference_record.reason
    assert np.array_equal(working.get_data(), detected.get_data())

    _, ica, fit_record = run_fit(working, default_config, order=8)
    assert fit_record.status == "skipped"
    assert ica is None

    _, spectrum_record = run_spectrum(working, default_config, order=12, meta={})
    assert spectrum_record.status == "degraded"
    assert spectrum_record.metrics_after["M-PSD-01"] is None


def test_fr03_single_flat_channel_degrades_without_crash(make_synthetic_raw, default_config):
    """审查 01 S1：单通道平坦同样走降级，不触发 MNE 空通道重参考异常。"""
    raw = make_synthetic_raw(n_channels=1, kind="flat")
    detected, detect_record, bads = run_detect(raw, default_config, order=5)
    assert bads == ["F3"]
    assert detect_record.status == "degraded"

    _, interpolate_record = run_interpolate(detected, default_config, order=6, bads=bads)
    assert interpolate_record.status == "degraded"

    working, reference_record = run_rereference(detected, default_config, order=7)
    assert reference_record.status == "degraded"
    assert np.array_equal(working.get_data(), detected.get_data())

    _, ica, fit_record = run_fit(working, default_config, order=8)
    assert fit_record.status == "skipped"
    assert ica is None

    _, spectrum_record = run_spectrum(working, default_config, order=12, meta={})
    assert spectrum_record.status == "degraded"


def test_fr03_independent_noise_all_low_correlation_degrades(make_synthetic_raw, default_config):
    """审查 01 S1：多通道独立噪声使邻域相关全低，全部通道判坏后仍可降级跑完。"""
    raw = make_synthetic_raw(n_channels=8, kind="noise")
    detected, detect_record, bads = run_detect(raw, default_config, order=5)
    assert len(bads) == 8
    assert set(detect_record.metrics_after["low_correlation_channels"]) == set(bads)
    assert detect_record.status == "degraded"

    _, interpolate_record = run_interpolate(detected, default_config, order=6, bads=bads)
    assert interpolate_record.status == "degraded"

    working, reference_record = run_rereference(detected, default_config, order=7)
    assert reference_record.status == "degraded"

    _, ica, fit_record = run_fit(working, default_config, order=8)
    assert fit_record.status == "skipped"
    assert ica is None

    _, spectrum_record = run_spectrum(working, default_config, order=12, meta={})
    assert spectrum_record.status == "degraded"


def test_fr03_ica_artifact_removal(eeglab_pipeline):
    """OI-23 裁决：方差/功率口径。EEGLAB 有真实 EOG，M-ICA-04 可算。"""
    metrics = eeglab_pipeline.record("S10_ica_apply").metrics_after
    for key in ("M-ICA-01", "M-ICA-02", "M-ICA-03", "M-ICA-04", "M-ICA-05"):
        assert key in metrics
    assert metrics["M-ICA-03"] is not None
    assert 0.0 <= metrics["M-ICA-03"] <= 1.0
    assert metrics["M-ICA-04"] is not None
    assert metrics["M-ICA-05"] is not None
    assert 0.0 < metrics["M-ICA-05"] <= 1.5
    for key in (
        "frontal_variance_before", "frontal_variance_after",
        "eog_projected_variance_before", "eog_projected_variance_after",
    ):
        assert key in metrics


def test_fr03_ica_variance_caliber_not_correlation(eeglab_pipeline):
    """相关系数口径已废弃：剔除后方差下降比应为正，不得出现旧口径的负值。"""
    metrics = eeglab_pipeline.record("S10_ica_apply").metrics_after
    assert metrics["frontal_variance_after"] < metrics["frontal_variance_before"]
    assert metrics["M-ICA-03"] > 0.0
    assert "frontal_eog_corr_before" not in metrics


def test_fr03_ica_no_eog_marks_limitation(physionet_pipeline):
    """OI-23 裁决：无 EOG 时 M-ICA-04 不可用，且必须给出强制局限说明。"""
    assert physionet_pipeline.meta["eog_channels"] == []
    metrics = physionet_pipeline.record("S10_ica_apply").metrics_after
    assert metrics["M-ICA-04"] is None
    assert metrics["M-ICA-03"] is not None
    note = metrics["no_eog_limitation_note"]
    assert note == "前额方差下降不能区分眼电与脑活动"


def test_fr03_ica_fallback_without_montage(eeglab_raw, default_config):
    raw, meta = eeglab_raw
    stripped = raw.copy().crop(0, 30).load_data()
    stripped.set_montage(None)
    stripped_meta = {**meta, "montage_available": False}
    method, reason = choose_method(stripped, False, default_config)
    assert method == "rule"
    assert "电极位置缺失" in reason
    working, ica, fit_record = run_fit(stripped, default_config, order=8)
    classification, classify_record = run_classify(
        working, ica, default_config, order=9, meta=stripped_meta
    )
    assert classify_record.status == "degraded"
    assert classification["method"] == "rule"
    assert classify_record.metrics_after["model_name"].startswith("rule-based")


def test_fr03_ica_fallback_when_few_channels(eeglab_raw, default_config):
    raw, meta = eeglab_raw
    few = raw.copy().pick(eeg_names(raw)[:10])
    method, reason = choose_method(few, True, default_config)
    assert method == "rule"
    assert "通道数" in reason


def test_fr03_ica_skipped_when_too_few_channels(eeglab_raw, default_config):
    raw, meta = eeglab_raw
    few = raw.copy().pick(eeg_names(raw)[:4])
    working, ica, record = run_fit(few, default_config, order=8)
    assert record.status == "skipped"
    assert ica is None
    assert "少于 ICA 最低要求" in record.reason
    _, classify_record = run_classify(working, ica, default_config, order=9, meta=meta)
    assert classify_record.status == "skipped"


def test_fr03_epoching(eeglab_pipeline):
    record = eeglab_pipeline.record("S11_epoch")
    assert record.status == "ok"
    assert record.metrics_after["M-EPO-01"] is not None
    assert record.metrics_after["n_keep"] > 0
    assert isinstance(eeglab_pipeline.data, mne.BaseEpochs)


def _raw_with_duplicate_events(make_synthetic_raw):
    raw = make_synthetic_raw(n_channels=8, duration=5.0)
    raw.set_annotations(mne.Annotations(
        onset=[1.0, 1.0, 3.0],
        duration=[0.0, 0.0, 0.0],
        description=["T0", "T1", "T0"],
    ))
    return raw


@pytest.mark.parametrize("policy", ["drop", "merge"])
def test_fr03_duplicate_event_samples_policy(
    make_synthetic_raw, default_config, policy
):
    """同采样点重复事件：drop 保留首个并显式记录，merge 生成组合标签。"""
    raw = _raw_with_duplicate_events(make_synthetic_raw)
    config = deepcopy(default_config)
    config["preprocess"]["epoch"]["event_repeated"] = policy
    epochs, record = run_epoch(
        raw, config, order=11,
        meta={"is_epoched": False, "n_events": 3},
    )
    assert record.status == "degraded"
    assert record.params["event_repeated"] == policy
    assert record.metrics_after["n_repeated_events"] == 1
    assert record.metrics_after["n_repeated_event_samples"] == 1
    assert record.metrics_after["repeated_event_labels"] == ["T0", "T1"]
    assert record.metrics_after["n_total"] == 3
    assert record.metrics_after["n_keep"] == 2
    assert len(epochs) == 2
    if policy == "drop":
        assert record.metrics_after["n_repeated_events_dropped"] == 1
        assert list(record.metrics_after["event_id"]) == ["T0"]
        assert "已按 drop 策略保留首个并丢弃其余" in record.reason
    else:
        assert "n_repeated_events_dropped" not in record.metrics_after
        assert any("/" in name for name in record.metrics_after["event_id"])
        assert "已按 merge 策略合并为组合事件" in record.reason


def test_fr03_invalid_event_repeated_policy(make_synthetic_raw, default_config):
    """非法 event_repeated 抛中文 ParamError；error 策略遇重复也转可读错误。"""
    raw = _raw_with_duplicate_events(make_synthetic_raw)
    config = deepcopy(default_config)
    config["preprocess"]["epoch"]["event_repeated"] = "skip"
    with pytest.raises(ParamError) as excinfo:
        run_epoch(raw, config, order=11, meta={"is_epoched": False, "n_events": 3})
    assert "event_repeated" in str(excinfo.value)
    assert "drop" in str(excinfo.value) and "merge" in str(excinfo.value)

    config["preprocess"]["epoch"]["event_repeated"] = "error"
    with pytest.raises(ParamError) as excinfo:
        run_epoch(raw, config, order=11, meta={"is_epoched": False, "n_events": 3})
    assert "同采样点重复事件" in str(excinfo.value)
    assert "drop 或 merge" in str(excinfo.value)


def test_fr03_all_epochs_rejected_s11_degraded_figure(
    make_synthetic_raw, default_config, tmp_path
):
    """全部 epoch 被拒绝：S11 降级、记录完整原因并生成拒绝原因图。"""
    raw = _raw_with_duplicate_events(make_synthetic_raw)
    config = deepcopy(default_config)
    config["preprocess"]["epoch"]["reject_peak_to_peak_uv"] = 1.0
    epochs, record = run_epoch(
        raw, config, order=11,
        meta={"is_epoched": False, "n_events": 3},
        figures_dir=tmp_path,
    )
    assert len(epochs) == 0
    assert record.status == "degraded"
    assert record.metrics_after["M-EPO-01"] == 0.0
    assert record.metrics_after["M-EPO-02"]
    assert set(record.metrics_after["empty_conditions"]) == set(record.metrics_after["event_id"])
    assert "所有候选 epoch 均被丢弃" in record.reason
    assert "峰峰值超阈值" in record.reason or "窗口超出数据范围" in record.reason
    assert record.figures
    image = Path(record.figures[0]["path"])
    assert image.is_file() and image.stat().st_size > 0


def test_fr03_single_empty_condition_erp_skips_average(
    make_synthetic_raw, default_config
):
    """单条件无保留 epoch：S11 标记、S13 跳过 average，其他条件继续。"""
    raw = make_synthetic_raw(n_channels=8, duration=6.0)
    raw.set_annotations(mne.Annotations(
        onset=[0.0, 1.0, 3.0, 5.0],
        duration=[0.0] * 4,
        description=["empty", "T0", "T1", "T0"],
    ))
    config = deepcopy(default_config)
    epochs, record = run_epoch(
        raw, config, order=11,
        meta={"is_epoched": False, "n_events": 4},
    )
    assert record.status == "degraded"
    assert set(record.metrics_after["empty_conditions"]) == {"empty"}
    assert "empty" in record.reason
    result, erp_record = run_erp(epochs, config, order=13, meta={})
    assert result is not None
    assert result["per_condition"]["empty"]["n_trials"] == 0
    assert result["per_condition"]["empty"]["M-ERP-01"] is None
    assert result["per_condition"]["empty"]["peaks"] == []
    assert result["per_condition"]["T0"]["n_trials"] > 0
    assert result["per_condition"]["T0"]["peaks"]
    assert erp_record.status == "degraded"
    assert "empty" in erp_record.metrics_after["empty_conditions"]


def test_fr03_skip_epoch_when_no_events(no_events_raw, default_config):
    raw, meta = no_events_raw
    assert meta["n_events"] == 0
    data, record = run_epoch(raw, default_config, order=11, meta=meta)
    assert record.status == "skipped"
    assert "无事件标记" in record.reason
    assert data is raw


def test_fr03_skip_epoch_when_already_epoched(epoched_set, default_config):
    data, meta, _ = load(epoched_set, default_config)
    assert meta["is_epoched"] is True
    result = run_pipeline(epoched_set, default_config)
    assert result.record("S11_epoch").status == "skipped"
    assert "已是分段数据" in result.record("S11_epoch").reason


def test_fr03_real_epoched_set_analysis_still_runs(real_epoched_set, default_config):
    """OI-22/OI-24：用 EEGLAB 自带真实已分段数据，预处理跳过但频谱与 ERP 仍执行。"""
    result = run_pipeline(real_epoched_set, default_config)
    assert result.meta["is_epoched"] is True
    assert result.meta["preprocess_quality_assessable"] is False
    for step_id in PREPROCESS_IDS[2:]:
        assert result.record(step_id).status == "skipped"
    assert result.record("S12_spectrum").status in ("ok", "degraded")
    assert result.analysis["spectrum"]["input_kind"] == "epochs"
    assert result.analysis["metrics"]["coverage_complete"] is True


def test_fr03_epoched_input_skips_whole_preprocess_chain(epoched_set, default_config):
    """OI-24 裁决：已分段输入只读取+体检+分析，S03~S11 全部不执行。"""
    result = run_pipeline(epoched_set, default_config)
    for step_id in PREPROCESS_IDS[2:]:
        assert result.record(step_id).status == "skipped"
    assert result.record("S01_read").status != "skipped"
    assert result.record("S02_healthcheck").status != "skipped"
    assert result.record("S12_spectrum").status != "skipped"
    assert result.meta["preprocess_quality_assessable"] is False
    assert "无法评价其预处理质量" in result.meta["epoched_limitation_note"]


def test_fr03_expert_mode_param_override(short_edf):
    config = load_config()
    config["preprocess"]["bandpass"]["l_freq"] = 2.0
    config["preprocess"]["bandpass"]["h_freq"] = 30.0
    result = run_pipeline(short_edf, config)
    record = result.record("S04_bandpass")
    assert record.params["l_freq"] == 2.0
    assert record.params["h_freq"] == 30.0
    assert result.config_snapshot["preprocess"]["bandpass"]["h_freq"] == 30.0


@pytest.mark.parametrize(
    "dotted,value,step_id,param_key",
    [
        ("preprocess.notch.freqs", [60.0], "S03_notch", "freqs"),
        ("preprocess.bandpass.l_freq", 2.0, "S04_bandpass", "l_freq"),
        ("preprocess.bads.corr_threshold", 0.4, "S05_bads_detect", "corr_threshold"),
        ("preprocess.ica.n_components", 10, "S08_ica_fit", "n_components"),
        ("dl.ic_threshold", 0.9, "S09_ica_classify", "ic_threshold"),
        ("preprocess.epoch.tmin", -0.3, "S11_epoch", "tmin"),
        ("preprocess.epoch.tmax", 0.6, "S11_epoch", "tmax"),
    ],
)
def test_fr03_expert_mode_override_every_step(short_edf, dotted, value, step_id, param_key):
    """FR-03 验收：每步参数可在专家模式修改，且修改生效并写入步骤记录。"""
    config = load_config()
    node = config
    parts = dotted.split(".")
    for part in parts[:-1]:
        node = node[part]
    node[parts[-1]] = value
    result = run_pipeline(short_edf, config)
    record = result.record(step_id)
    assert record.params[param_key] == value


def test_fr03_invalid_param_rejected(eeglab_raw, default_config):
    raw, meta = eeglab_raw
    config = load_config()
    config["preprocess"]["bandpass"]["l_freq"] = 45.0
    config["preprocess"]["bandpass"]["h_freq"] = 40.0
    with pytest.raises(ParamError) as excinfo:
        run_bandpass(raw, config, order=4, reference_raw=raw)
    assert "带通参数非法" in str(excinfo.value)


def test_fr03_invalid_param_above_nyquist(eeglab_raw, default_config):
    raw, meta = eeglab_raw
    config = load_config()
    config["preprocess"]["bandpass"]["h_freq"] = 500.0
    with pytest.raises(ParamError):
        run_bandpass(raw, config, order=4, reference_raw=raw)


def test_fr03_invalid_ica_components(eeglab_raw, default_config):
    """审查 02 M11：n_components=0/-1 必须抛 ParamError。"""
    raw, meta = eeglab_raw
    for value in (0, -1):
        config = load_config()
        config["preprocess"]["ica"]["n_components"] = value
        with pytest.raises(ParamError) as excinfo:
            run_fit(raw, config, order=8)
        assert "ICA 成分数" in str(excinfo.value)


def test_fr03_invalid_epoch_window_and_reject(eeglab_raw, default_config):
    """审查 02 M11：tmin=tmax、reject<0 必须抛 ParamError。"""
    raw, meta = eeglab_raw
    config = load_config()
    config["preprocess"]["epoch"]["tmin"] = 0.8
    config["preprocess"]["epoch"]["tmax"] = 0.8
    with pytest.raises(ParamError) as excinfo:
        run_epoch(raw, config, order=11, meta=meta)
    assert "tmin" in str(excinfo.value) and "tmax" in str(excinfo.value)

    config = load_config()
    config["preprocess"]["epoch"]["reject_peak_to_peak_uv"] = -100
    with pytest.raises(ParamError) as excinfo:
        run_epoch(raw, config, order=11, meta=meta)
    assert "峰峰值" in str(excinfo.value)


def test_fr03_invalid_ic_threshold(eeglab_raw, default_config):
    """审查 02 M11：ic_threshold=2 必须抛 ParamError。"""
    raw, meta = eeglab_raw
    config = load_config()
    config["dl"]["ic_threshold"] = 2.0
    with pytest.raises(ParamError) as excinfo:
        run_classify(raw, None, config, order=9, meta=meta)
    assert "ICLabel 剔除阈值" in str(excinfo.value)


def test_fr03_invalid_other_step_params(eeglab_raw, eeglab_pipeline, default_config):
    """审查 02 M11：S03/S05/S06/S07/S12/S13 的非法参数统一为 ParamError。"""
    raw, meta = eeglab_raw

    config = load_config()
    config["preprocess"]["notch"]["width_hz"] = 0.0
    with pytest.raises(ParamError):
        run_notch(raw, config, order=3)

    config = load_config()
    config["preprocess"]["bads"]["corr_threshold"] = 1.5
    with pytest.raises(ParamError):
        run_detect(raw, config, order=5)

    config = load_config()
    config["preprocess"]["bads"]["min_neighbors"] = 5
    config["preprocess"]["bads"]["n_neighbors_for_metric"] = 4
    with pytest.raises(ParamError):
        run_interpolate(raw, config, order=6, bads=["C3"])

    config = load_config()
    config["preprocess"]["bads"]["interpolate_method"] = "bogus"
    with pytest.raises(ParamError):
        run_interpolate(raw, config, order=6, bads=["C3"])

    config = load_config()
    config["preprocess"]["rereference"]["method"] = "mastoid"
    with pytest.raises(ParamError):
        run_rereference(raw, config, order=7)

    config = load_config()
    config["spectrum"]["fmin"] = 0.0
    with pytest.raises(ParamError):
        run_spectrum(eeglab_pipeline.data, config, order=12, meta=meta)

    config = load_config()
    config["erp"]["min_trials"] = 0
    with pytest.raises(ParamError):
        run_erp(eeglab_pipeline.data, config, order=13, meta=meta)

    config = load_config()
    config["erp"]["peak_search_window"] = [0.5, 0.2]
    with pytest.raises(ParamError):
        run_erp(eeglab_pipeline.data, config, order=13, meta=meta)


@pytest.mark.slow
def test_fr03_reproducible_two_runs(short_edf):
    first = run_pipeline(short_edf)
    second = run_pipeline(short_edf)

    def signature(result):
        return [
            (
                r.step_id, r.status, r.input_hash, r.output_hash,
                json.dumps(r.metrics_after, sort_keys=True, default=str),
                json.dumps(r.params, sort_keys=True, default=str),
            )
            for r in result.records
        ]

    assert signature(first) == signature(second)


def test_fr03_steps_do_not_mutate_input(eeglab_raw, default_config):
    raw, meta = eeglab_raw
    before = raw.get_data().copy()
    run_notch(raw, default_config, order=3)
    run_bandpass(raw, default_config, order=4, reference_raw=raw)
    run_rereference(raw, default_config, order=7)
    assert np.array_equal(before, raw.get_data())