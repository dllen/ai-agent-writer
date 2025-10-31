import os
from src.utils.file_utils import ensure_dir, save_json, read_json, safe_filename


def test_ensure_dir(tmp_path):
    d = tmp_path / "a" / "b"
    p = ensure_dir(str(d))
    assert os.path.isdir(p)


def test_json_io(tmp_path):
    path = tmp_path / "data.json"
    save_json(str(path), {"x": 1, "y": "测试"})
    data = read_json(str(path))
    assert data["x"] == 1
    assert data["y"] == "测试"


def test_safe_filename():
    assert safe_filename("https://pbs.twimg.com/media/abc.jpg?name=orig") == "abc.jpg"
    assert safe_filename("")