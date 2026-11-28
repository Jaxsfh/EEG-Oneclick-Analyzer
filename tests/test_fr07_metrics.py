"""FR-07 质量指标与红黄绿评级。规范：specs/03-validation.md 第 1 节。"""

from __future__ import annotations

import math

import pytest

from metrics.rating import METRIC_REGISTRY, RATINGS, build_table, rate_value

EXPECTED_IDS = [
    "M-HC-01", "M-HC-02", "M-HC-03", "M-HC-04",
    "M-FIL-01", "M-FIL-02", "M-BAD-01",
    "M-ICA-01", "M-ICA-02", "M-ICA-03", "M-ICA-04", "M-ICA-05",
    "M-EPO-01", "M-EPO-02",
    "M-PSD-01", "M-PSD-02",
    "M-ERP-01", "M-ERP-02",
]


def test_fr07_metrics_cover_all_steps(eeglab_pipeline):
    metrics = eeglab_pipeline.analysis["metrics"]
    assert metrics["coverage_complete"] is True
    assert metrics["missing_metrics"] == []
    assert metrics["n_metrics"] == 18
    assert [row["metric_id"] for row in metrics["table"]] == EXPECTED_IDS
    assert set(METRIC_REGISTRY) == set(EXPECTED_IDS)


def test_fr07_every_row_shows_value_threshold_rating(eeglab_pipeline):
    for row in eeglab_pipeline.analysis["metrics"]["table"]:
        assert "value" in row
        assert "thresholds" in row
        assert row["rating"] in RATINGS
        assert row["configurable"] is True
        assert row["calibration_note"]
        assert row["unit"]
        assert row["step_id"]


def test_fr07_no_single_blackbox_score(eeglab_pipeline):
    metrics = eeglab_pipeline.analysis["metrics"]
    assert metrics["has_single_total_score"] is False
    for row in metrics["table"]:
        assert "total_score" not in row
    assert "total_score" not in metrics


def test_fr07_unavailable_metric_not_faked(eeglab_pipeline):
    rows = {row["metric_id"]: row for row in eeglab_pipeline.analysis["metrics"]["table"]}
    bad = rows["M-BAD-01"]
    assert bad["value"] is None
    assert bad["rating"] == "unavailable"
    assert bad["unavailable_reason"]


def test_fr07_rag_rating_boundaries():
    higher = {"direction": "higher", "green": 0.90, "yellow": 0.75}
    assert rate_value(0.95, higher) == "green"
    assert rate_value(0.90, higher) == "green"
    assert rate_value(0.80, higher) == "yellow"
    assert rate_value(0.75, higher) == "yellow"
    assert rate_value(0.50, higher) == "red"
    lower = {"direction": "lower", "green": 0.10, "yellow": 0.25}
    assert rate_value(0.05, lower) == "green"
    assert rate_value(0.20, lower) == "yellow"
    assert rate_value(0.40, lower) == "red"
    assert rate_value(None, higher) == "unavailable"
    assert rate_value(3, None) == "info"


RATED_IDS = [metric_id for metric_id in EXPECTED_IDS if metric_id not in ("M-ICA-01", "M-ICA-04", "M-EPO-02")]


@pytest.mark.parametrize("metric_id", RATED_IDS)
def test_fr07_rating_boundaries_for_every_metric(default_config, metric_id):
    """审查 01 M5：统一「绿 ≤ g、黄 ≤ y、红 > y」；逐指标校验 g / y 端点。"""
    spec = default_config["metrics"]["thresholds"][metric_id]
    green, yellow = float(spec["green"]), float(spec["yellow"])
    assert rate_value(green, spec) == "green", f"{metric_id} g={green}"
    assert rate_value(yellow, spec) == "yellow", f"{metric_id} y={yellow}"
    beyond = math.nextafter(
        yellow, math.inf if spec["direction"] == "lower" else -math.inf
    )
    assert rate_value(beyond, spec) == "red", f"{metric_id} 超过 y 应为红"


def test_fr07_epoched_m_hc_04_rated_and_r_hc_02_consistent(epoched_set, default_config):
    """审查 02 M12：已分段输入 M-HC-04 参与评级，R-HC-02 不再误报不可用。"""
    from core.pipeline import run_pipeline
    from interpret.engine import interpret

    result = run_pipeline(epoched_set, default_config)
    rows = {row["metric_id"]: row for row in result.analysis["metrics"]["table"]}
    record = result.record("S02_healthcheck")
    assert rows["M-HC-04"]["value"] == record.metrics_after["M-HC-04"]
    assert rows["M-HC-04"]["value"] == result.summary["effective_duration_s"]
    assert rows["M-HC-04"]["rating"] != "unavailable"
    assert not any(
        item.rule_id == "R-HC-02" and item.is_refusal
        for item in interpret(result, default_config)
    )


def test_fr07_erp_metrics_labeled_cross_condition_mean(eeglab_pipeline):
    """审查 02 M3：质量表必须标注 M-ERP-01/02 为跨条件均值。"""
    rows = {row["metric_id"]: row for row in eeglab_pipeline.analysis["metrics"]["table"]}
    assert "跨条件均值" in rows["M-ERP-01"]["name"]
    assert "跨条件均值" in rows["M-ERP-02"]["name"]


def test_fr07_m_hc_02_yellow_upper_bound_is_two(default_config):
    spec = default_config["metrics"]["thresholds"]["M-HC-02"]
    assert spec["yellow"] == 2
    assert rate_value(0, spec) == "green"
    assert rate_value(2, spec) == "yellow"
    assert rate_value(3, spec) == "red"


def test_fr07_informational_metrics_not_rated(eeglab_pipeline):
    rows = {row["metric_id"]: row for row in eeglab_pipeline.analysis["metrics"]["table"]}
    for metric_id in ("M-ICA-01", "M-ICA-04", "M-EPO-02"):
        assert rows[metric_id]["rating"] == "info"
        assert rows[metric_id]["thresholds"] is None


def test_fr07_thresholds_flagged_uncalibrated(eeglab_pipeline):
    for row in eeglab_pipeline.analysis["metrics"]["table"]:
        assert row["calibrated"] is False
        assert "未校准" in row["calibration_note"]


def test_fr07_m_hc_01_comes_from_interpolation_caliber(eeglab_pipeline):
    """OI-25：M-HC-01 必须取自 S05「用于插值的坏道」，不是 S02 初筛。"""
    rows = {row["metric_id"]: row for row in eeglab_pipeline.analysis["metrics"]["table"]}
    assert rows["M-HC-01"]["step_id"] == "S05_bads_detect"
    detect = eeglab_pipeline.record("S05_bads_detect").metrics_after
    assert rows["M-HC-01"]["value"] == detect["M-HC-01"]


def test_fr07_coverage_on_physionet(physionet_pipeline):
    metrics = physionet_pipeline.analysis["metrics"]
    assert metrics["coverage_complete"] is True
    rows = {row["metric_id"]: row for row in metrics["table"]}
    assert rows["M-ICA-04"]["rating"] == "unavailable"
    assert rows["M-ICA-03"]["value"] is not None