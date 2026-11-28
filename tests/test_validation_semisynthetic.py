"""半合成注入验证（计划书 6.2.1，V-01~V-04）。

规范：specs/03-validation.md 2.1。
这些测试断言**验证脚本能产出真值与指标**，不强行断言指标达标——
实测未达标的项在规范中如实记录，不得为通过测试而调阈值。
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = PROJECT_ROOT / "scripts" / "semisynthetic_validation.py"
REPORT = PROJECT_ROOT / "outputs" / "semisynthetic_validation.json"


@pytest.fixture(scope="module")
def validation_report(subprocess_env) -> dict:
    if not (PROJECT_ROOT / "data/raw/eeglab_sample/eeglab_data.set").exists():
        pytest.skip("测试数据缺失，先运行 scripts/fetch_test_data.py")
    completed = subprocess.run(
        [sys.executable, str(SCRIPT)], capture_output=True, text=True,
        cwd=str(PROJECT_ROOT), timeout=900, env=subprocess_env,
    )
    if completed.returncode != 0:
        pytest.fail(f"半合成验证脚本失败：{completed.stderr[-800:]}")
    return json.loads(REPORT.read_text(encoding="utf-8"))


def test_validation_subprocess_limits_openblas_threads(subprocess_env):
    """审查 01 M1：子进程必须限制 OpenBLAS 线程，默认环境才能复现全部测试。"""
    assert subprocess_env["OPENBLAS_NUM_THREADS"] == "1"


def test_v01_bad_channel_precision(validation_report):
    value = validation_report["V-01_bad_channel_precision"]
    assert 0.0 <= value <= 1.0
    assert validation_report["detection"]["true_positive"]


def test_v02_bad_channel_recall(validation_report):
    value = validation_report["V-02_bad_channel_recall"]
    assert 0.0 <= value <= 1.0
    truth = validation_report["injection_truth"]["bad_channels_truth"]
    detected = validation_report["detection"]["detected"]
    expected = len(set(truth) & set(detected)) / len(truth)
    assert value == pytest.approx(expected, rel=1e-9)


def test_v03_recovery_correlation(validation_report):
    value = validation_report["V-03_recovery_correlation"]
    assert -1.0 <= value <= 1.0


def test_v04_recovery_rmse(validation_report):
    assert validation_report["V-04_recovery_rmse"] > 0
    assert validation_report["V-04_rmse_over_clean_std"] > 0


def test_validation_records_injection_truth(validation_report):
    truth = validation_report["injection_truth"]
    for key in (
        "seed", "flat_channels", "noisy_channels", "bad_channels_truth",
        "line_noise_channels", "line_noise_hz", "drift_channels", "drift_hz",
        "eog_template_channels", "eog_template_onsets_s",
    ):
        assert key in truth
    assert truth["line_noise_hz"] == 50.0
    assert len(truth["bad_channels_truth"]) == 4
    post_z = validation_report["post_ica_variance_z"]
    assert post_z
    assert "Oz" in post_z
    assert validation_report["post_ica_oz_z"] == pytest.approx(post_z["Oz"])
    assert validation_report["post_ica_max_variance_z"] is not None


def test_validation_reports_false_positives_openly(validation_report):
    detection = validation_report["detection"]
    assert "false_positive" in detection
    assert "note" in detection