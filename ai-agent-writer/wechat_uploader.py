import argparse
import os
import time
import yaml
from dotenv import load_dotenv
from playwright.sync_api import sync_playwright
from bs4 import BeautifulSoup
import markdown as md

from src.utils.logger import setup_logger


logger = setup_logger("wechat_uploader")


ERROR_CODES = {
    "E_LOGIN_REQUIRED": "需要登录或会话失效",
    "E_SELECTOR_NOT_FOUND": "编辑器元素未找到",
    "E_UPLOAD_FAILED": "封面或图片上传失败",
    "E_SAVE_FAILED": "保存草稿失败",
    "E_UNSUPPORTED_FORMAT": "不支持的草稿格式",
    "E_CONFIG_INVALID": "配置缺失或无效",
}


def load_config(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def read_draft(content_path: str, content_format: str) -> str:
    if content_format.lower() == "markdown":
        text = open(content_path, "r", encoding="utf-8").read()
        html = md.markdown(text, extensions=["extra", "sane_lists", "toc"])
        return sanitize_wechat_html(html)
    elif content_format.lower() == "html":
        html = open(content_path, "r", encoding="utf-8").read()
        return sanitize_wechat_html(html)
    else:
        raise ValueError(ERROR_CODES["E_UNSUPPORTED_FORMAT"])


def sanitize_wechat_html(html: str) -> str:
    # Basic cleanup to be more compatible with WeChat editor
    soup = BeautifulSoup(html, "html.parser")
    # Remove scripts/styles
    for tag in soup(["script", "style"]):
        tag.decompose()
    # Wrap images with paragraph, ensure responsive style
    for img in soup.find_all("img"):
        img["style"] = "max-width:100%;height:auto"
        if not img.parent or img.parent.name != "p":
            p = soup.new_tag("p")
            img.wrap(p)
    # Ensure paragraphs
    return str(soup)


def ensure_logged_in(page) -> None:
    # Heuristic: if redirected to login, wait for manual QR login
    if "mp.weixin.qq.com" not in page.url:
        logger.info("Navigating to WeChat MP portal...")
        page.goto("https://mp.weixin.qq.com", wait_until="domcontentloaded")
    # If login is required, page may show login form/QR
    # We wait until dashboard/editor URL appears
    try:
        page.wait_for_url("**mp.weixin.qq.com**", timeout=10000)
    except Exception:
        logger.info("可能需要扫码登录，请在打开的浏览器中完成登录...")
        # Allow up to 2 minutes for manual login
        page.wait_for_url("**mp.weixin.qq.com**", timeout=120000)


def open_editor(page) -> None:
    # Directly navigate to the article editor page (requires logged session)
    editor_url = "https://mp.weixin.qq.com/cgi-bin/appmsg?t=media/appmsg_edit&action=edit&type=10&lang=zh_CN"
    page.goto(editor_url, wait_until="domcontentloaded")
    # Wait for editor to load; look for title input or contenteditable area
    page.wait_for_timeout(1500)


def set_title(page, title: str) -> None:
    # Try multiple selectors
    candidates = ["input#title", "input[placeholder*='标题']", "input[ng-model*='title']"]
    for sel in candidates:
        el = page.query_selector(sel)
        if el:
            el.fill(title)
            return
    raise RuntimeError(ERROR_CODES["E_SELECTOR_NOT_FOUND"] + ": 标题输入框")


def upload_cover(page, cover_path: str) -> None:
    if not cover_path or not os.path.exists(cover_path):
        return
    # Try to find a file input for cover
    # Some UIs require clicking a button first
    try:
        btns = page.query_selector_all("text=封面, text=添加封面, text=选择封面")
        for b in btns:
            try:
                b.click()
                page.wait_for_timeout(500)
            except Exception:
                pass
        file_inputs = page.query_selector_all("input[type='file']")
        for fi in file_inputs:
            try:
                fi.set_input_files(cover_path)
                page.wait_for_timeout(500)
                return
            except Exception:
                continue
        raise RuntimeError(ERROR_CODES["E_UPLOAD_FAILED"] + ": 封面文件输入框未找到")
    except Exception as e:
        raise RuntimeError(ERROR_CODES["E_UPLOAD_FAILED"] + f": {e}")


def set_content_html(page, html: str) -> None:
    # The editor usually has an iframe or a contenteditable div
    # Attempt iframe first
    try:
        frames = page.frames
        for fr in frames:
            try:
                el = fr.query_selector("[contenteditable='true']")
                if el:
                    fr.evaluate("(html) => { const node = document.querySelector('[contenteditable=\'true\']'); if(node){ node.innerHTML = html; } }", html)
                    return
            except Exception:
                continue
        # Fallback: main document contenteditable
        el = page.query_selector("[contenteditable='true']")
        if el:
            page.evaluate("(html) => { const node = document.querySelector('[contenteditable=\'true\']'); if(node){ node.innerHTML = html; } }", html)
            return
        raise RuntimeError(ERROR_CODES["E_SELECTOR_NOT_FOUND"] + ": 内容编辑区域")
    except Exception as e:
        raise RuntimeError(ERROR_CODES["E_SELECTOR_NOT_FOUND"] + f": {e}")


def add_article_slot(page) -> None:
    # For multi-article messages, add a new slot if button exists
    try:
        adds = page.query_selector_all("text=添加, text=新增, .add-article, [aria-label*='添加']")
        for a in adds:
            try:
                a.click()
                page.wait_for_timeout(500)
                return
            except Exception:
                continue
    except Exception:
        pass


def save_draft(page) -> None:
    # Try multiple save buttons
    candidates = ["text=保存为草稿", "text=保存", "button:has-text('保存')"]
    for sel in candidates:
        btn = page.query_selector(sel)
        if btn:
            btn.click()
            # wait for toast/confirmation
            page.wait_for_timeout(1500)
            return
    # If no button found, attempt keyboard shortcut?
    raise RuntimeError(ERROR_CODES["E_SAVE_FAILED"])


def process_articles(page, articles: list, content_format: str) -> None:
    for idx, art in enumerate(articles):
        title = art.get("title")
        cover_path = art.get("cover_path", "")
        content_path = art.get("content_path")
        if not title or not content_path:
            raise ValueError(ERROR_CODES["E_CONFIG_INVALID"] + f": 第{idx+1}篇标题或内容路径缺失")

        if idx > 0:
            add_article_slot(page)
            time.sleep(0.5)

        html = read_draft(content_path, content_format)
        set_title(page, title)
        upload_cover(page, cover_path)
        set_content_html(page, html)


def run(cfg_path: str):
    cfg = load_config(cfg_path)
    use_own_browser = bool(cfg.get("use_own_browser", True))
    content_format = (cfg.get("content_format") or "html").lower()
    mp_base_url = cfg.get("mp_base_url", "https://mp.weixin.qq.com")
    articles = cfg.get("articles", [])

    if not articles:
        raise ValueError(ERROR_CODES["E_CONFIG_INVALID"] + ": articles 列表为空")

    with sync_playwright() as p:
        page = None
        if use_own_browser:
            user_data_dir = os.getenv("BROWSER_USER_DATA") or ""
            executable_path = os.getenv("BROWSER_PATH") or None
            try:
                context = p.chromium.launch_persistent_context(
                    user_data_dir=user_data_dir,
                    headless=False,
                    executable_path=executable_path,
                )
                page = context.new_page()
            except Exception as e:
                logger.warning(f"持久化上下文失败，改用无头浏览器: {e}")
                browser = p.chromium.launch(headless=False)
                context = browser.new_context()
                page = context.new_page()
        else:
            browser = p.chromium.launch(headless=False)
            context = browser.new_context()
            page = context.new_page()

        # Login and open editor
        page.goto(mp_base_url, wait_until="domcontentloaded")
        ensure_logged_in(page)
        open_editor(page)

        # Process and save
        process_articles(page, articles, content_format)
        save_draft(page)

        # Cleanup
        try:
            context.close()
        except Exception:
            pass


def main():
    load_dotenv()
    parser = argparse.ArgumentParser(description="Upload drafts to WeChat Official Account as drafts")
    parser.add_argument("--config", type=str, required=True, help="Path to wechat uploader config YAML")
    args = parser.parse_args()
    run(args.config)


if __name__ == "__main__":
    main()