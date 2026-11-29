"""FR-06 透明度开关与两档模式。规范：01-requirements.md FR-06、05-ui-report.md 第 1 节。"""

from __future__ import annotations

from pathlib import Path

import mne
import pytest
from streamlit.testing.v1 import AppTest

from core.config import load_config
from core.figures import comparison_display, save_comparison, select_channel_indices
from core.pipeline import run_pipeline
from reading.loader import InputError
from ui.theme import (
    BACKGROUND_PATH,
    BACKGROUND_SOURCE_PATH,
    background_data_uri,
    build_theme_css,
)
from ui.view import (
    apply_param_overrides,
    auto_drop_candidates,
    build_param_controls,
    build_view,
    erp_condition_rows,
    erp_peak_rows,
    select_upload_entry,
    spectrum_channel_rows,
    spectrum_fit_rows,
    with_drop_channels,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
APP = PROJECT_ROOT / "src" / "ui" / "app.py"


@pytest.fixture(scope="module")
def ui_pipeline(eeglab_set, default_config, tmp_path_factory):
    figures = tmp_path_factory.mktemp("ui_figures")
    return run_pipeline(eeglab_set, default_config, figures_dir=figures)


def test_fr06_toggle_off_renders_nothing(ui_pipeline):
    view = build_view(ui_pipeline, show_steps=False, show_log=False, mode="novice")
    assert view.step_sections == []
    assert view.log_rows == []


def test_fr06_toggle_on_before_after_figures(ui_pipeline):
    """审查 02 M9：S03–S13 中实际执行的步骤必须有非空图表。"""
    view = build_view(ui_pipeline, show_steps=True, show_log=False, mode="novice")
    assert len(view.step_sections) == 14
    core = {
        "S03_notch", "S04_bandpass", "S05_bads_detect", "S06_bads_interpolate",
        "S07_rereference", "S08_ica_fit", "S09_ica_classify", "S10_ica_apply",
        "S11_epoch", "S12_spectrum", "S13_erp",
    }
    records = {record.step_id: record for record in ui_pipeline.records}
    for step_id in core:
        record = records[step_id]
        if record.status in ("ok", "degraded"):
            assert record.figures, step_id
            for figure in record.figures:
                assert Path(figure["path"]).exists(), figure
                assert figure.get("caption"), figure
    for step_id, token in (
        ("S05_bads_detect", "坏道"), ("S08_ica_fit", "ICA"),
        ("S09_ica_classify", "分类"), ("S11_epoch", "分段"), ("S13_erp", "ERP"),
    ):
        captions = " ".join(figure.get("caption", "") for figure in records[step_id].figures)
        assert token in captions, (step_id, captions)
    assert view.log_rows == []


def test_fr06_log_contains_name_params_rationale(ui_pipeline):
    view = build_view(ui_pipeline, show_steps=False, show_log=True, mode="novice")
    assert len(view.log_rows) == 14
    for row in view.log_rows:
        assert row["name"]
        assert isinstance(row["params"], dict)
        assert row["reason"]


def test_fr06_novice_hides_param_controls(ui_pipeline, default_config):
    assert build_param_controls(default_config, "novice") == []
    view = build_view(ui_pipeline, True, True, "novice", default_config)
    assert view.param_controls == []


def test_fr06_expert_allows_param_edit(short_edf, default_config):
    controls = build_param_controls(default_config, "expert")
    assert controls
    updated = apply_param_overrides(default_config, {"preprocess.bandpass.l_freq": 2.0})
    assert updated["preprocess"]["bandpass"]["l_freq"] == 2.0
    result = run_pipeline(short_edf, updated)
    assert result.record("S04_bandpass").params["l_freq"] == 2.0
    assert result.config_snapshot["preprocess"]["bandpass"]["l_freq"] == 2.0


EXPERT_OVERRIDES = {
    "preprocess.notch.enabled": True,
    "preprocess.notch.freqs": [60.0],
    "preprocess.notch.width_hz": 1.5,
    "preprocess.bandpass.l_freq": 1.5,
    "preprocess.bandpass.h_freq": 35.0,
    "preprocess.bads.corr_threshold": 0.3,
    "healthcheck.noisy_z_threshold": 3.5,
    "preprocess.bads.interpolate": True,
    "preprocess.bads.interpolate_method": "spline",
    "preprocess.bads.min_neighbors": 3,
    "preprocess.bads.n_neighbors_for_metric": 5,
    "preprocess.rereference.method": "average",
    "preprocess.ica.enabled": True,
    "preprocess.ica.n_components": 10,
    "preprocess.ica.method": "infomax",
    "preprocess.ica.max_iter": 300,
    "preprocess.ica.fit_highpass_hz": 1.5,
    "preprocess.ica.min_channels": 8,
    "dl.ic_method": "iclabel",
    "dl.ic_threshold": 0.75,
    "dl.iclabel_min_channels": 16,
    "dl.rule_corr_threshold": 0.55,
    "dl.rule_kurtosis_threshold": 4.5,
    "preprocess.epoch.enabled": True,
    "preprocess.epoch.tmin": -0.1,
    "preprocess.epoch.tmax": 0.7,
    "preprocess.epoch.baseline": [-0.1, 0.0],
    "preprocess.epoch.reject_peak_to_peak_uv": 200.0,
    "preprocess.epoch.event_repeated": "drop",
    "spectrum.fmin": 2.0,
    "spectrum.fmax": 35.0,
    "spectrum.window_s": 3.0,
    "spectrum.spectral_param.enabled": True,
    "spectrum.spectral_param.peak_threshold": 2.5,
    "spectrum.spectral_param.max_n_peaks": 5,
    "spectrum.spectral_param.peak_width_limits": [1.0, 10.0],
    "spectrum.spectral_param.alpha_peak_search": [8.0, 12.0],
    "erp.baseline": [-0.1, 0.0],
    "erp.peak_search_window": [0.05, 0.5],
    "erp.min_trials": 20,
}


def test_fr06_expert_controls_cover_all_steps(short_edf, default_config):
    """审查 02 M10：专家控件覆盖 S03–S13，且每个覆盖进入 StepRecord.params。"""
    controls = build_param_controls(default_config, "expert")
    keys = {control["key"] for control in controls}
    assert keys == set(EXPERT_OVERRIDES)
    groups = {control["group"] for control in controls}
    assert groups == {
        "S03 陷波", "S04 带通", "S05 坏道检测", "S06 插值",
        "S07 重参考", "S08 ICA", "S09 分类", "S11 分段",
        "S12 频谱", "S13 ERP",
    }
    config = apply_param_overrides(default_config, EXPERT_OVERRIDES)
    result = run_pipeline(short_edf, config)
    assert result.record("S03_notch").params["freqs"] == [60.0]
    assert result.record("S03_notch").params["width_hz"] == 1.5
    assert result.record("S04_bandpass").params["l_freq"] == 1.5
    assert result.record("S04_bandpass").params["h_freq"] == 35.0
    assert result.record("S05_bads_detect").params["corr_threshold"] == 0.3
    assert result.record("S05_bads_detect").params["z_threshold"] == 3.5
    assert result.record("S06_bads_interpolate").params["interpolate"] is True
    assert result.record("S06_bads_interpolate").params["interpolate_method"] == "spline"
    assert result.record("S06_bads_interpolate").params["min_neighbors"] == 3
    assert result.record("S06_bads_interpolate").params["n_neighbors_for_metric"] == 5
    assert result.record("S07_rereference").params["method"] == "average"
    assert result.record("S08_ica_fit").params["n_components"] == 10
    assert result.record("S08_ica_fit").params["max_iter"] == 300
    assert result.record("S08_ica_fit").params["fit_highpass_hz"] == 1.5
    assert result.record("S09_ica_classify").params["ic_threshold"] == 0.75
    assert result.record("S09_ica_classify").params["rule_corr_threshold"] == 0.55
    assert result.record("S09_ica_classify").params["rule_kurtosis_threshold"] == 4.5
    assert result.record("S11_epoch").params["tmin"] == -0.1
    assert result.record("S11_epoch").params["tmax"] == 0.7
    assert result.record("S11_epoch").params["baseline"] == [-0.1, 0.0]
    assert result.record("S11_epoch").params["reject_peak_to_peak_uv"] == 200.0
    assert result.record("S11_epoch").params["event_repeated"] == "drop"
    assert result.record("S12_spectrum").params["fmin"] == 2.0
    assert result.record("S12_spectrum").params["fmax"] == 35.0
    assert result.record("S12_spectrum").params["window_s"] == 3.0
    assert result.record("S12_spectrum").params["peak_threshold"] == 2.5
    assert result.record("S12_spectrum").params["max_n_peaks"] == 5
    assert result.record("S13_erp").params["baseline"] == [-0.1, 0.0]
    assert result.record("S13_erp").params["peak_search_window"] == [0.05, 0.5]
    assert result.record("S13_erp").params["min_trials"] == 20


def test_fr06_invalid_expert_param_shows_readable_error(short_edf):
    """审查 02 M11：非法专家参数由 UI 以 st.error 展示中文提示，无 traceback。"""
    app = AppTest.from_file(str(APP), default_timeout=240)
    app.run()
    app.file_uploader[0].upload(Path(short_edf).name, Path(short_edf).read_bytes())
    app.run()
    next(button for button in app.button if button.label == "一键分析").click()
    app.run()
    app.radio[0].set_value("专家")
    app.run()
    assert any(
        item.label == "选择要剔除的通道" for item in app.multiselect
    )
    assert any(
        item.label == "自动勾选常见非脑电/辅助通道" for item in app.button
    )
    next(
        control for control in app.number_input if control.label == "tmin (s)"
    ).set_value(1.0)
    app.run()
    next(button for button in app.button if button.label == "应用参数并重跑").click()
    app.run()
    assert not app.exception
    errors = [item.value for item in app.error]
    assert errors
    assert any("tmin" in text or "分段窗口" in text for text in errors)


def test_fr06_streamlit_app_smoke():
    app = AppTest.from_file(str(APP), default_timeout=60)
    app.run()
    assert not app.exception
    assert [title.value for title in app.title] == ["EEG 一键分析助手"]
    assert len(app.file_uploader) == 2
    assert len(app.toggle) == 2


def test_fr06_streamlit_end_to_end(short_edf):
    """审查 02 L2：上传→分析→解读→两类下载按钮端到端可跑（AppTest）。"""
    app = AppTest.from_file(str(APP), default_timeout=240)
    app.run()
    app.file_uploader[0].upload(Path(short_edf).name, Path(short_edf).read_bytes())
    app.run()
    next(button for button in app.button if button.label == "一键分析").click()
    app.run()
    assert not app.exception
    subheaders = [item.value for item in app.subheader]
    assert "质量评级" in subheaders
    assert "每一步结果" in subheaders
    assert "执行步骤" in subheaders
    assert "规则化解读" in subheaders
    labels = {button.label for button in app.download_button}
    assert {"下载 HTML 报告", "下载复现包 (.zip)"} <= labels
    assert "下载 PDF 报告" not in labels
    assert app.progress and app.progress[-1].value == 100
    assert app.status


def test_fr06_all_flat_streamlit_exports(make_synthetic_raw, tmp_path):
    """审查 03 S1：全平坦输入在 UI 中不得产生未处理异常，两类下载按钮须渲染。"""
    raw = make_synthetic_raw(n_channels=8, kind="flat")
    path = tmp_path / "flat_ui.edf"
    mne.export.export_raw(path, raw, fmt="edf", overwrite=True, verbose="ERROR")

    app = AppTest.from_file(str(APP), default_timeout=240)
    app.run()
    app.file_uploader[0].upload(path.name, path.read_bytes())
    app.run()
    next(button for button in app.button if button.label == "一键分析").click()
    app.run()

    assert not app.exception
    labels = {button.label for button in app.download_button}
    assert {"下载 HTML 报告", "下载复现包 (.zip)"} <= labels
    assert "下载 PDF 报告" not in labels


def test_fr06_readable_overview_and_metric_tables(ui_pipeline):
    """审查 03 L6：界面表格复用中文标签、中文评级与中文阈值。"""
    from export.report import metric_table_rows, summary_rows

    summary = summary_rows(ui_pipeline.summary)
    assert summary
    assert all(not str(row["项目"]).startswith("raw_screen_") for row in summary)
    metrics = metric_table_rows(ui_pipeline.analysis["metrics"]["table"])
    assert metrics
    for row in metrics:
        assert "{" not in row["阈值"] and "direction" not in row["阈值"]
        assert row["评级"] in {"绿", "黄", "红", "信息项", "不可用"}


def test_fr06_streamlit_toolbar_config():
    config = (PROJECT_ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8")
    assert 'toolbarMode = "minimal"' in config
    app_source = APP.read_text(encoding="utf-8")
    assert 'stAppDeployButton' in app_source
    assert 'layout="wide"' in app_source


def test_fr06_upload_entry_selection_and_companion_messages(tmp_path):
    vhdr = tmp_path / "sample.vhdr"
    eeg = tmp_path / "sample.eeg"
    vmrk = tmp_path / "sample.vmrk"
    vhdr.write_text("header", encoding="utf-8")
    eeg.write_bytes(b"data")
    vmrk.write_text("markers", encoding="utf-8")
    assert select_upload_entry([eeg, vmrk, vhdr]) == vhdr
    with pytest.raises(InputError):
        select_upload_entry([eeg])
    with pytest.raises(InputError):
        select_upload_entry([tmp_path / "lonely.fdt"])
    with pytest.raises(InputError):
        select_upload_entry([tmp_path / "lonely.vmrk"])
    missing_eeg = tmp_path / "missing.vhdr"
    missing_eeg.write_text("header", encoding="utf-8")
    with pytest.raises(InputError) as excinfo:
        select_upload_entry([missing_eeg])
    assert "eeg" in str(excinfo.value)
    with pytest.raises(InputError):
        select_upload_entry([tmp_path / "a.edf", tmp_path / "b.set"])


def test_fr06_drop_channel_helpers():
    channels = ["F3", "EOG1", "ECG", "Status", "Cz", "M2", "Fp1"]
    assert auto_drop_candidates(channels) == ["EOG1", "ECG", "Status", "M2"]
    config = with_drop_channels({"preprocess": {}}, " F3, EOG1, F3 ")
    assert config["preprocess"]["drop_channels"] == ["F3", "EOG1"]


def test_fr06_comparison_color_hierarchy(make_synthetic_raw, tmp_path, monkeypatch):
    import matplotlib.axes

    before = make_synthetic_raw(n_channels=8)
    after = before.copy()
    after._data = after._data * 0.5
    calls = []
    original = matplotlib.axes.Axes.plot
    def spy(self, *args, **kwargs):
        calls.append(dict(kwargs))
        return original(self, *args, **kwargs)
    monkeypatch.setattr(matplotlib.axes.Axes, "plot", spy)
    save_comparison(before, after, "S03_notch", tmp_path, "配色层级测试")
    assert any(
        call.get("color") == "#64748B"
        and call.get("linewidth") == 1.25
        and call.get("alpha") == 0.55
        and call.get("zorder") == 1
        for call in calls
    )
    assert any(
        call.get("color") == "#EA580C"
        and call.get("linewidth") == 0.95
        and call.get("alpha") == 0.95
        and call.get("zorder") == 2
        for call in calls
    )


def test_fr06_multichannel_comparison_annotation():
    indices = select_channel_indices(62, 6)
    assert len(indices) == 6
    assert indices[0] == 0 and indices[-1] == 61
    assert indices != list(range(6))
    title = comparison_display("S04_bandpass", 62, 6, 0.0, 10.0)
    assert "示意展示 6 / 62 通道" in title
    assert "全部 62 通道均已处理" in title
    assert "0.0–10.0 s" in title


def test_fr06_full_spectrum_and_erp_rows_are_not_truncated(ui_pipeline, default_config):
    spectrum = ui_pipeline.analysis["spectrum"]
    names = spectrum["ch_names"]
    assert len(spectrum_channel_rows(spectrum, relative=False)) == len(names)
    assert len(spectrum_channel_rows(spectrum, relative=True)) == len(names)
    assert len(spectrum_fit_rows(spectrum)) == len(spectrum["aperiodic_fit"])
    assert any("offset" in row for row in spectrum_fit_rows(spectrum))

    erp = ui_pipeline.analysis["erp"]
    assert len(erp_condition_rows(erp, default_config)) == len(erp["conditions"])
    expected_peaks = sum(
        len(record["peaks"]) for record in erp["per_condition"].values()
    )
    rows = erp_peak_rows(erp, default_config)
    assert len(rows) == expected_peaks
    assert expected_peaks > 5
    assert any("信度不足，仅供参考" in row["备注"] for row in rows)


def test_fr06_streamlit_full_data_tables_render(short_edf):
    """全量标签页：逐通道频谱、全部 ERP 峰值、规则与局限性均有表格。"""
    app = AppTest.from_file(str(APP), default_timeout=240)
    app.run()
    app.file_uploader[0].upload(Path(short_edf).name, Path(short_edf).read_bytes())
    app.run()
    next(button for button in app.button if button.label == "一键分析").click()
    app.run()
    assert not app.exception
    frames = [frame.value for frame in app.dataframe]
    assert len(frames) >= 40
    assert any(
        any("delta 绝对功率" in str(column) for column in frame.columns)
        for frame in frames
    )
    assert any(
        any("delta 相对功率" in str(column) for column in frame.columns)
        for frame in frames
    )
    assert any("offset" in [str(column) for column in frame.columns] for frame in frames)
    assert any(
        "幅度 (µV)" in list(frame.columns) and "条件" in list(frame.columns)
        for frame in frames
    )
    assert any("规则编号" in list(frame.columns) for frame in frames)
    assert any("局限性说明" in list(frame.columns) for frame in frames)
    assert not any(
        button.label == "下载高清 PNG" for button in app.download_button
    )
    assert any(
        checkbox.label == "启动交互绘图"
        for checkbox in app.checkbox
    )
    next(toggle for toggle in app.toggle if toggle.label == "展开全部表格行").set_value(True)
    app.run()
    assert not app.exception
    assert len(app.dataframe) >= 40
    next(
        checkbox for checkbox in app.checkbox
        if checkbox.label == "启动交互绘图"
    ).set_value(True)
    app.run()
    assert not app.exception
    assert any("公共 EEG 通道" in item.value for item in app.caption)


def test_fr06_streamlit_toggles_off_hide_sections(short_edf):
    """UI 层验证：两个开关关闭后，步骤结果与执行日志都不渲染。"""
    app = AppTest.from_file(str(APP), default_timeout=180)
    app.run()
    app.toggle[0].set_value(False)
    app.toggle[1].set_value(False)
    app.file_uploader[0].upload(Path(short_edf).name, Path(short_edf).read_bytes())
    app.run()
    app.button[0].click()
    app.run()
    assert not app.exception
    subheaders = [item.value for item in app.subheader]
    assert "质量评级" in subheaders
    assert "每一步结果" not in subheaders
    assert "执行步骤" not in subheaders


def test_fr06_background_theme_assets_and_css():
    """用户提供的背景图随 src 携带；CSS 使用本地 Data URI 并可回退渐变。"""
    assert BACKGROUND_SOURCE_PATH.is_file()
    assert BACKGROUND_PATH.is_file()
    assert BACKGROUND_PATH.stat().st_size < 1_500_000
    uri = background_data_uri()
    assert uri and uri.startswith("data:image/jpeg;base64,")
    css = build_theme_css(uri)
    assert "background-attachment: fixed" in css
    assert "backdrop-filter: blur" in css
    assert "data:image/jpeg;base64," in css
    assert "https://" not in css.lower()
    assert "--card-bg-alpha: 0.62" in css
    assert "--bg-scrim-alpha: 0.18" in css
    assert "background-position: center, center bottom" in css
    custom = build_theme_css(uri, card_alpha=0.15, scrim_alpha=0.0)
    assert "--card-bg-alpha: 0.15" in custom
    assert "--bg-scrim-alpha: 0.00" in custom
    fallback = build_theme_css(None)
    assert "data:image" not in fallback
    assert "linear-gradient" in fallback

def test_fr06_opacity_sliders_render_and_apply():
    app = AppTest.from_file(str(APP), default_timeout=60)
    app.run()
    assert not app.exception
    labels = {item.label: item.value for item in app.slider}
    assert labels["卡片不透明度"] == 0.62
    assert labels["背景遮罩暗度"] == 0.18
    next(item for item in app.slider if item.label == "卡片不透明度").set_value(0.4)
    next(item for item in app.slider if item.label == "背景遮罩暗度").set_value(0.0)
    app.run()
    assert not app.exception
    assert next(item for item in app.slider if item.label == "卡片不透明度").value == 0.4
    assert next(item for item in app.slider if item.label == "背景遮罩暗度").value == 0.0
