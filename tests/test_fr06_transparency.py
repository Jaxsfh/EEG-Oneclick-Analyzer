"""FR-06 透明度开关与两档模式。规范：01-requirements.md FR-06、05-ui-report.md 第 1 节。"""

from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from core.config import load_config
from core.pipeline import run_pipeline
from ui.view import apply_param_overrides, build_param_controls, build_view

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
    view = build_view(ui_pipeline, show_steps=True, show_log=False, mode="novice")
    assert len(view.step_sections) == 14
    with_figures = [section for section in view.step_sections if section.figures]
    assert with_figures
    for section in view.step_sections:
        if section.status in ("skipped", "disabled", "degraded") and not section.figures:
            assert section.reason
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


def test_fr06_streamlit_app_smoke():
    app = AppTest.from_file(str(APP), default_timeout=60)
    app.run()
    assert not app.exception
    assert [title.value for title in app.title] == ["EEG 一键分析助手"]
    assert len(app.file_uploader) == 2
    assert len(app.toggle) == 2


def test_fr06_streamlit_end_to_end(short_edf):
    """上传 → 一键分析 → 概览/评级/步骤/日志 端到端可跑（AppTest）。"""
    app = AppTest.from_file(str(APP), default_timeout=180)
    app.run()
    app.file_uploader[0].upload(Path(short_edf).name, Path(short_edf).read_bytes())
    app.run()
    app.button[0].click()
    app.run()
    assert not app.exception
    subheaders = [item.value for item in app.subheader]
    assert "质量评级" in subheaders
    assert "每一步结果" in subheaders
    assert "执行步骤" in subheaders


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