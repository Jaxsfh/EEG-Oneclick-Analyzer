"""与真实 EEGLAB MATLAB 参考流程的对照（计划书 6.2.2，OI-17）。

规范：specs/03-validation.md 2.2。
断言的是「对照可执行且量级合理」，**不是数值完全一致**——两侧 ICA 算法与种子不同，
差异已如实记录在规范中，不得为通过测试而调参数。
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = PROJECT_ROOT / "scripts" / "compare_reference.py"
REFERENCE = PROJECT_ROOT / "outputs" / "eeglab_reference.json"


@pytest.fixture(scope="module")
def comparison(subprocess_env, tmp_path_factory) -> dict:
    if not REFERENCE.exists():
        pytest.skip("EEGLAB 参考结果缺失，先运行 scripts/eeglab_reference.m")
    if not (PROJECT_ROOT / "data/raw/eeglab_sample/eeglab_data.set").exists():
        pytest.skip("测试数据缺失，先运行 scripts/fetch_test_data.py")
    report = tmp_path_factory.mktemp("reference_comparison") / "comparison.json"
    completed = subprocess.run(
        [sys.executable, str(SCRIPT), "--output", str(report)],
        capture_output=True, text=True, cwd=str(PROJECT_ROOT), timeout=900,
        env={**subprocess_env, "PYTHONIOENCODING": "utf-8"},
        encoding="utf-8", errors="replace",
    )
    if completed.returncode != 0:
        pytest.fail(f"对照脚本失败：{completed.stderr[-800:]}")
    return json.loads(report.read_text(encoding="utf-8"))


def test_erp_peak_latency_vs_reference(comparison):
    assert comparison["summary"]["n_compared"] == 8
    for row in comparison["rows"]:
        if row["status"] != "compared":
            continue
        assert abs(row["amplitude_diff_uv"]) < 2.0
        assert row["eeglab_latency_ms"] > 0
        assert row["ours_latency_ms"] > 0


def test_reference_is_real_eeglab_run(comparison):
    assert "真实 EEGLAB 运行" in comparison["reference_source"]
    assert comparison["eeglab_version"]
    assert "R2025b" in comparison["matlab_version"]
    assert comparison["our_versions"]["mne"]


def test_reference_differences_are_disclosed(comparison):
    assert comparison["known_method_differences"]
    assert "不宣称数值一致" in comparison["honesty_note"]


def test_square_condition_latency_matches_exactly(comparison):
    square = [
        row for row in comparison["rows"]
        if row["status"] == "compared" and row["condition"] == "square"
    ]
    assert len(square) == 4
    assert all(row["latency_diff_ms"] == 0.0 for row in square)


def test_latency_ambiguity_is_reported_not_hidden(comparison):
    """rt 条件 Cz 存在 70 ms 级差异，必须如实出现在结果里，不得被过滤掉。"""
    cz = next(
        row for row in comparison["rows"]
        if row["status"] == "compared" and row["condition"] == "rt" and row["channel"] == "Cz"
    )
    assert abs(cz["latency_diff_ms"]) > 50.0
    assert abs(cz["amplitude_diff_uv"]) < 0.1