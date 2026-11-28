"""NFR-03 可复现：同输入同配置两次全流程的指标与解读文本一致。"""

from __future__ import annotations

import json

import pytest

from core.pipeline import run_pipeline
from interpret.engine import interpret


def _record_signature(result):
    return [
        (
            record.step_id,
            record.status,
            record.input_hash,
            record.output_hash,
            json.dumps(record.params, sort_keys=True, default=str),
            json.dumps(record.metrics_before, sort_keys=True, default=str),
            json.dumps(record.metrics_after, sort_keys=True, default=str),
        )
        for record in result.records
    ]


@pytest.mark.slow
def test_nfr03_full_flow_two_runs(short_edf, default_config):
    first = run_pipeline(short_edf, default_config)
    second = run_pipeline(short_edf, default_config)

    assert _record_signature(first) == _record_signature(second)
    assert first.summary == second.summary
    assert first.analysis["metrics"]["table"] == second.analysis["metrics"]["table"]
    assert [
        (item.rule_id, item.text, item.is_refusal, item.evidence)
        for item in interpret(first, default_config)
    ] == [
        (item.rule_id, item.text, item.is_refusal, item.evidence)
        for item in interpret(second, default_config)
    ]
    assert first.config_snapshot["meta"]["seed"] == second.config_snapshot["meta"]["seed"]