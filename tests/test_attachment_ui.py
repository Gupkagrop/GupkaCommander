from PySide6.QtWidgets import QApplication, QFileDialog

from gui.spotlight_bar import SpotlightBar


def test_attachment_selection_removal_and_submission(monkeypatch, tmp_path):
    app = QApplication.instance() or QApplication([])
    assert app is not None
    bar = SpotlightBar()
    path = tmp_path / "report.pdf"
    path.write_bytes(b"example")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(path), ""))
    sent = []
    ordinary = []
    bar.attachment_submitted.connect(lambda text, filename: sent.append((text, filename)))
    bar.command_submitted.connect(ordinary.append)
    bar._choose_attachment()
    bar._clear_attachment()
    bar.search_input.setText("Проверь")
    bar._on_enter_pressed()
    assert ordinary == ["Проверь"]
    assert sent == []
    bar._choose_attachment()
    bar._on_enter_pressed()
    assert sent == [("Проверь", str(path))]
    assert bar._attachment_path == ""
    bar._on_enter_pressed()
    assert ordinary == ["Проверь", "Проверь"]
    bar.close()


def test_picker_keeps_command_bar_visible_and_restores_focus(monkeypatch):
    app = QApplication.instance() or QApplication([])
    bar = SpotlightBar(hide_on_focus_loss=True)

    def cancel(*args):
        assert not bar.get_hide_on_focus_loss()
        return "", ""

    monkeypatch.setattr(QFileDialog, "getOpenFileName", cancel)
    try:
        bar.show()
        bar._attachment_button.setFocus()
        app.processEvents()
        bar._choose_attachment()
        app.processEvents()
        assert bar.isVisible()
        assert bar.focusWidget() is bar.search_input
        assert bar.get_hide_on_focus_loss()
    finally:
        bar.close()
