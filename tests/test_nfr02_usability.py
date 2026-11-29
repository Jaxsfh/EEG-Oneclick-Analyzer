"""NFR-02 可用性：零基础用户仅通过界面完成上传、分析、报告与复现包导出。"""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
APP = PROJECT_ROOT / "src" / "ui" / "app.py"


def test_nfr02_no_code_full_flow(short_edf):
    app = AppTest.from_file(str(APP), default_timeout=240)
    app.run()
    assert not app.exception
    assert app.radio[0].value == "初学者"

    app.file_uploader[0].upload(Path(short_edf).name, Path(short_edf).read_bytes())
    app.run()
    next(button for button in app.button if button.label == "一键分析").click()
    app.run()

    assert not app.exception
    assert not app.error
    subheaders = [item.value for item in app.subheader]
    assert "体检概览" in subheaders
    assert "质量评级" in subheaders
    assert "规则化解读" in subheaders
    labels = {button.label for button in app.download_button}
    assert {"下载 HTML 报告", "下载复现包 (.zip)"} <= labels
    assert "下载 PDF 报告" not in labels
    assert app.progress and app.progress[-1].value == 100
    assert not any(button.label == "应用参数并重跑" for button in app.button)