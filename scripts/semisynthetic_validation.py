"""半合成注入验证（计划书 6.2.1，V-01~V-04）。

取较干净的真实数据，注入已知的 50 Hz 噪声、眼电模板、坏道、慢漂移，
跑完整流程，评估坏道检出精确率/召回率与恢复信号质量。

**真值与口径**：
- 坏道真值 = 注入的平坦通道 + 高噪声通道。真实数据本身可能另有坏道，
  这些会被算作「假阳性」，脚本会单独列出供判断，不掩盖。
- 恢复信号对比用**同一流程处理后的干净数据**作参考，以隔离伪迹去除效果；
  同时给出与**原始未处理干净信号**的对比作为次要口径（含滤波/重参考的合法改变）。

用法：.venv/Scripts/python.exe scripts/semisynthetic_validation.py
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

import mne  # noqa: E402
import numpy as np  # noqa: E402

from core.config import load_config  # noqa: E402
from core.pipeline import run_pipeline  # noqa: E402
from healthcheck.checks import detect_noisy_channels  # noqa: E402
from reading.loader import eeg_data, eeg_names, load  # noqa: E402

CLEAN_SOURCE = PROJECT_ROOT / "data/raw/eeglab_sample/eeglab_data.set"
CROP_SECONDS = 60.0


def inject(raw: mne.io.BaseRaw, seed: int) -> tuple[mne.io.BaseRaw, dict]:
    """注入已知伪迹。只改信号，不伪造数据集基底（基底是真实公开数据）。"""
    rng = np.random.default_rng(seed)
    names = eeg_names(raw)
    data = raw.get_data().copy()
    sfreq = float(raw.info["sfreq"])
    times = raw.times
    index = {name: i for i, name in enumerate(raw.ch_names)}

    picks = rng.choice(len(names), size=12, replace=False)
    flat = [names[picks[0]], names[picks[1]]]
    noisy = [names[picks[2]], names[picks[3]]]
    line = [names[picks[4]], names[picks[5]], names[picks[6]]]
    drift = [names[picks[7]], names[picks[8]], names[picks[9]]]
    frontal = [names[picks[10]], names[picks[11]]]

    for name in flat:
        data[index[name]] = 0.0
    for name in noisy:
        data[index[name]] = data[index[name]] * 30.0 + rng.normal(0, 200e-6, data.shape[1])
    for name in line:
        data[index[name]] += 80e-6 * np.sin(2 * np.pi * 50.0 * times)
    for name in drift:
        data[index[name]] += 150e-6 * np.sin(2 * np.pi * 0.1 * times)
    blink_times = np.arange(1.0, times[-1] - 1.0, 3.0)
    template = np.zeros_like(times)
    for onset in blink_times:
        template += 120e-6 * np.exp(-0.5 * ((times - onset) / 0.06) ** 2)
    for name in frontal:
        data[index[name]] += template

    injected = mne.io.RawArray(data, raw.info.copy(), verbose="ERROR")
    injected.set_annotations(raw.annotations.copy())
    truth = {
        "seed": seed,
        "flat_channels": flat,
        "noisy_channels": noisy,
        "bad_channels_truth": sorted(flat + noisy),
        "line_noise_channels": line,
        "line_noise_hz": 50.0,
        "line_noise_amplitude_uv": 80.0,
        "drift_channels": drift,
        "drift_hz": 0.1,
        "drift_amplitude_uv": 150.0,
        "eog_template_channels": frontal,
        "eog_template_amplitude_uv": 120.0,
        "eog_template_onsets_s": blink_times.tolist(),
        "noisy_scale": 30.0,
        "noisy_extra_std_uv": 200.0,
    }
    return injected, truth


def export_set(raw: mne.io.BaseRaw, directory: Path, name: str) -> Path:
    path = directory / f"{name}.set"
    mne.export.export_raw(path, raw, fmt="eeglab", overwrite=True, verbose="ERROR")
    return path


def correlation_and_rmse(recovered: np.ndarray, reference: np.ndarray) -> tuple[float, float]:
    correlations = []
    for a, b in zip(recovered, reference):
        if a.std() == 0 or b.std() == 0:
            continue
        correlations.append(float(np.corrcoef(a, b)[0, 1]))
    correlation = float(np.mean(correlations)) if correlations else float("nan")
    rmse = float(np.sqrt(np.mean((recovered - reference) ** 2)))
    return correlation, rmse


def main() -> int:
    mne.set_log_level("ERROR")
    if not CLEAN_SOURCE.exists():
        print(f"[FAIL] 干净基底数据缺失：{CLEAN_SOURCE}。先运行 scripts/fetch_test_data.py")
        return 1
    config = load_config()
    seed = int(config["meta"]["seed"])

    clean_raw, clean_meta, _ = load(CLEAN_SOURCE, config)
    clean_raw = clean_raw.crop(0, CROP_SECONDS).load_data()
    injected_raw, truth = inject(clean_raw, seed)

    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        clean_path = export_set(clean_raw, directory, "clean")
        injected_path = export_set(injected_raw, directory, "injected")
        clean_result = run_pipeline(clean_path, config)
        injected_result = run_pipeline(injected_path, config)

    detected = list(injected_result.record("S05_bads_detect").metrics_after["bads_for_interpolation"])
    truth_bads = set(truth["bad_channels_truth"])
    detected_set = set(detected)
    true_positive = sorted(truth_bads & detected_set)
    false_positive = sorted(detected_set - truth_bads)
    false_negative = sorted(truth_bads - detected_set)
    precision = len(true_positive) / len(detected_set) if detected_set else 0.0
    recall = len(true_positive) / len(truth_bads) if truth_bads else 0.0

    clean_processed = eeg_data(clean_result.processed_raw)
    injected_processed = eeg_data(injected_result.processed_raw)
    post_names = eeg_names(injected_result.processed_raw)
    _, post_max_z, post_z, post_z_reason = detect_noisy_channels(
        injected_result.processed_raw, config
    )
    post_z_values = (
        {name: float(value) for name, value in zip(post_names, np.round(post_z, 6))}
        if post_z is not None else {}
    )

    corr_primary, rmse_primary = correlation_and_rmse(injected_processed, clean_processed)
    clean_original = eeg_data(clean_raw)
    corr_secondary, rmse_secondary = correlation_and_rmse(injected_processed, clean_original)
    clean_std = float(clean_original.std())

    channel_names = eeg_names(clean_result.processed_raw)
    per_channel: dict[str, dict] = {}
    for index, name in enumerate(channel_names):
        residual = injected_processed[index] - clean_processed[index]
        rmse_channel = float(np.sqrt(np.mean(residual ** 2)))
        std_channel = float(clean_processed[index].std())
        per_channel[name] = {
            "rmse_v": rmse_channel,
            "clean_processed_std_v": std_channel,
            "rmse_over_clean_processed_std": (
                rmse_channel / std_channel if std_channel > 0 else None
            ),
        }
    ranked = sorted(per_channel.items(), key=lambda item: item[1]["rmse_v"], reverse=True)
    top_channel, top_stats = ranked[0]
    second_rmse = ranked[1][1]["rmse_v"] if len(ranked) > 1 else None
    kept_indices = [i for i, name in enumerate(channel_names) if name not in truth_bads]
    residual_kept = (injected_processed - clean_processed)[kept_indices]
    rmse_excluding = float(np.sqrt(np.mean(residual_kept ** 2))) if kept_indices else None

    report = {
        "source": str(CLEAN_SOURCE.relative_to(PROJECT_ROOT)),
        "crop_seconds": CROP_SECONDS,
        "injection_truth": truth,
        "detection": {
            "detected": detected,
            "true_positive": true_positive,
            "false_positive": false_positive,
            "false_negative": false_negative,
            "note": "假阳性中可能含真实数据本身的坏道，需人工判断，不自动剔除。",
        },
        "V-01_bad_channel_precision": precision,
        "V-02_bad_channel_recall": recall,
        "V-03_recovery_correlation": corr_primary,
        "V-04_recovery_rmse": rmse_primary,
        "V-04_rmse_over_clean_std": rmse_primary / clean_std if clean_std > 0 else None,
        "per_channel_rmse": per_channel,
        "rmse_attribution": {
            "top_channel": top_channel,
            "top_rmse_v": top_stats["rmse_v"],
            "second_channel": ranked[1][0] if len(ranked) > 1 else None,
            "second_rmse_v": second_rmse,
            "top_over_second": (
                top_stats["rmse_v"] / second_rmse
                if second_rmse and second_rmse > 0 else None
            ),
            "excluded_channels": sorted(truth_bads),
            "rmse_excluding_injected_bads_v": rmse_excluding,
            "rmse_excluding_injected_bads_over_clean_std": (
                rmse_excluding / clean_std
                if rmse_excluding is not None and clean_std > 0 else None
            ),
            "note": "排除注入坏道真值后的全局 RMSE 仅用于归因，不替代 V-04 主指标。",
        },
        "secondary_vs_unprocessed_clean": {
            "correlation": corr_secondary,
            "rmse": rmse_secondary,
            "note": "含滤波与重参考的合法改变，非纯伪迹去除效果。",
        },
        "clean_signal_std": clean_std,
        "post_ica_variance_z": post_z_values,
        "post_ica_max_variance_z": post_max_z,
        "post_ica_z_unavailable_reason": post_z_reason,
        "post_ica_oz_z": post_z_values.get("Oz"),
        "post_ica_z_note": "插值与 ICA 之后重算的逐通道方差 z，用于归因 S05 漏检时点；不代表 S05 当时输入。",
        "caliber_note": "主口径：同一流程处理后、分段前的 Raw 作参考，隔离伪迹去除效果，避免 epoch 全拒导致无数据。",
        "epoch_retention_injected": injected_result.record("S11_epoch").metrics_after.get("M-EPO-01"),
        "epoch_retention_clean": clean_result.record("S11_epoch").metrics_after.get("M-EPO-01"),
    }
    out = PROJECT_ROOT / "outputs" / "semisynthetic_validation.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"V-01 precision = {precision:.4f}")
    print(f"V-02 recall    = {recall:.4f}")
    print(f"V-03 corr      = {corr_primary:.4f}")
    print(f"V-04 RMSE      = {rmse_primary:.6e} V ({rmse_primary / clean_std:.4f} x clean std)")
    print(f"TP={true_positive} FP={false_positive} FN={false_negative}")
    print(f"saved: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())