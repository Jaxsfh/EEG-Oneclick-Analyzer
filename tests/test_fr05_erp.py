"""FR-05 ERP 分析。规范：specs/01-requirements.md#FR-05、03-validation.md 1.7。"""

from __future__ import annotations

import mne
import numpy as np
import pytest

from analysis.erp import run, sme_mean_amplitude, split_half_reliability
from core.config import load_config
from reading.loader import load


def test_fr05_condition_average_and_baseline(eeglab_pipeline):
    erp = eeglab_pipeline.analysis["erp"]
    assert set(erp["conditions"]) == {"rt", "square"}
    assert erp["baseline"] == [-0.2, 0.0]
    assert erp["baseline_applied"] == [-0.2, 0.0]
    assert erp["baseline_source"] == "tool_applied"
    for condition in erp["conditions"].values():
        assert condition["n_trials"] > 0
        assert condition["peaks"]


def test_fr05_raw_baseline_source_is_tool_applied(eeglab_pipeline):
    """审查 02 M5：Raw 经 S11 施加基线，S13/报告不得误标为 input。"""
    erp = eeglab_pipeline.analysis["erp"]
    epoch_record = eeglab_pipeline.record("S11_epoch")
    erp_record = eeglab_pipeline.record("S13_erp")
    assert erp["baseline_source"] == "tool_applied"
    assert erp["baseline_applied_by_tool"] is True
    assert epoch_record.params["baseline_source"] == "tool_applied"
    assert epoch_record.params["baseline_applied_by_tool"] is True
    assert erp_record.params["baseline_source"] == "tool_applied"
    assert erp_record.metrics_after["baseline_source"] == "tool_applied"


def test_fr05_per_condition_metrics_and_mean(eeglab_pipeline):
    """审查 02 M3：顶层为跨条件均值，单条件值独立存于 per_condition。"""
    erp = eeglab_pipeline.analysis["erp"]
    record = eeglab_pipeline.record("S13_erp")
    assert erp["aggregation"] == "mean_across_conditions"
    assert set(erp["per_condition"]) == {"rt", "square"}
    for condition, values in erp["per_condition"].items():
        assert values["M-ERP-01"] == erp["conditions"][condition]["split_half_reliability"]
        assert values["M-ERP-02"] == erp["conditions"][condition]["sme_uv"]
        assert record.metrics_after["per_condition"][condition]["M-ERP-01"] == values["M-ERP-01"]
        assert record.metrics_after["per_condition"][condition]["peaks"] == erp["conditions"][condition]["peaks"]
    reliabilities = [
        values["M-ERP-01"] for values in erp["per_condition"].values()
        if values["M-ERP-01"] is not None
    ]
    smes = [
        values["M-ERP-02"] for values in erp["per_condition"].values()
        if values["M-ERP-02"] is not None
    ]
    assert record.metrics_after["M-ERP-01"] == pytest.approx(sum(reliabilities) / len(reliabilities))
    assert record.metrics_after["M-ERP-02"] == pytest.approx(sum(smes) / len(smes))


def test_fr05_event_semantics(eeglab_pipeline, physionet_pipeline):
    """审查 02 M6：事件语义必须随 ERP 结果输出。"""
    eeglab = eeglab_pipeline.analysis["erp"]["event_semantics"]
    assert eeglab["kind"] == "mixed_reaction_time"
    assert eeglab["stimulus_locked"] is False
    assert "反应锁定" in eeglab["note"]
    assert "反应时" in eeglab["conditions"]["rt"]
    assert "刺激锁定" in eeglab["conditions"]["square"]

    physionet = physionet_pipeline.analysis["erp"]["event_semantics"]
    assert physionet["kind"] == "motor_imagery"
    assert physionet["stimulus_locked"] is False
    assert "运动想象" in physionet["note"]
    assert "非刺激锁定" in physionet["note"]
    assert set(physionet["conditions"]) == {"T0", "T1", "T2"}


def test_fr05_epoched_input_baseline_applied_from_config(epoched_set, default_config):
    """审查 01 M10：已分段输入按配置施加基线，输入不被修改，且与预校正输入结果一致。"""
    data, meta, _ = load(epoched_set, default_config)
    assert data.baseline is None
    before = data.get_data().copy()

    result, record = run(data, default_config, order=13, meta=meta)
    assert record.params["baseline_source"] == "tool_applied"
    assert record.params["baseline_applied_by_tool"] is True
    assert result["baseline_applied"] == [-0.2, 0.0]
    assert np.array_equal(before, data.get_data())

    corrected = data.copy().apply_baseline((-0.2, 0.0), verbose="ERROR")
    pre_result, pre_record = run(corrected, default_config, order=13, meta=meta)
    assert pre_record.params["baseline_source"] == "input"
    assert pre_record.params["baseline_applied_by_tool"] is False
    for condition in result["conditions"]:
        auto = [p["peak_amplitude_uv"] for p in result["conditions"][condition]["peaks"]]
        pre = [p["peak_amplitude_uv"] for p in pre_result["conditions"][condition]["peaks"]]
        assert auto == pytest.approx(pre, rel=1e-9)


def test_fr05_baseline_outside_epochs_not_applied(eeglab_raw, default_config):
    """审查 01 M10：基线窗超出数据范围时不施加、不崩溃，状态降级并说明。"""
    raw, meta = eeglab_raw
    events, event_id = mne.events_from_annotations(raw, verbose="ERROR")
    epochs = mne.Epochs(
        raw, events[:20], event_id=event_id, tmin=0.0, tmax=0.5,
        baseline=None, preload=True, verbose="ERROR",
    )
    result, record = run(epochs, default_config, order=13, meta=meta)
    assert record.status == "degraded"
    assert record.params["baseline_source"] == "unavailable"
    assert "超出数据时间范围" in record.reason
    assert result["baseline_applied"] is None


def test_fr05_peak_and_latency(eeglab_pipeline):
    erp = eeglab_pipeline.analysis["erp"]
    window = erp["peak_search_window"]
    for condition in erp["conditions"].values():
        for peak in condition["peaks"]:
            assert window[0] * 1000 <= peak["peak_latency_ms"] <= window[1] * 1000
            assert np.isfinite(peak["peak_amplitude_uv"])
            assert peak["polarity"] in ("positive", "negative")


def test_fr05_disabled_when_no_events(no_events_raw, default_config):
    raw, meta = no_events_raw
    result, record = run(raw, default_config, order=13, meta=meta)
    assert result is None
    assert record.status == "skipped"
    assert "不是分段数据" in record.reason
    assert record.metrics_after["M-ERP-01"] is None


def test_fr05_refuse_when_trials_below_min(eeglab_pipeline):
    config = load_config()
    config["erp"]["min_trials"] = 1000
    result, record = run(eeglab_pipeline.data, config, order=13, meta=eeglab_pipeline.meta)
    assert record.status == "degraded"
    assert set(result["interpretation_allowed"].values()) == {False}
    assert "拒绝解读" in record.reason
    assert set(record.metrics_after["insufficient_conditions"]) == {"rt", "square"}


def test_fr05_sme_matches_standard_error_definition(eeglab_pipeline):
    """M-ERP-02 口径核验：SME = 单 trial 窗内均值的标准误，独立用 numpy 复算比对。"""
    epochs = eeglab_pipeline.data["square"]
    window = (0.05, 0.6)
    mask = (epochs.times >= window[0]) & (epochs.times <= window[1])
    data = epochs.get_data(picks="eeg")
    trial_means = data[:, :, mask].mean(axis=2) * 1e6
    expected = float(np.mean(trial_means.std(axis=0, ddof=1) / np.sqrt(len(epochs))))
    actual = sme_mean_amplitude(epochs, window)
    assert actual == pytest.approx(expected, rel=1e-12)


def test_fr05_split_half_needs_four_trials(eeglab_pipeline):
    epochs = eeglab_pipeline.data["square"]
    few = epochs[:3]
    assert split_half_reliability(few, (0.05, 0.6)) is None
    assert split_half_reliability(epochs, (0.05, 0.6)) is not None


def test_fr05_split_half_is_uncentered_correlation(eeglab_pipeline):
    epochs = eeglab_pipeline.data["square"]
    window = (0.05, 0.6)
    mask = (epochs.times >= window[0]) & (epochs.times <= window[1])
    data = epochs.get_data(picks="eeg")
    odd = data[0::2][:, :, mask].mean(axis=0)
    even = data[1::2][:, :, mask].mean(axis=0)
    expected = float(np.mean([
        np.corrcoef(odd[c], even[c])[0, 1] for c in range(odd.shape[0])
    ]))
    assert split_half_reliability(epochs, window) == pytest.approx(expected, rel=1e-12)


def test_fr05_metrics_present(eeglab_pipeline):
    metrics = eeglab_pipeline.record("S13_erp").metrics_after
    assert metrics["M-ERP-01"] is not None
    assert metrics["M-ERP-02"] is not None
    assert metrics["M-ERP-02"] > 0
    assert set(metrics["per_condition"]) == {"rt", "square"}