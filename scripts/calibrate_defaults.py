"""阶段 1 默认参数校准实测。

在真实测试数据集上以默认配置运行流水线，收集各步指标取值与耗时，
输出 JSON 作为 specs/02-pipeline.md 的参数依据。

用法：.venv/Scripts/python.exe scripts/calibrate_defaults.py
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

import mne  # noqa: E402

from core.config import load_config  # noqa: E402
from core.pipeline import run_pipeline  # noqa: E402

DATASETS = {
    "physionet_S001R01": PROJECT_ROOT / "data/raw/physionet_eegmmidb/S001R01.edf",
    "physionet_S001R04": PROJECT_ROOT / "data/raw/physionet_eegmmidb/S001R04.edf",
    "eeglab_sample": PROJECT_ROOT / "data/raw/eeglab_sample/eeglab_data.set",
}
METRIC_KEYS = [
    "M-HC-01", "M-HC-02", "M-HC-03", "M-HC-04",
    "M-FIL-01", "M-FIL-02", "M-BAD-01",
    "M-ICA-01", "M-ICA-03", "M-ICA-04", "M-ICA-05", "M-EPO-01",
]


def main() -> int:
    mne.set_log_level("ERROR")
    config = load_config()
    report: dict[str, object] = {"config_seed": config["meta"]["seed"], "datasets": {}}
    for name, path in DATASETS.items():
        if not path.exists():
            print(f"[skip] {name}: 数据缺失，先运行 scripts/fetch_test_data.py")
            continue
        start = time.perf_counter()
        result = run_pipeline(path, config)
        elapsed = time.perf_counter() - start
        metrics: dict[str, object] = {}
        for record in result.records:
            for key in METRIC_KEYS:
                if key in record.metrics_after:
                    metrics[key] = record.metrics_after[key]
        epoch = result.record("S11_epoch")
        classify = result.record("S09_ica_classify")
        apply_record = result.record("S10_ica_apply")
        entry = {
            "total_duration_s": round(elapsed, 3),
            "step_durations_s": {r.step_id: round(r.duration_s, 3) for r in result.records},
            "step_status": {r.step_id: r.status for r in result.records},
            "metrics": metrics,
            "summary": {
                "n_channels": result.summary["n_channels"],
                "sfreq": result.summary["sfreq"],
                "duration_s": result.summary["duration_s"],
                "n_events": result.summary["n_events"],
                "raw_screen_channels": result.summary["raw_screen_channels"],
                "effective_duration_s": result.summary["effective_duration_s"],
            },
            "bads_for_interpolation": result.record("S05_bads_detect").metrics_after["bads_for_interpolation"],
            "ic_method": classify.metrics_after["method"],
            "ic_rejected": classify.metrics_after["M-ICA-02"],
            "epoch_retention": epoch.metrics_after.get("M-EPO-01"),
            "epoch_keep_total": [epoch.metrics_after.get("n_keep"), epoch.metrics_after.get("n_total")],
            "epoch_reject_reasons": epoch.metrics_after.get("M-EPO-02"),
            "eog_projected_variance": [
                apply_record.metrics_after.get("eog_projected_variance_before"),
                apply_record.metrics_after.get("eog_projected_variance_after"),
            ],
            "frontal_variance": [
                apply_record.metrics_after.get("frontal_variance_before"),
                apply_record.metrics_after.get("frontal_variance_after"),
            ],
            "no_eog_limitation_note": apply_record.metrics_after.get("no_eog_limitation_note"),
        }
        report["datasets"][name] = entry  # type: ignore[index]
        print(f"[ok] {name}: {elapsed:.2f}s, {len(result.records)} records")

    out = PROJECT_ROOT / "outputs" / "calibration_stage1.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"saved: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())