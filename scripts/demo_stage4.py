"""阶段 4 演示：EDF/SET 示例报告、无事件路径报告与一个复现包示例。

产物写入 outputs/demo/stage4/（运行产物，不入库）。用法：
.venv/Scripts/python.exe scripts/demo_stage4.py
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

import mne  # noqa: E402

from core.config import load_config  # noqa: E402
from core.pipeline import run_pipeline  # noqa: E402
from export.report import build_report, export_pdf, write_report  # noqa: E402
from export.repro import build_bundle  # noqa: E402
from reading.loader import load  # noqa: E402

DATASETS = {
    "eeglab_set": PROJECT_ROOT / "data/raw/eeglab_sample/eeglab_data.set",
    "physionet_edf": PROJECT_ROOT / "data/raw/physionet_eegmmidb/S001R04.edf",
}
OUTPUT = PROJECT_ROOT / "outputs" / "demo" / "stage4"


def _run_case(label: str, path: Path, config: dict, with_bundle: bool = False) -> dict:
    start = time.perf_counter()
    result = run_pipeline(path, config, figures_dir=OUTPUT / f"figures_{label}")
    bundle = build_report(result, config)
    html_path = write_report(bundle, OUTPUT / f"{label}_report.html")
    pdf_path = export_pdf(bundle.html, OUTPUT / f"{label}_report.pdf")
    zip_path = None
    if with_bundle:
        zip_bundle = build_bundle(
            result, path, OUTPUT / "repro_example.zip", records=bundle.records
        )
        zip_path = zip_bundle.path
    elapsed = time.perf_counter() - start
    try:
        input_label = str(path.relative_to(PROJECT_ROOT))
    except ValueError:
        input_label = path.name
    summary = {
        "label": label,
        "input": input_label,
        "n_channels": result.summary["n_channels"],
        "duration_s": result.summary["duration_s"],
        "n_events": result.summary["n_events"],
        "s11_status": result.record("S11_epoch").status,
        "s13_status": result.record("S13_erp").status,
        "html_bytes": html_path.stat().st_size,
        "pdf_bytes": pdf_path.stat().st_size,
        "bundle_bytes": zip_path.stat().st_size if zip_path else None,
        "elapsed_s": round(elapsed, 2),
    }
    print(json.dumps(summary, ensure_ascii=False))
    return summary


def _no_events_file(config: dict, directory: Path) -> Path:
    raw, _, _ = load(DATASETS["physionet_edf"], config)
    raw.crop(0, 30).load_data()
    raw.set_annotations(mne.Annotations([], [], []))
    path = directory / "physionet_no_events.edf"
    mne.export.export_raw(path, raw, fmt="edf", overwrite=True, verbose="ERROR")
    return path


def main() -> int:
    mne.set_log_level("ERROR")
    config = load_config()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    summaries = []
    for index, (label, path) in enumerate(DATASETS.items()):
        if not path.exists():
            print(f"[skip] {label}: 数据缺失，先运行 scripts/fetch_test_data.py")
            continue
        summaries.append(_run_case(label, path, config, with_bundle=(index == 0)))
    with tempfile.TemporaryDirectory(prefix="eeg_no_events_") as tmp:
        no_events = _no_events_file(config, Path(tmp))
        summaries.append(_run_case("physionet_no_events", no_events, config))
    (OUTPUT / "summary.json").write_text(
        json.dumps(summaries, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())