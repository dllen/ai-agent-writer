import argparse
import os
import yaml
from dotenv import load_dotenv

from .utils.logger import setup_logger
from .scraping.twitter_scraper import fetch_recent_tweets
from .scraping.downloader import save_batch
from .ai.llm_manager import LLMManager
from .ai.quote_generator import generate_quote
from .content.selector import select_images
from .content.formatter import to_wechat_html
from .utils.file_utils import save_json


logger = setup_logger("main")


def load_config(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def run_once(cfg: dict):
    out_dir_base = cfg.get("output_dir", "output")
    use_own_browser = bool(cfg.get("use_own_browser", False))
    models = cfg.get("models", [])

    targets = cfg.get("targets")
    # Backward-compatible single target
    single_username = cfg.get("target_username")
    single_author = cfg.get("author")
    single_book = cfg.get("book")

    manager = LLMManager(models=models)

    def process_target(username: str, author: str, book: str):
        logger.info(f"Start pipeline for @{username} | {author} / {book}")
        tweets = fetch_recent_tweets(username=username, max_scrolls=8, use_own_browser=use_own_browser)
        logger.info(f"Fetched {len(tweets)} tweets in last 24h for @{username}")

        batch_dir = save_batch(username=username, tweets=tweets, base_output_dir=out_dir_base)
        logger.info(f"Saved batch to {batch_dir}")

        quote = generate_quote(manager, author, book)
        logger.info("Generated quote")

        items = []
        try:
            meta = yaml.safe_load(open(os.path.join(batch_dir, "metadata.json"), "r", encoding="utf-8").read())
            items = meta.get("items", [])
        except Exception:
            import json
            meta = json.load(open(os.path.join(batch_dir, "metadata.json"), "r", encoding="utf-8"))
            items = meta.get("items", [])

        keywords = [author, book]
        selected = select_images(items, desired_min=6, desired_max=8, keywords=keywords)
        logger.info(f"Selected {len(selected)} images")

        title = f"{author}《{book}》：哲思语录精选"
        html = to_wechat_html(title, quote, selected)
        html_path = os.path.join(batch_dir, "content.html")
        with open(html_path, "w", encoding="utf-8") as f:
            f.write(html)
        logger.info(f"Wrote HTML to {html_path}")

        save_json(os.path.join(batch_dir, "content.json"), {"title": title, "quote": quote, "selected": selected})

    if isinstance(targets, list) and targets:
        for t in targets:
            username = t.get("username") or single_username
            author = t.get("author") or single_author
            book = t.get("book") or single_book
            if not username or not author or not book:
                logger.warning(f"Skip target due to missing fields: {t}")
                continue
            try:
                process_target(username, author, book)
            except Exception as e:
                logger.error(f"Target @{username} failed: {e}")
    else:
        if not (single_username and single_author and single_book):
            raise ValueError("Missing target_username/author/book or targets list in config.")
        process_target(single_username, single_author, single_book)


def main():
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=str, default="config.yml")
    args = parser.parse_args()
    cfg = load_config(args.config)
    run_once(cfg)


if __name__ == "__main__":
    main()