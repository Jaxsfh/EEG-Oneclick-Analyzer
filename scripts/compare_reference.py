"""与 EEGLAB MATLAB 参考流程的数值对照（计划书 6.2.2，OI-17）。

前提已变：本机装有 MATLAB R2025b + EEGLAB 2026.1.0，参考值来自**真实 EEGLAB 运行**，
不是 MNE 复现，也不是引用文献。参考产出见 scripts/eeglab_reference.m 与 outputs/eeglab_reference.json。

用法：.venv/Scripts/python.exe scripts/compare_reference.py
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

import mne  # noqa: E402

from core.config import load_config  # noqa: E402
from core.pipeline import run_pipeline  # noqa: E402

REFERENCE = PROJECT_ROOT / "outputs" / "eeglab_reference.json"
EEGLAB_SET = PROJECT_ROOT / "data" / "raw" / "eeglab_sample" / "eeglab_data.set"
CHANNELS = ("FPz", "Cz", "Pz", "Oz")
CONDITIONS = ("square", "rt")


def find_peak(peaks, channel: str) -> dict | None:
    """参考侧 peaks 是按通道名索引的字典；本工具侧是列表。统一按大小写不敏感匹配。"""
    target = channel.upper()
    if isinstance(peaks, dict):
        for label, value in peaks.items():
            if str(label).upper() == target and isinstance(value, dict):
                return value
        return None
    for peak in peaks:
        label = peak.get("channel") or peak.get("label") or ""
        if str(label).upper() == target:
            return peak
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="与 EEGLAB 参考结果对照（FR-05/03-validation 2.2）")
    parser.add_argument(
        "--output",
        default=str(PROJECT_ROOT / "outputs" / "reference_comparison.json"),
        help="对照结果输出路径（默认写入 outputs/reference_comparison.json）",
    )
    args = parser.parse_args()

    mne.set_log_level("ERROR")
    if not REFERENCE.exists():
        print(f"[FAIL] 参考结果缺失：{REFERENCE}。先运行 scripts/eeglab_reference.m")
        return 1
    reference = json.loads(REFERENCE.read_text(encoding="utf-8"))
    config = load_config()
    result = run_pipeline(EEGLAB_SET, config)
    erp = result.analysis["erp"]
    if erp is None:
        print("[FAIL] 本工具未产出 ERP，无法对照")
        return 1

    main_variant = reference["variants"]["reference_main"]
    rows = []
    for condition in CONDITIONS:
        ref_condition = main_variant["conditions"][condition]
        our_condition = erp["conditions"].get(condition)
        if our_condition is None:
            continue
        for channel in CHANNELS:
            ref_peak = find_peak(ref_condition["peaks"], channel)
            our_peak = find_peak(our_condition["peaks"], channel)
            if ref_peak is None or our_peak is None:
                rows.append({"condition": condition, "channel": channel, "status": "missing"})
                continue
            ref_amp = float(ref_peak.get("peak_amplitude_uv", ref_peak.get("amplitude_uv")))
            ref_lat = float(ref_peak.get("peak_latency_ms", ref_peak.get("latency_ms")))
            our_amp = float(our_peak["peak_amplitude_uv"])
            our_lat = float(our_peak["peak_latency_ms"])
            rows.append({
                "condition": condition,
                "channel": channel,
                "status": "compared",
                "eeglab_amplitude_uv": ref_amp,
                "ours_amplitude_uv": our_amp,
                "amplitude_diff_uv": our_amp - ref_amp,
                "eeglab_latency_ms": ref_lat,
                "ours_latency_ms": our_lat,
                "latency_diff_ms": our_lat - ref_lat,
            })

    compared = [r for r in rows if r["status"] == "compared"]
    amp_diffs = [abs(r["amplitude_diff_uv"]) for r in compared]
    lat_diffs = [abs(r["latency_diff_ms"]) for r in compared]
    report = {
        "reference_source": "真实 EEGLAB 运行（非 MNE 复现、非文献引用）",
        "matlab_version": reference["matlab_version"],
        "eeglab_version": reference["eeglab_version"],
        "reference_generated_utc": reference["generated_utc"],
        "our_versions": result.records[0].software,
        "peak_search_window_ms": main_variant["conditions"]["square"]["peak_search_window_ms"],
        "rows": rows,
        "summary": {
            "n_compared": len(compared),
            "amplitude_abs_diff_max_uv": max(amp_diffs) if amp_diffs else None,
            "amplitude_abs_diff_mean_uv": sum(amp_diffs) / len(amp_diffs) if amp_diffs else None,
            "latency_abs_diff_max_ms": max(lat_diffs) if lat_diffs else None,
            "latency_abs_diff_mean_ms": sum(lat_diffs) / len(lat_diffs) if lat_diffs else None,
            "latency_exact_match_count": sum(1 for d in lat_diffs if d == 0.0),
        },
        "known_method_differences": reference.get("differences", []),
        "honesty_note": (
            "两侧 ICA 算法与随机种子不同（EEGLAB runica legacy rand state vs MNE infomax seed=42），"
            "成分不可一一对应；ICLabel 后端不同（matconvnet vs onnxruntime）。"
            "因此峰值差异属预期，本对照用于量化差异并核查量级与符号是否合理，不宣称数值一致。"
        ),
    }
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"compared {len(compared)} channel-condition pairs")
    print(json.dumps(report["summary"], ensure_ascii=False, indent=1))
    for row in compared:
        print(
            f"  {row['condition']:7s} {row['channel']:4s} "
            f"amp EEGLAB {row['eeglab_amplitude_uv']:+8.3f} / ours {row['ours_amplitude_uv']:+8.3f} "
            f"(diff {row['amplitude_diff_uv']:+7.3f} uV) | "
            f"lat {row['eeglab_latency_ms']:7.2f} / {row['ours_latency_ms']:7.2f} ms "
            f"(diff {row['latency_diff_ms']:+7.2f})"
        )
    print(f"saved: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())