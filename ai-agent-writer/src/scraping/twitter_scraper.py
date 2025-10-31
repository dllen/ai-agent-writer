import os
import time
from typing import List, Dict
from playwright.sync_api import sync_playwright
from ..utils.logger import setup_logger
from ..utils.time_utils import within_last_24h


logger = setup_logger("scraper")


def _extract_tweet_data(article_el) -> Dict:
    # Heuristic selectors for X.com DOM (may change over time)
    try:
        time_el = article_el.query_selector("time")
        dt_iso = time_el.get_attribute("datetime") if time_el else ""

        text = ""
        # Tweet text within span/divs
        text_container = article_el.query_selector("div[lang]")
        if text_container:
            text = text_container.inner_text().strip()

        # Images within article
        imgs = []
        for img in article_el.query_selector_all("img"):
            # Filter out avatar and emoji images by size or alt
            src = img.get_attribute("src") or ""
            alt = img.get_attribute("alt") or ""
            # X images often have 'pbs.twimg.com' domain
            if src and "pbs.twimg.com" in src:
                # ignore tiny icons
                try:
                    bb = img.bounding_box()
                    if bb and bb.get("width", 0) >= 100 and bb.get("height", 0) >= 100:
                        imgs.append(src)
                except Exception:
                    imgs.append(src)

        return {"datetime": dt_iso, "text": text, "images": imgs}
    except Exception as e:
        logger.warning(f"extract error: {e}")
        return {"datetime": "", "text": "", "images": []}


def fetch_recent_tweets(username: str, max_scrolls: int = 8, use_own_browser: bool = False) -> List[Dict]:
    url = f"https://x.com/{username}"
    results: List[Dict] = []
    with sync_playwright() as p:
        page = None
        browser = None
        context = None
        if use_own_browser:
            # Use persistent context to reuse login session
            user_data_dir = os.getenv("BROWSER_USER_DATA") or None
            executable_path = os.getenv("BROWSER_PATH") or None
            try:
                context = p.chromium.launch_persistent_context(
                    user_data_dir=user_data_dir or "",
                    headless=False,
                    executable_path=executable_path,
                )
                page = context.new_page()
            except Exception as e:
                logger.warning(f"Persistent context failed, fallback headless: {e}")
                browser = p.chromium.launch(headless=True)
                context = browser.new_context()
                page = context.new_page()
        else:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context()
            page = context.new_page()
        logger.info(f"Visiting {url}")
        page.goto(url, wait_until="domcontentloaded")

        for i in range(max_scrolls):
            page.evaluate("window.scrollBy(0, document.body.scrollHeight);")
            time.sleep(1.5)
            articles = page.query_selector_all("article[role='article']")
            logger.info(f"Scroll {i+1}/{max_scrolls}, articles: {len(articles)}")
            for a in articles:
                data = _extract_tweet_data(a)
                # Only keep 24h
                if data.get("datetime") and within_last_24h(data["datetime"]):
                    results.append(data)

        # Deduplicate by datetime+text
        seen = set()
        unique = []
        for r in results:
            key = (r.get("datetime", ""), r.get("text", ""))
            if key not in seen:
                seen.add(key)
                unique.append(r)

        try:
            if context and hasattr(context, "close"):
                context.close()
            if browser and hasattr(browser, "close"):
                browser.close()
        except Exception:
            pass
        return unique