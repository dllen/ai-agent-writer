from typing import List, Dict
import os
from ..utils.file_utils import ensure_dir, download_file, save_json
from ..utils.time_utils import current_timestamp_folder
from ..utils.logger import setup_logger


logger = setup_logger("downloader")


def save_batch(username: str, tweets: List[Dict], base_output_dir: str) -> str:
    ts_folder = current_timestamp_folder()
    out_dir = ensure_dir(os.path.join(base_output_dir, ts_folder))
    imgs_dir = ensure_dir(os.path.join(out_dir, "images"))

    saved_items = []
    for t in tweets:
        text = t.get("text", "")
        dt = t.get("datetime", "")
        for img_url in t.get("images", []):
            path = download_file(img_url, imgs_dir)
            if path:
                saved_items.append({"path": path, "tweet_text": text, "datetime": dt, "url": img_url})
            else:
                logger.warning(f"Failed to download: {img_url}")

    meta = {
        "username": username,
        "timestamp": ts_folder,
        "items": saved_items,
    }
    save_json(os.path.join(out_dir, "metadata.json"), meta)
    return out_dir