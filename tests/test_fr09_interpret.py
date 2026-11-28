"""FR-09 规则化解读框架测试。规范：01-requirements.md FR-09、04-interpretation.md。"""

from __future__ import annotations

import math
import re
from copy import deepcopy
from pathlib import Path

import pytest

from interpret.engine import (
    InterpretationError,
    check_forbidden,
    conditional_violation,
    interpret,
)
from interpret.evidence import is_legal_metric_id, resolve_evidence
from interpret_helpers import override_analysis, override_metric, override_record

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SPEC_RULE_IDS = set(
    re.findall(r"R-[A-Z]+-\d+", (PROJECT_ROOT / "specs" / "04-interpretation.md").read_text(encoding="utf-8"))
)


def test_fr09_every_sentence_has_rule_and_evidence(eeglab_pipeline, default_config):
    items = interpret(eeglab_pipeline, default_config)
    assert items
    for item in items:
        assert item.rule_id in SPEC_RULE_IDS
        assert item.text
        assert item.evidence or item.rule_id == "R-LIM-01"
        for evidence in item.evidence:
            assert {"metric_id", "field", "value"} <= set(evidence)


def _same(left, right) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        return left == right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return math.isclose(float(left), float(right), rel_tol=1e-9, abs_tol=1e-12)
    return left == right


def test_fr09_evidence_paths_resolve(eeglab_pipeline, physionet_pipeline, default_config):
    """审查 02 M7：证据编号必须合法，字段必须能解析出与 value 一致的值。"""
    banned = {"M-PSD-03", "M-ERP-03", "meta.n_subjects", "metrics.n_uncalibrated"}
    for result in (eeglab_pipeline, physionet_pipeline):
        for item in interpret(result, default_config):
            for evidence in item.evidence:
                assert evidence["metric_id"] not in banned
                assert is_legal_metric_id(evidence["metric_id"]), evidence
                resolved = resolve_evidence(result, default_config, evidence)
                assert _same(resolved, evidence["value"]), (
                    item.rule_id, evidence, resolved
                )


def test_fr09_refuse_when_insufficient_data(physionet_pipeline, default_config):
    """PhysioNet R04 每个条件 trial 均 < 30：必须输出拒绝句并抑制同条件肯定句。"""
    items = interpret(physionet_pipeline, default_config)
    refusals = [item for item in items if item.rule_id == "R-ERP-01"]
    affirmatives = [item for item in items if item.rule_id == "R-ERP-03"]
    assert refusals and all(item.is_refusal for item in refusals)
    assert affirmatives == []


def test_fr09_erp_skipped_outputs_refusal(eeglab_pipeline, default_config):
    result = override_erp_skipped(eeglab_pipeline)
    items = interpret(result, default_config)
    erp_items = [item for item in items if item.rule_id.startswith("R-ERP-")]
    assert len(erp_items) == 1
    assert erp_items[0].rule_id == "R-ERP-04"
    assert erp_items[0].is_refusal
    assert "未执行 ERP" in erp_items[0].text


def override_erp_skipped(result):
    result = override_analysis(result, erp=None)
    return override_record(
        result, "S13_erp", status="skipped", reason="数据无事件标记，无法分段；ERP 分析将置灰。"
    )


def test_fr09_forbidden_words_absent(eeglab_pipeline, physionet_pipeline, default_config):
    forbidden = default_config["interpret"]["forbidden_words"]
    for result in (eeglab_pipeline, physionet_pipeline):
        for item in interpret(result, default_config):
            for word in forbidden:
                assert word not in item.text


def test_fr09_forbidden_check_is_strict(eeglab_pipeline, default_config):
    with pytest.raises(InterpretationError):
        check_forbidden("本报告可证明该结论。", default_config)


def test_fr09_conditional_forbidden_semantics(default_config):
    assert conditional_violation("该被试表现正常。") is not None
    assert conditional_violation("该患者结果异常。") is not None
    assert conditional_violation("信号在正常范围内。") is None
    assert conditional_violation("残差无异常。") is None
    with pytest.raises(InterpretationError):
        check_forbidden("该被试认知状态正常。", default_config)


def test_fr09_numbers_only_from_step_record(eeglab_pipeline, default_config):
    """改指标值后句子随之改变，证明数值来自记录/指标字典而非模板手写。"""
    result = override_metric(eeglab_pipeline, "M-ICA-05", 0.123)
    items = [item for item in interpret(result, default_config) if item.rule_id == "R-ICA-02"]
    assert items and "12.3%" in items[0].text
    assert any(ev["value"] == 0.123 for ev in items[0].evidence)


def test_fr09_deterministic_output(eeglab_pipeline, default_config):
    first = [item.to_dict() for item in interpret(eeglab_pipeline, default_config)]
    second = [item.to_dict() for item in interpret(eeglab_pipeline, default_config)]
    assert first == second


def test_fr09_interpret_step_record(eeglab_pipeline, default_config):
    """审查 02 M13：with_record=True 产出 S15_interpret 审计记录。"""
    items, record = interpret(eeglab_pipeline, default_config, with_record=True)
    assert record.step_id == "S15_interpret"
    assert record.order == 15
    assert record.requirement == "FR-09"
    assert record.metrics_after["n_interpretations"] == len(items)
    assert record.metrics_after["n_refusals"] == sum(item.is_refusal for item in items)
    assert record.status == "ok"


def test_fr09_engine_uses_copy_safe_config(eeglab_pipeline, default_config):
    config = deepcopy(default_config)
    config["interpret"]["min_channels_limitation"] = 1
    items = interpret(eeglab_pipeline, config)
    assert not any(item.rule_id == "R-LIM-02" for item in items)