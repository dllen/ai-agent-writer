import os
import yaml
from bs4 import BeautifulSoup
from wechat_uploader import sanitize_wechat_html, read_draft


def test_sanitize_wechat_html():
    html = "<div><script>alert(1)</script><p>text</p><img src='a.jpg'></div>"
    out = sanitize_wechat_html(html)
    soup = BeautifulSoup(out, "html.parser")
    assert not soup.find("script")
    img = soup.find("img")
    assert img and "max-width:100%" in (img.get("style") or "")


def test_read_draft_markdown(tmp_path):
    mdp = tmp_path / "a.md"
    mdp.write_text("# 标题\n\n正文文本\n\n![图](a.jpg)", encoding="utf-8")
    out = read_draft(str(mdp), "markdown")
    assert "<h1>标题</h1>" in out or "<h1>" in out
    soup = BeautifulSoup(out, "html.parser")
    assert soup.find("img") is not None


def test_read_draft_html(tmp_path):
    hp = tmp_path / "a.html"
    hp.write_text("<p>hello</p>", encoding="utf-8")
    out = read_draft(str(hp), "html")
    assert "hello" in out