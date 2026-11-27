"""FR-09 逐规则单元测试（25 条，规则表见 specs/04-interpretation.md §4）。"""

from __future__ import annotations

from copy import deepcopy

import pytest

from interpret.engine import interpret
from interpret_helpers import (
    override_analysis,
    override_meta,
    override_metric,
    override_record,
    override_summary,
)


def _items(result, config, rule_id):
    return [item for item in interpret(result, config) if item.rule_id == rule_id]


def _erp_with_sme(result, condition: str, value: float):
    erp = deepcopy(result.analysis["erp"])
    erp["conditions"][condition]["sme_uv"] = value
    return override_analysis(result, erp=erp)


def _erp_skipped(result):
    result = override_analysis(result, erp=None)
    return override_record(result, "S13_erp", status="skipped", reason="数据无事件标记，ERP 置灰。")


def test_rule_hc_01(eeglab_pipeline, default_config):
    items = _items(override_metric(eeglab_pipeline, "M-HC-01", 0.99), default_config, "R-HC-01")
    assert items and not items[0].is_refusal and "99.0%" in items[0].text
    zero = override_summary(eeglab_pipeline, n_channels=0)
    refusals = _items(zero, default_config, "R-HC-01")
    assert refusals and refusals[0].is_refusal


def test_rule_hc_02(eeglab_pipeline, default_config):
    items = _items(override_metric(eeglab_pipeline, "M-HC-04", 10.0), default_config, "R-HC-02")
    assert items and not items[0].is_refusal and "10.0 s" in items[0].text
    refusals = _items(override_metric(eeglab_pipeline, "M-HC-04", None), default_config, "R-HC-02")
    assert refusals and refusals[0].is_refusal


def test_rule_fil_01(eeglab_pipeline, default_config):
    items = _items(eeglab_pipeline, default_config, "R-FIL-01")
    assert items and not items[0].is_refusal and "50.0 Hz" in items[0].text
    refusals = _items(override_metric(eeglab_pipeline, "M-FIL-01", None), default_config, "R-FIL-01")
    assert refusals and refusals[0].is_refusal


def test_rule_bad_01(eeglab_pipeline, default_config):
    refusals = _items(eeglab_pipeline, default_config, "R-BAD-01")
    assert refusals and refusals[0].is_refusal
    result = override_metric(eeglab_pipeline, "M-BAD-01", 0.1)
    result = override_record(result, "S06_bads_interpolate", metrics_after={"interpolated_channels": ["C3"]})
    items = _items(result, default_config, "R-BAD-01")
    assert items and not items[0].is_refusal and "0.100" in items[0].text


def test_rule_ica_01(eeglab_pipeline, default_config):
    items = _items(eeglab_pipeline, default_config, "R-ICA-01")
    assert items and not items[0].is_refusal and "剔除 1 个成分" in items[0].text
    skipped = override_record(eeglab_pipeline, "S10_ica_apply", status="skipped", reason="ICA 未拟合。")
    refusals = _items(skipped, default_config, "R-ICA-01")
    assert refusals and refusals[0].is_refusal


def test_rule_ica_02(eeglab_pipeline, default_config):
    items = _items(override_metric(eeglab_pipeline, "M-ICA-05", 0.3), default_config, "R-ICA-02")
    assert items and not items[0].is_refusal and "30.0%" in items[0].text
    refusals = _items(override_metric(eeglab_pipeline, "M-ICA-05", None), default_config, "R-ICA-02")
    assert refusals and refusals[0].is_refusal


def test_rule_ica_03(eeglab_pipeline, default_config):
    items = _items(eeglab_pipeline, default_config, "R-ICA-03")
    assert items and not items[0].is_refusal and "眼电参考为独立 EOG 导联" in items[0].text
    result = override_metric(eeglab_pipeline, "M-ICA-03", None)
    result = override_record(
        result, "S10_ica_apply",
        metrics_after={"frontal_variance_before": None, "frontal_variance_after": None},
    )
    refusals = _items(result, default_config, "R-ICA-03")
    assert refusals and refusals[0].is_refusal


def test_rule_ica_04(eeglab_pipeline, physionet_pipeline, default_config):
    items = _items(eeglab_pipeline, default_config, "R-ICA-04")
    assert items and not items[0].is_refusal and "EOG 相关方差" in items[0].text
    assert _items(physionet_pipeline, default_config, "R-ICA-04") == []


def test_rule_epo_01(eeglab_pipeline, default_config):
    items = _items(override_metric(eeglab_pipeline, "M-EPO-01", 0.3), default_config, "R-EPO-01")
    assert items and not items[0].is_refusal and "30.0%" in items[0].text
    skipped = override_record(eeglab_pipeline, "S11_epoch", status="skipped", reason="数据无事件标记。")
    refusals = _items(skipped, default_config, "R-EPO-01")
    assert refusals and refusals[0].is_refusal


def test_rule_psd_01(eeglab_pipeline, default_config):
    items = _items(eeglab_pipeline, default_config, "R-PSD-01")
    assert items and not items[0].is_refusal
    assert any(ev["field"] == "peak_freq_hz" for ev in items[0].evidence)


def test_rule_psd_02(eeglab_pipeline, default_config):
    result = override_metric(eeglab_pipeline, "M-PSD-01", 0.5)
    refusals = _items(result, default_config, "R-PSD-02")
    assert refusals and refusals[0].is_refusal
    assert _items(result, default_config, "R-PSD-01") == []


def test_rule_psd_03(eeglab_pipeline, default_config):
    items = _items(eeglab_pipeline, default_config, "R-PSD-03")
    assert items and not items[0].is_refusal and "delta" in items[0].text
    spectrum = deepcopy(eeglab_pipeline.analysis["spectrum"])
    spectrum["band_power_relative"]["alpha"] = []
    refusals = _items(override_analysis(eeglab_pipeline, spectrum=spectrum), default_config, "R-PSD-03")
    assert refusals and refusals[0].is_refusal


def test_rule_erp_01(physionet_pipeline, default_config):
    items = _items(physionet_pipeline, default_config, "R-ERP-01")
    assert items and all(item.is_refusal for item in items)
    assert "低于 30" in items[0].text


def test_rule_erp_02(eeglab_pipeline, default_config):
    result = _erp_with_sme(eeglab_pipeline, "square", 99.0)
    refusals = _items(result, default_config, "R-ERP-02")
    assert refusals and refusals[0].is_refusal and "99.00" in refusals[0].text
    assert not any(
        item.rule_id == "R-ERP-03" and "square" in item.text
        for item in interpret(result, default_config)
    )


def test_rule_erp_03(eeglab_pipeline, default_config):
    items = _items(eeglab_pipeline, default_config, "R-ERP-03")
    assert items and not items[0].is_refusal
    assert any(ev["field"] == "peak_latency_ms" for ev in items[0].evidence)


def test_rule_erp_04(eeglab_pipeline, default_config):
    items = _items(_erp_skipped(eeglab_pipeline), default_config, "R-ERP-04")
    assert items and items[0].is_refusal and "未执行 ERP" in items[0].text


def test_rule_dl_01(eeglab_pipeline, default_config):
    assert _items(eeglab_pipeline, default_config, "R-DL-01") == []


def test_rule_dl_02(eeglab_pipeline, default_config):
    config = deepcopy(default_config)
    config["dl"]["denoise"]["enabled"] = True
    assert _items(eeglab_pipeline, config, "R-DL-02") == []


def test_rule_lim_01(eeglab_pipeline, default_config):
    items = _items(eeglab_pipeline, default_config, "R-LIM-01")
    assert items and "不用于临床判断" in items[0].text


def test_rule_lim_02(eeglab_pipeline, physionet_pipeline, default_config):
    assert _items(eeglab_pipeline, default_config, "R-LIM-02")
    assert _items(physionet_pipeline, default_config, "R-LIM-02") == []


def test_rule_lim_03(eeglab_pipeline, default_config):
    items = _items(eeglab_pipeline, default_config, "R-LIM-03")
    assert items and "15 项" in items[0].text


def test_rule_lim_04(eeglab_pipeline, default_config):
    result = override_meta(eeglab_pipeline, montage_available=False)
    items = _items(result, default_config, "R-LIM-04")
    assert items and "电极位置信息缺失" in items[0].text


def test_rule_lim_05(eeglab_pipeline, default_config):
    config = deepcopy(default_config)
    config["dl"]["denoise"]["enabled"] = True
    assert _items(eeglab_pipeline, config, "R-LIM-05")
    assert _items(eeglab_pipeline, default_config, "R-LIM-05") == []


def test_rule_lim_06(eeglab_pipeline, default_config):
    result = override_meta(eeglab_pipeline, is_epoched=True)
    items = _items(result, default_config, "R-LIM-06")
    assert items and "输入已是分段数据" in items[0].text


def test_rule_lim_07(eeglab_pipeline, physionet_pipeline, default_config):
    assert _items(physionet_pipeline, default_config, "R-LIM-07")
    assert _items(eeglab_pipeline, default_config, "R-LIM-07") == []