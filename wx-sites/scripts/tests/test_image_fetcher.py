import os
import sys
import types
import json
import pytest
import io
from PIL import Image

# Ensure the scripts directory is on sys.path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from modules import image_fetcher as imgf


class FakeResponse:
    def __init__(self, status_code=200, headers=None, content=b"", text=""):
        self.status_code = status_code
        self.headers = headers or {}
        self._content = content
        self.text = text or content.decode("utf-8", errors="ignore")

    def raise_for_status(self):
        if 400 <= self.status_code:
            raise Exception(f"HTTP {self.status_code}")

    @property
    def content(self):
        return self._content

    def json(self):
        return json.loads(self.text)


def make_image_bytes(fmt="JPEG", size=(32, 32), color=(0, 128, 255)):
    # generate a valid image using Pillow and return bytes
    bio = io.BytesIO()
    img = Image.new("RGB", size, color=color)
    img.save(bio, format=fmt)
    return bio.getvalue()


@pytest.fixture
def tmp_output(tmp_path):
    out = tmp_path / "out.jpg"
    return str(out)


def test_process_download_direct_image_success(monkeypatch, tmp_output):
    def mock_get(url, headers=None, timeout=None, proxies=None):
        assert "User-Agent" in headers
        content = make_image_bytes("JPEG")
        return FakeResponse(
            status_code=200,
            headers={"Content-Type": "image/jpeg", "Content-Length": str(len(content))},
            content=content,
        )

    monkeypatch.setattr(imgf.requests, "get", mock_get)
    path = imgf.process_download("https://pbs.twimg.com/media/abc.jpg", None, tmp_output, timeout=5)
    assert path == tmp_output
    assert os.path.exists(path)
    assert os.path.getsize(path) > 100


def test_process_download_photo_page_fallback(monkeypatch, tmp_output):
    # page URL should trigger extraction then image download
    photo_page = "https://twitter.com/user/status/123456/photo/1"
    tweet_url = "https://twitter.com/user/status/123456"

    # return twimg candidate from extractor
    monkeypatch.setattr(imgf, "extract_image_urls_from_tweet", lambda u: [
        "https://pbs.twimg.com/media/xyz.jpg?format=jpg&name=large"
    ])

    def mock_get(url, headers=None, timeout=None, proxies=None):
        if "pbs.twimg.com" in url:
            content = make_image_bytes("JPEG")
            return FakeResponse(
                status_code=200,
                headers={"Content-Type": "image/jpeg", "Content-Length": str(len(content))},
                content=content,
            )
        # should not actually call real tweet pages in this test
        return FakeResponse(status_code=404, headers={"Content-Type": "text/html"}, content=b"not found")

    monkeypatch.setattr(imgf.requests, "get", mock_get)
    path = imgf.process_download(photo_page, tweet_url, tmp_output, timeout=5)
    assert path == tmp_output
    assert os.path.exists(path)


def test_process_download_non_image_then_fallback(monkeypatch, tmp_output):
    # direct URL returns non-image, then fallback succeeds
    photo_url = "https://pbs.twimg.com/media/non-image.jpg"
    tweet_url = "https://twitter.com/user/status/789"

    monkeypatch.setattr(imgf, "extract_image_urls_from_tweet", lambda u: [
        "https://pbs.twimg.com/media/real.jpg"
    ])

    def mock_get(url, headers=None, timeout=None, proxies=None):
        if "non-image.jpg" in url:
            return FakeResponse(status_code=200, headers={"Content-Type": "text/html"}, content=b"<html>")
        elif "real.jpg" in url:
            return FakeResponse(status_code=200, headers={"Content-Type": "image/jpeg", "Content-Length": str(len(make_image_bytes()))}, content=make_image_bytes())
        else:
            return FakeResponse(status_code=404, headers={"Content-Type": "text/html"}, content=b"not found")

    monkeypatch.setattr(imgf.requests, "get", mock_get)
    path = imgf.process_download(photo_url, tweet_url, tmp_output, timeout=5)
    assert path == tmp_output
    assert os.path.exists(path)


def test_extract_image_urls_from_tweet_syndication(monkeypatch):
    # mock syndication returns photos
    def mock_get(url, headers=None, timeout=None, proxies=None):
        if "cdn.syndication.twimg.com/tweet-result?url=" in url or "cdn.syndication.twimg.com/widgets/tweet?url=" in url:
            data = {"photos": [{"url": "https://pbs.twimg.com/media/abc.jpg"}]}
            return FakeResponse(status_code=200, headers={"Content-Type": "application/json"}, text=json.dumps(data))
        # default: no result
        return FakeResponse(status_code=404, headers={"Content-Type": "text/html"}, content=b"not found")

    monkeypatch.setattr(imgf.requests, "get", mock_get)
    urls = imgf.extract_image_urls_from_tweet("https://twitter.com/user/status/123")
    assert any(u.startswith("https://pbs.twimg.com/media/abc.jpg") for u in urls)


def test_extract_image_urls_from_tweet_rjina_ai_and_headers(monkeypatch):
    # Ensure cookie and transaction header are used, and r.jina.ai parsing yields twimg URLs
    monkeypatch.setenv("TWITTER_COOKIE", "auth=xyz; other=1")

    def mock_get(url, headers=None, timeout=None, proxies=None):
        # syndication endpoints return 404 to trigger r.jina.ai fallback
        if "cdn.syndication.twimg.com" in url:
            return FakeResponse(status_code=404, headers={"Content-Type": "text/html"}, content=b"not found")
        if url.startswith("https://r.jina.ai/"):
            # verify headers contain transaction id and cookie
            assert "X-Client-Transaction-ID" in headers
            assert headers.get("Cookie", "").startswith("auth=")
            html = """
            <html>
                <body>
                    <img src="https://pbs.twimg.com/media/abc123.jpg?format=jpg&name=large" />
                </body>
            </html>
            """
            return FakeResponse(status_code=200, headers={"Content-Type": "text/html"}, content=html.encode("utf-8"))
        return FakeResponse(status_code=404, headers={"Content-Type": "text/html"}, content=b"not found")

    monkeypatch.setattr(imgf.requests, "get", mock_get)
    urls = imgf.extract_image_urls_from_tweet("https://x.com/user/status/456")
    assert any(u.startswith("https://pbs.twimg.com/media/abc123.jpg") for u in urls)


def test_compose_headers_and_build_request_headers(monkeypatch):
    # _compose_common_headers should include transaction id and cookie
    h = imgf._compose_common_headers(extra={"Accept": "*/*"}, cookie="a=b")
    assert "X-Client-Transaction-ID" in h
    assert h["Cookie"] == "a=b"
    assert h["Accept"] == "*/*"

    # build_request_headers should set referer for twimg
    bh = imgf.build_request_headers("https://pbs.twimg.com/media/xyz.png")
    assert bh.get("Referer") == "https://x.com/"


def test_is_candidate_media_url_variants():
    # direct media
    assert imgf._is_candidate_media_url("https://pbs.twimg.com/media/a.jpg")
    # format via query
    assert imgf._is_candidate_media_url("https://pbs.twimg.com/media/a?format=png&name=large")
    # non-media host
    assert not imgf._is_candidate_media_url("https://example.com/media/a.jpg")


def test_ensure_quality_and_compress_paths(tmp_path):
    # create a small image and force recompress by setting tiny size threshold
    from PIL import Image
    p = tmp_path / "tiny.jpg"
    img = Image.new("RGB", (10, 10), color=(255, 0, 0))
    img.save(str(p), format="JPEG")
    # force recompress
    out = imgf.ensure_quality_and_compress(str(p), max_size_kb=0.001)
    assert os.path.exists(out)
    # test WEBP conversion path
    out_webp = imgf.ensure_quality_and_compress(str(p), max_size_kb=0.001, target_format="WEBP")
    assert out_webp.endswith(".webp")
    assert os.path.exists(out_webp)


def test_integrity_check_size_mismatch(monkeypatch, tmp_path):
    # force mismatch between Content-Length and actual file size
    bad = b"\xff\xd8\xff\xe0" + b"IMG" * 10 + b"\xff\xd9"
    def mock_get(url, headers=None, timeout=None, proxies=None):
        return FakeResponse(status_code=200, headers={"Content-Type": "image/jpeg", "Content-Length": str(len(bad) + 10)}, content=bad)

    monkeypatch.setattr(imgf.requests, "get", mock_get)
    path = imgf.process_download("https://pbs.twimg.com/media/bad.jpg", None, str(tmp_path / "bad.jpg"), timeout=5)
    # integrity check should fail and return None
    assert path is None


def test_integrity_check_fallback_first_invalid_second_valid(monkeypatch, tmp_output):
    # first candidate fails integrity (missing EOI), second candidate succeeds
    bad_img = b"\xff\xd8\xff\xe0" + b"IMGDATA" * 50  # no EOI
    good_img = make_image_bytes("JPEG")

    monkeypatch.setattr(imgf, "extract_image_urls_from_tweet", lambda u: [
        "https://pbs.twimg.com/media/bad1.jpg",
        "https://pbs.twimg.com/media/good2.jpg",
    ])

    def mock_get(url, headers=None, timeout=None, proxies=None):
        if "bad1.jpg" in url:
            return FakeResponse(status_code=200, headers={"Content-Type": "image/jpeg", "Content-Length": str(len(bad_img))}, content=bad_img)
        if "good2.jpg" in url:
            return FakeResponse(status_code=200, headers={"Content-Type": "image/jpeg", "Content-Length": str(len(good_img))}, content=good_img)
        return FakeResponse(status_code=404, headers={"Content-Type": "text/html"}, content=b"not found")

    monkeypatch.setattr(imgf.requests, "get", mock_get)
    path = imgf.process_download("https://twitter.com/user/status/1/photo/1", "https://twitter.com/user/status/1", tmp_output, timeout=5)
    assert path == tmp_output
    assert os.path.exists(path)