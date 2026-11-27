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
import numpy as np  # noqa: E402

from analysis.spectral_param import fit_aperiodic  # noqa: E402
from core.config import load_config  # noqa: E402
from core.pipeline import run_pipeline  # noqa: E402
from metrics.values import welch_psd  # noqa: E402
from preprocess.epoch import run_epoch  # noqa: E402
from reading.loader import load  # noqa: E402

DATASETS = {
    "physionet_S001R01": PROJECT_ROOT / "data/raw/physionet_eegmmidb/S001R01.edf",
    "physionet_S001R04": PROJECT_ROOT / "data/raw/physionet_eegmmidb/S001R04.edf",
    "eeglab_sample": PROJECT_ROOT / "data/raw/eeglab_sample/eeglab_data.set",
}
METRIC_KEYS = [
    "M-HC-01", "M-HC-02", "M-HC-03", "M-HC-04",
    "M-FIL-01", "M-FIL-02", "M-BAD-01",
    "M-ICA-01", "M-ICA-03", "M-ICA-04", "M-ICA-05", "M-EPO-01",
    "M-PSD-01", "M-PSD-02",
]
PERCENTILES = (5, 25, 50, 75, 90, 95)
KEEP_THRESHOLDS_UV = (150, 200, 250, 300)


def percentiles(values: np.ndarray) -> dict[str, float | int] | None:
    clean = [float(v) for v in np.asarray(values).ravel() if np.isfinite(v)]
    if not clean:
        return None
    return {
        f"p{q}": round(float(np.percentile(clean, q)), 6) for q in PERCENTILES
    } | {"n": len(clean), "min": round(min(clean), 6), "max": round(max(clean), 6)}


def epoch_ptp_distribution(result) -> dict:
    """未被拒绝的 epoch 峰峰值分布（审查 01 M6 持久化用）。"""
    if result.processed_raw is None or result.meta.get("is_epoched"):
        return {}
    wide = load_config()
    wide["preprocess"]["epoch"]["reject_peak_to_peak_uv"] = 1e9
    epochs, _ = run_epoch(result.processed_raw, wide, order=11, meta=result.meta)
    if not isinstance(epochs, mne.BaseEpochs) or len(epochs) == 0:
        return {}
    data = epochs.get_data(picks="eeg")
    ptp = np.ptp(data, axis=2).max(axis=1) * 1e6
    return {
        "percentiles_uv": percentiles(ptp),
        "keep_counts": {
            str(threshold): int(np.sum(ptp <= threshold))
            for threshold in KEEP_THRESHOLDS_UV
        },
        "note": "reject 设为 1e9 得到的未拒绝 epoch；keep_counts 为 ≤阈值 的 epoch 数。",
    }


def fooof_example(config: dict) -> dict:
    """OI-08 实测示例：EEGLAB 前 30 s、跨通道平均 PSD 的 FOOOF 拟合值。"""
    path = DATASETS["eeglab_sample"]
    if not path.exists():
        return {}
    raw, _, _ = load(path, config)
    crop = raw.copy().crop(0, 30).load_data()
    freqs, psd = welch_psd(crop, 1.0, 40.0, 4.0)
    fit = fit_aperiodic(freqs, psd.mean(axis=0), (1.0, 40.0), config)
    return {
        "source": str(path.relative_to(PROJECT_ROOT)),
        "crop_seconds": 30.0,
        "caliber": "Welch PSD（1–40 Hz，4 s 窗）跨 EEG 通道平均后做 FOOOF.fit",
        "backend": fit["backend"],
        "backend_version": fit["backend_version"],
        "available": fit["available"],
        "r_squared": fit["r_squared"],
        "error": fit["error"],
        "exponent": fit["exponent"],
        "offset": fit["offset"],
        "n_peaks": len(fit["peaks"]),
        "peaks": fit["peaks"],
    }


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
            "epoch_ptp_uv": epoch_ptp_distribution(result),
        }
        report["datasets"][name] = entry  # type: ignore[index]
        print(f"[ok] {name}: {elapsed:.2f}s, {len(result.records)} records")

    report["fooof_example"] = fooof_example(config)

    out = PROJECT_ROOT / "outputs" / "calibration_stage1.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"saved: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())