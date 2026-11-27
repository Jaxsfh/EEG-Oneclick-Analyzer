"""FR-08 HTML 报告与 PDF 导出。规范：01-requirements.md FR-08、05-ui-report.md 第 2 节。"""

from __future__ import annotations

import pytest

from core.pipeline import run_pipeline
from export.report import ReportError, build_report, export_pdf, write_report
from interpret_helpers import override_analysis, override_metric, override_record

SECTIONS = (
    "1. 概览",
    "2. 质量评级",
    "3. 预处理摘要",
    "4. 频谱",
    "5. ERP",
    "6. 解读",
    "7. 方法描述",
    "8. 局限性",
)


@pytest.fixture(scope="module")
def report_pipeline(eeglab_set, default_config, tmp_path_factory):
    figures = tmp_path_factory.mktemp("report_figures")
    return run_pipeline(eeglab_set, default_config, figures_dir=figures)


def test_fr08_report_sections_complete(report_pipeline, default_config):
    bundle = build_report(report_pipeline, default_config)
    for section in SECTIONS:
        assert section in bundle.html
    assert len(bundle.context["metrics"]) == 18
    assert bundle.context["interpretation"]
    assert len(bundle.context["spectrum"]["band_rows"]) == 5
    assert bundle.context["spectrum"]["psd_image"]
    assert bundle.context["erp"]["available"] is True
    assert bundle.context["methods"]
    assert bundle.context["limitations"]


def test_fr08_report_numbers_match_step_record(report_pipeline, default_config):
    bundle = build_report(report_pipeline, default_config)
    ledger = bundle.context["ledger"]
    assert ledger.entries
    ledger.verify()
    # 指标表的取值在 HTML 中出现（如 M-ICA-05 的百分比文本）
    row = next(item for item in bundle.context["metrics"] if item["metric_id"] == "M-ICA-05")
    assert row["value"] != "不可用"
    assert row["value"] in bundle.html


def test_fr08_report_fails_on_mismatch(report_pipeline, default_config):
    tampered = override_metric(report_pipeline, "M-ICA-05", 0.123)
    with pytest.raises(ReportError):
        build_report(tampered, default_config)


def test_fr08_limitations_section_present(report_pipeline, default_config):
    bundle = build_report(report_pipeline, default_config)
    assert "不用于临床判断" in bundle.html
    assert any(item["rule_id"] == "R-LIM-01" for item in bundle.context["limitations"])


def test_fr08_pdf_export(report_pipeline, default_config, tmp_path):
    bundle = build_report(report_pipeline, default_config)
    html_path = write_report(bundle, tmp_path / "report.html")
    assert html_path.exists()
    pdf_path = export_pdf(bundle.html, tmp_path / "report.pdf")
    assert pdf_path.exists()
    assert pdf_path.read_bytes()[:5] == b"%PDF-"
    assert pdf_path.stat().st_size > 1000


def test_fr08_report_without_erp_section_noted(report_pipeline, default_config):
    result = override_analysis(report_pipeline, erp=None)
    result = override_record(result, "S13_erp", status="skipped", reason="数据无事件标记，ERP 置灰。")
    bundle = build_report(result, default_config)
    assert "5. ERP" in bundle.html
    assert "未执行 ERP" in bundle.html or "本章节未执行" in bundle.html