"""FR-08 HTML 报告与 PDF 导出。规范：01-requirements.md FR-08、05-ui-report.md 第 2 节。"""

from __future__ import annotations

from copy import deepcopy

import pytest
from pypdf import PdfReader

from core.pipeline import run_pipeline
from export.report import (
    ReportError,
    build_report,
    export_pdf,
    resolve_pdf_fonts,
    write_report,
)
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


@pytest.fixture
def fresh_report_result(eeglab_set, default_config):
    """每个原地篡改测试独立运行，避免污染共享 fixture。"""
    return run_pipeline(eeglab_set, default_config)


def test_fr08_report_sections_complete(report_pipeline, default_config):
    bundle = build_report(report_pipeline, default_config)
    for section in SECTIONS:
        assert section in bundle.html
    assert len(bundle.context["metrics"]) == 18
    assert bundle.context["interpretation"]
    assert len(bundle.context["spectrum"]["band_rows"]) == 5
    assert bundle.context["spectrum"]["psd_image"]
    assert len(bundle.context["spectrum"]["topomaps"]) == 5
    assert "mean PSD" not in bundle.html
    assert "平均 PSD" in bundle.html
    assert "table-layout: fixed" in bundle.html
    assert "<colgroup>" in bundle.html and "<thead>" in bundle.html
    assert bundle.context["erp"]["available"] is True
    assert bundle.context["methods"]
    assert bundle.context["limitations"]


def test_fr08_required_sections_content(report_pipeline, default_config):
    """审查 02 M1：概览体检/配置、预处理两口径、频谱绝对功率必须真实存在。"""
    bundle = build_report(report_pipeline, default_config)
    html = bundle.html
    for token in (
        "体检摘要", "原始数据初筛", "用于插值的坏道",
        "数据指纹（fingerprint）", "输入文件 SHA256（复现包校验用）",
        "配置快照摘要", "平均绝对功率", "µV²", "事件语义", "信度不足，不予解读",
    ):
        assert token in html, token
    assert any(row["step_id"] == "S02_healthcheck" for row in bundle.context["preprocess"])
    assert any(row["metric_id"] == "M-ICA-04" and "e-13" in row["value"] for row in bundle.context["metrics"])
    info = next(row for row in bundle.context["metrics"] if row["metric_id"] == "M-ICA-01")
    assert "信息项（不评级" in info["calibrated"]
    mhc01 = next(row for row in bundle.context["metrics"] if row["metric_id"] == "M-HC-01")
    assert "绿 ≤" in mhc01["thresholds"] and "lower" not in mhc01["thresholds"]
    assert "{'" not in html
    assert "higher" not in html and "lower" not in html
    assert "M-HC-03_unavailable_reason" not in html
    assert "z_threshold_source" not in html
    assert "M-HC-03 不可用原因" in html
    assert "z 阈值来源" in html
    assert "（信度不足，仅供参考）" in html
    flat = next(
        row for row in bundle.context["health_summary"]
        if row["label"].startswith("平坦通道")
    )
    assert flat["value"] == "无"
    mica01 = next(row for row in bundle.context["metrics"] if row["metric_id"] == "M-ICA-01")
    assert mica01["value"].isdigit(), mica01["value"]
    s05 = next(row for row in bundle.context["preprocess"] if row["step_id"] == "S05_bads_detect")
    n_bad = next(pair for pair in s05["metrics"] if pair["key"] == "坏道数")
    assert n_bad["value"].isdigit(), n_bad["value"]
    s09 = next(row for row in bundle.context["preprocess"] if row["step_id"] == "S09_ica_classify")
    rejected = next(pair for pair in s09["metrics"] if pair["key"].startswith("M-ICA-01"))
    assert rejected["value"].isdigit(), rejected["value"]
    for word in default_config["interpret"]["forbidden_words"]:
        assert word not in html, word


def test_fr08_preprocess_labels_are_contextual(report_pipeline, default_config):
    """审查 03 M1：同名键按步骤消歧，不得把 n_total/M-HC-02/M-EPO-* 误标。"""
    bundle = build_report(report_pipeline, default_config)
    html = bundle.html
    for wrong in (
        "通道总数: 154",
        "M-HC-02 初筛坏道比例",
        "M-EPO-01 保留 trial 数",
        "M-EPO-02 拒绝比例",
    ):
        assert wrong not in html, wrong
    for right in (
        "候选 epoch 数: 154",
        "平坦通道数: 0",
        "epoch 保留率: 1.0000",
        "拒绝原因分布: 无",
    ):
        assert right in html, right


def test_fr08_semisynthetic_summary_in_limitations(report_pipeline, default_config):
    """审查 03 M3：第 8 节展示工具基准 V-01~V-04 实测值、未达标与来源。"""
    bundle = build_report(report_pipeline, default_config)
    html = bundle.html
    for token in (
        "工具基准验证摘要", "V-01", "V-02", "0.7500",
        "V-03", "0.5019", "V-04", "3.2113",
        "OI-27", "outputs/semisynthetic_validation.json",
        "仅代表工具基准测试结果，非当前用户数据表现",
    ):
        assert token in html, token
    for word in default_config["interpret"]["forbidden_words"]:
        assert word not in html, word


def test_fr08_report_fails_on_section_tamper(report_pipeline, default_config):
    """审查 02 M2：ERP 峰值、1/f exponent、频段绝对/相对功率被篡改均须失败。"""
    cases = ("erp_peak", "exponent", "band_absolute", "band_relative")
    for case in cases:
        analysis = deepcopy(report_pipeline.analysis)
        if case == "erp_peak":
            analysis["erp"]["conditions"]["square"]["peaks"][0]["peak_amplitude_uv"] += 1000.0
            tampered = override_analysis(report_pipeline, erp=analysis["erp"])
        else:
            if case == "exponent":
                analysis["spectrum"]["aperiodic_fit"][0]["exponent"] += 10.0
            elif case == "band_absolute":
                analysis["spectrum"]["band_power_absolute_uv2"]["alpha"][0] += 1.0
            else:
                analysis["spectrum"]["band_power_relative"]["alpha"][0] += 0.1
            tampered = override_analysis(report_pipeline, spectrum=analysis["spectrum"])
        with pytest.raises(ReportError):
            build_report(tampered, default_config)


def test_fr08_inplace_erp_peak_tamper_fails(fresh_report_result, default_config):
    """M2 原地篡改：不经过 override_analysis/深拷贝，直接改原始 result.analysis。"""
    result = fresh_report_result
    condition = next(iter(result.analysis["erp"]["conditions"]))
    record_peaks = result.record("S13_erp").metrics_after["per_condition"][condition]["peaks"]
    assert record_peaks is not result.analysis["erp"]["conditions"][condition]["peaks"]
    result.analysis["erp"]["conditions"][condition]["peaks"][0]["peak_amplitude_uv"] += 1000.0
    with pytest.raises(ReportError):
        build_report(result, default_config)


def test_fr08_inplace_exponent_tamper_fails(fresh_report_result, default_config):
    result = fresh_report_result
    record_fits = result.record("S12_spectrum").metrics_after["aperiodic_fit"]
    assert record_fits is not result.analysis["spectrum"]["aperiodic_fit"]
    result.analysis["spectrum"]["aperiodic_fit"][0]["exponent"] += 10.0
    with pytest.raises(ReportError):
        build_report(result, default_config)


def test_fr08_inplace_band_absolute_tamper_fails(fresh_report_result, default_config):
    result = fresh_report_result
    record_absolute = result.record("S12_spectrum").metrics_after["band_power_absolute_uv2"]
    assert record_absolute is not result.analysis["spectrum"]["band_power_absolute_uv2"]
    result.analysis["spectrum"]["band_power_absolute_uv2"]["alpha"][0] *= 2.0
    with pytest.raises(ReportError):
        build_report(result, default_config)


def test_fr08_inplace_band_relative_tamper_fails(fresh_report_result, default_config):
    result = fresh_report_result
    record_relative = result.record("S12_spectrum").metrics_after["band_power_relative"]
    assert record_relative is not result.analysis["spectrum"]["band_power_relative"]
    result.analysis["spectrum"]["band_power_relative"]["alpha"][0] += 0.1
    with pytest.raises(ReportError):
        build_report(result, default_config)


def test_fr08_full_spectrum_and_erp_details(report_pipeline, default_config):
    """v1.0：报告保留均值表，同时提供逐通道与全部峰值明细。"""
    bundle = build_report(report_pipeline, default_config)
    spectrum = report_pipeline.analysis["spectrum"]
    context = bundle.context["spectrum"]
    assert len(context["channel_absolute_rows"]) == len(spectrum["ch_names"])
    assert len(context["channel_relative_rows"]) == len(spectrum["ch_names"])
    assert len(context["fit_rows"]) == len(spectrum["aperiodic_fit"])
    assert all(
        set(row) >= {"offset", "exponent", "r_squared", "error"}
        for row in context["fit_rows"]
    )
    assert sum(
        len(row["peaks"]) for row in bundle.context["erp"]["conditions"]
    ) == len(bundle.context["erp"]["all_peaks"])
    assert len(bundle.context["erp"]["all_peaks"]) > 5
    for token in (
        "逐通道绝对功率", "逐通道相对功率", "全部通道 1/f 拟合明细",
        "全部峰值明细", "lightbox", "data-action=\"zoom-in\"",
        "lightbox-ratio", "pointerdown", "dblclick", "wheel",
    ):
        assert token in bundle.html, token
    assert "<script src=" not in bundle.html
    assert "https://" not in bundle.html.lower()
    for word in default_config["interpret"]["forbidden_words"]:
        assert word not in bundle.html, word


def test_fr08_epoched_health_note(real_epoched_set, default_config):
    """M12：已分段输入必须在体检摘要注明 M-HC-04 口径。"""
    result = run_pipeline(real_epoched_set, default_config)
    assert result.summary["is_epoched"] is True
    bundle = build_report(result, default_config)
    assert "已分段输入，按总数据时长计，未做平坦修正" in bundle.html
    row = next(
        item for item in bundle.context["health_summary"]
        if item["label"].startswith("有效时长")
    )
    assert "已分段输入" in row["value"]


def test_fr08_report_fails_when_metric_source_is_none(report_pipeline, default_config):
    """来源记录为 None 时不得静默跳过：表值变非 None 必须失败。"""
    tampered = override_metric(report_pipeline, "M-BAD-01", 0.5)
    with pytest.raises(ReportError):
        build_report(tampered, default_config)


def test_fr08_interpretation_and_limitations_separated(report_pipeline, default_config):
    """审查 02 L6：R-LIM 不在第 6 节重复，统一归第 8 节。"""
    bundle = build_report(report_pipeline, default_config)
    assert not any(
        row["rule_id"].startswith("R-LIM-") for row in bundle.context["interpretation"]
    )
    assert any(
        row["rule_id"].startswith("R-LIM-") for row in bundle.context["limitations"]
    )
    assert "局限性与免责声明见第 8 节" in bundle.html


def test_fr08_iclabel_disclosure_in_report(report_pipeline, default_config):
    """审查 02 M14：方法描述与局限性披露 ICLabel 输入频带与验证范围。"""
    bundle = build_report(report_pipeline, default_config)
    assert "1–100 Hz" in bundle.html
    assert "1–40 Hz" in bundle.html
    assert "未在当前用户数据上做人工金标准准确率验证" in bundle.html
    assert any(
        row["rule_id"] == "方法局限" for row in bundle.context["limitations_extra"]
    )


def test_fr08_audit_chain_records(report_pipeline, default_config):
    """审查 02 M13：报告生成产出 S15/S16 并形成 S01–S16 链。"""
    bundle = build_report(report_pipeline, default_config)
    ids = [record.step_id for record in bundle.records]
    assert ids[:14] == [
        "S01_read", "S02_healthcheck", "S03_notch", "S04_bandpass",
        "S05_bads_detect", "S06_bads_interpolate", "S07_rereference",
        "S08_ica_fit", "S09_ica_classify", "S10_ica_apply", "S11_epoch",
        "S12_spectrum", "S13_erp", "S14_metrics",
    ]
    assert ids[-2:] == ["S15_interpret", "S16_report"]
    assert bundle.record.step_id == "S16_report"
    assert bundle.record.metrics_after["n_sections"] == 8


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


def test_fr08_erp_baseline_and_event_semantics_noted(report_pipeline, default_config):
    """审查 02 M5/M6：报告须注明基线来源与事件语义，质量表标注跨条件均值。"""
    bundle = build_report(report_pipeline, default_config)
    assert "本工具按配置施加基线" in bundle.html
    assert "事件语义" in bundle.html
    assert "反应锁定" in bundle.html
    assert "跨条件均值" in bundle.html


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
    font_names, text = _embedded_fonts_and_text(pdf_path)
    assert font_names, "报告 PDF 未嵌入 CJK 字体"
    assert "■" not in text and "□" not in text
    assert "一键分析报告" in text
    assert "图片可点击全屏放大" not in text
    assert "灯箱支持" not in text


def _embedded_fonts_and_text(pdf_path):
    reader = PdfReader(str(pdf_path))
    font_names: set[str] = set()
    text_parts: list[str] = []
    for page in reader.pages:
        text_parts.append(page.extract_text() or "")
        resources = page.get("/Resources") or {}
        for item in (resources.get("/Font") or {}).values():
            font = item.get_object()
            descriptor = font.get("/FontDescriptor")
            if descriptor is None:
                continue
            descriptor = descriptor.get_object()
            if descriptor.get("/FontFile2") or descriptor.get("/FontFile3"):
                font_names.add(str(font.get("/BaseFont")))
    return font_names, "\n".join(text_parts)


def test_fr08_pdf_cjk_font_embedded_and_symbols(tmp_path):
    """PDF 必须内嵌 CJK TrueType 字体，中文粗体与 µ²≤≥− 不得回退成方块。"""
    fonts = resolve_pdf_fonts()
    assert fonts.normal.is_file()
    assert fonts.bold.is_file()
    html = (
        "<html><head><meta charset='utf-8'><title>字体检查</title></head>"
        "<body><h1>中文粗体标题</h1>"
        "<p>µV² ≤ ≥ − αβ 脑电报告质量评级</p>"
        "<table><tr><th>表头中文</th></tr><tr><td>数据</td></tr></table>"
        "</body></html>"
    )
    pdf_path = export_pdf(html, tmp_path / "font_probe.pdf")
    font_names, text = _embedded_fonts_and_text(pdf_path)
    assert font_names, "PDF 未嵌入任何 TrueType 字体"
    assert "中文粗体标题" in text
    for token in ("µV²", "≤", "≥", "−", "表头中文"):
        assert token in text, token
    assert "\x00" not in text
    assert "■" not in text and "□" not in text
    if fonts.normal != fonts.bold:
        assert len(font_names) >= 2


def test_fr08_report_without_erp_section_noted(report_pipeline, default_config):
    result = override_analysis(report_pipeline, erp=None)
    result = override_record(result, "S13_erp", status="skipped", reason="数据无事件标记，ERP 置灰。")
    bundle = build_report(result, default_config)
    assert "5. ERP" in bundle.html
    assert "未执行 ERP" in bundle.html or "本章节未执行" in bundle.html