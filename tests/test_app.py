from backroom.api import BackroomApi
from backroom.app import main


class FakeWindow:
    def __init__(self, result):
        self.result = result
        self.dialog_calls = []

    def create_file_dialog(self, kind, **kw):
        self.dialog_calls.append((kind, kw))
        return self.result


class FakeWebview:
    OPEN_DIALOG = "open"

    def __init__(self, dialog_result=None, start_raises=None):
        self.created, self.dialog_result, self.start_raises = [], dialog_result, start_raises
        self.created_api = None
        self.window = None

    def create_window(self, title, url, **kw):
        self.created.append(((title, url), kw))
        self.created_api = kw["js_api"]
        self.window = FakeWindow(self.dialog_result)
        return self.window

    def start(self, **kw):
        if self.start_raises:
            raise self.start_raises


def test_main_opens_one_window_with_api(tmp_path):
    wv = FakeWebview()
    assert main(webview_module=wv, data_dir=tmp_path) == 0
    (title, url), kw = wv.created[0]
    assert title == "The Chalkboard: FM Companion" and url.endswith("index.html")
    assert isinstance(kw["js_api"], BackroomApi) and kw["min_size"] == (1024, 640)
    assert (kw["width"], kw["height"]) == (1280, 800)


def test_pick_save_file_uses_native_dialog(tmp_path):
    wv = FakeWebview(dialog_result=("C:/s/a.fm",))
    main(webview_module=wv, data_dir=tmp_path)
    assert wv.created_api.pick_save_file() == {"ok": True, "path": "C:/s/a.fm"}
    kind, kw = wv.window.dialog_calls[0]
    assert kind == "open" and kw["file_types"] == ("FM save (*.fm)",)


def test_pick_cancelled(tmp_path):
    wv = FakeWebview(dialog_result=None)
    main(webview_module=wv, data_dir=tmp_path)
    assert wv.created_api.pick_save_file() == {"ok": True, "path": None}


def test_startup_failure_is_written_down(tmp_path):
    wv = FakeWebview(start_raises=RuntimeError("no WebView2"))
    assert main(webview_module=wv, data_dir=tmp_path, notify=lambda text: None) == 1   # no real message box
    assert "no WebView2" in (tmp_path / "startup-error.txt").read_text()


def test_pywebview6_file_dialog_enum(tmp_path):
    class FileDialog:
        OPEN = "open6"

    wv = FakeWebview(dialog_result=("C:/s/a.fm",))
    wv.FileDialog = FileDialog
    main(webview_module=wv, data_dir=tmp_path)
    wv.created_api.pick_save_file()
    assert wv.window.dialog_calls[0][0] == "open6"


def test_startup_failure_is_shown_not_silent(tmp_path):  # installed app has no console to print to
    shown = []

    class Broken:
        def create_window(self, *a, **k):
            raise RuntimeError("WebView2 runtime is missing")
    from backroom.app import main
    assert main(webview_module=Broken(), data_dir=tmp_path, notify=shown.append) == 1
    assert shown and "WebView2 runtime is missing" in shown[0] and str(tmp_path) in shown[0]


def test_missing_webview2_is_explained(tmp_path):  # review I2: pywebview would show a blank window instead
    shown = []

    class Never:
        def create_window(self, *a, **k):
            raise AssertionError("must not open a window without WebView2")
    from backroom.app import main
    assert main(webview_module=Never(), data_dir=tmp_path, notify=shown.append, webview2_ok=lambda: False) == 1
    assert "WebView2" in shown[0] and "go.microsoft.com/fwlink/p/?LinkId=2124703" in shown[0]


def test_webview2_detected_from_the_registry():
    from backroom.app import webview2_installed
    keys = {r"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}": "131.0.2903.70"}
    assert webview2_installed(lambda hive, key: keys.get(key)) is True
    assert webview2_installed(lambda hive, key: None) is False
    assert webview2_installed(lambda hive, key: "0.0.0.0") is False
