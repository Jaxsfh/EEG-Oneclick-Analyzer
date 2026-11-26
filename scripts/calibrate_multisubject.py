"""多被试阈值校准（阶段 2）。

用户要求：阈值校准至少用多个被试，并重新核对阶段 1 只靠单条记录定的 reject_peak_to_peak_uv。
对 S001~S006 的 R01/R04 跑完整流程，收集 18 项指标分布与 epoch 峰峰值分布。

用法：.venv/Scripts/python.exe scripts/calibrate_multisubject.py [--subjects 6]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

import mne  # noqa: E402
import numpy as np  # noqa: E402

from core.config import load_config  # noqa: E402
from core.pipeline import run_pipeline  # noqa: E402
from metrics.rating import METRIC_REGISTRY  # noqa: E402

CACHE = PROJECT_ROOT / "data" / "raw" / "physionet_eegmmidb"
EEGLAB = PROJECT_ROOT / "data" / "raw" / "eeglab_sample" / "eeglab_data.set"
PERCENTILES = (5, 25, 50, 75, 90, 95)


def percentiles(values: list[float]) -> dict[str, float] | None:
    clean = [v for v in values if isinstance(v, (int, float)) and np.isfinite(v)]
    if not clean:
        return None
    return {
        f"p{q}": round(float(np.percentile(clean, q)), 6) for q in PERCENTILES
    } | {"n": len(clean), "min": round(float(min(clean)), 6), "max": round(float(max(clean)), 6)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--subjects", type=int, default=6)
    args = parser.parse_args()
    mne.set_log_level("ERROR")
    config = load_config()

    files: list[Path] = []
    for index in range(1, args.subjects + 1):
        for run in ("R01", "R04"):
            path = CACHE / f"S{index:03d}{run}.edf"
            if path.exists():
                files.append(path)
    if EEGLAB.exists():
        files.append(EEGLAB)
    if not files:
        print("[FAIL] 无校准数据，先运行 scripts/fetch_calibration_subjects.py")
        return 1

    metric_values: dict[str, list] = {key: [] for key in METRIC_REGISTRY}
    per_subject: dict[str, dict] = {}
    ptp_by_subject: dict[str, list[float]] = {}
    durations: list[float] = []

    for path in files:
        start = time.perf_counter()
        result = run_pipeline(path, config)
        elapsed = time.perf_counter() - start
        durations.append(elapsed)
        rows = {row["metric_id"]: row["value"] for row in result.analysis["metrics"]["table"]}
        for key in METRIC_REGISTRY:
            value = rows.get(key)
            if isinstance(value, (int, float)):
                metric_values[key].append(float(value))
        per_subject[path.stem] = {
            "duration_s": round(elapsed, 3),
            "metrics": {k: v for k, v in rows.items() if isinstance(v, (int, float))},
            "epoch_retention": result.record("S11_epoch").metrics_after.get("M-EPO-01"),
            "bads_for_interpolation": result.record("S05_bads_detect").metrics_after["bads_for_interpolation"],
        }
        print(f"[ok] {path.stem} {elapsed:.2f}s", flush=True)

        if path.stem.endswith("R04") or path.suffix == ".set":
            wide = load_config()
            wide["preprocess"]["epoch"]["reject_peak_to_peak_uv"] = 1e9
            full = run_pipeline(path, wide)
            if isinstance(full.data, mne.BaseEpochs) and len(full.data) > 0:
                data = full.data.get_data(picks="eeg")
                ptp = np.ptp(data, axis=2).max(axis=1) * 1e6
                ptp_by_subject[path.stem] = ptp.tolist()

    pooled_ptp = [v for values in ptp_by_subject.values() for v in values]
    keep_rates = {}
    for threshold in (150, 200, 250, 300, 400):
        keeps = [
            float(np.mean(np.asarray(values) <= threshold))
            for values in ptp_by_subject.values() if values
        ]
        keep_rates[str(threshold)] = {
            "pooled_keep_rate": round(float(np.mean([np.mean(np.asarray(v) <= threshold) for v in ptp_by_subject.values() if v])), 4),
            "per_subject_mean": round(float(np.mean(keeps)), 4) if keeps else None,
            "per_subject_min": round(float(min(keeps)), 4) if keeps else None,
        }

    report = {
        "n_files": len(files),
        "n_subjects": args.subjects,
        "files": [p.stem for p in files],
        "metric_distributions": {key: percentiles(values) for key, values in metric_values.items()},
        "ptp_percentiles_by_subject": {key: percentiles(values) for key, values in ptp_by_subject.items()},
        "ptp_pooled": percentiles(pooled_ptp),
        "reject_threshold_keep_rates": keep_rates,
        "total_duration_s": round(float(sum(durations)), 2),
        "max_duration_s": round(float(max(durations)), 2),
        "per_subject": per_subject,
    }
    out = PROJECT_ROOT / "outputs" / "calibration_multisubject.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"saved: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())