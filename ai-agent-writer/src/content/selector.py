from typing import List, Dict
from PIL import Image
import imagehash
import os
from ..utils.logger import setup_logger


logger = setup_logger("selector")


def perceptual_hash(path: str):
    try:
        with Image.open(path) as img:
            img = img.convert("RGB")
            return imagehash.phash(img)
    except Exception as e:
        logger.warning(f"hash failed {path}: {e}")
        return None


def image_quality_score(path: str) -> float:
    try:
        with Image.open(path) as img:
            w, h = img.size
            # prefer larger images, moderate aspect ratios
            area_score = min(w * h / (1080 * 1080), 1.5)
            aspect = w / h if h else 1.0
            aspect_penalty = 1.0 - max(0.0, abs(aspect - 1.6) - 0.6) * 0.3
            return area_score * aspect_penalty
    except Exception:
        return 0.0


def select_images(items: List[Dict], desired_min: int = 6, desired_max: int = 8, keywords: List[str] = None) -> List[Dict]:
    keywords = keywords or []
    # Deduplicate by perceptual hash
    unique = []
    seen_hashes = []
    for it in items:
        p = it.get("path", "")
        if not p or not os.path.exists(p):
            continue
        h = perceptual_hash(p)
        if h is None:
            continue
        if any(h - sh <= 4 for sh in seen_hashes):  # near-duplicate threshold
            continue
        seen_hashes.append(h)
        unique.append(it)

    # Score by quality and keyword match from tweet_text
    def score(it):
        s = image_quality_score(it.get("path", ""))
        text = (it.get("tweet_text", "") or "").lower()
        kw_bonus = sum(1 for k in keywords if k.lower() in text)
        return s + kw_bonus * 0.3

    ranked = sorted(unique, key=score, reverse=True)
    return ranked[:max(desired_min, min(desired_max, len(ranked)))]