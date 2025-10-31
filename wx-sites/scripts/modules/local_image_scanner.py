import os
from typing import List, Dict, Optional, Tuple
from PIL import Image, ExifTags


SUPPORTED_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}


def list_local_images(root_dir: str, limit: Optional[int] = None) -> List[str]:
    """Scan local directory for supported image files.

    Returns absolute file paths, optionally limited to `limit` items.
    """
    paths: List[str] = []
    if not os.path.isdir(root_dir):
        return paths
    for r, _dirs, files in os.walk(root_dir):
        for fn in files:
            ext = os.path.splitext(fn)[1].lower()
            if ext in SUPPORTED_EXTS:
                paths.append(os.path.abspath(os.path.join(r, fn)))
                if limit and len(paths) >= limit:
                    return paths
    return paths


def _read_exif(image_path: str) -> Dict:
    try:
        img = Image.open(image_path)
        exif = getattr(img, "_getexif", lambda: None)() or {}
        result: Dict = {}
        for k, v in exif.items():
            tag = ExifTags.TAGS.get(k, str(k))
            result[tag] = v
        return result
    except Exception:
        return {}


def generate_caption(image_path: str) -> Dict:
    """Generate a simple caption suitable for WeChat content.

    Returns a dict with keys: text, book (source label), meta (optional dict).
    """
    exif = _read_exif(image_path)
    device = exif.get("Model") or exif.get("Make") or "未知设备"
    dt_str = exif.get("DateTimeOriginal") or exif.get("DateTime") or "未知时间"
    base = os.path.basename(image_path)
    text = f"这是一张来自本地图库的图片（{base}）。拍摄设备：{device}，时间：{dt_str}。"
    return {
        "text": text,
        "book": "本地图库",
        "meta": {"device": device, "datetime": dt_str, "filename": base},
    }


def build_entries(paths: List[str]) -> List[Dict]:
    entries: List[Dict] = []
    for p in paths:
        quote = generate_caption(p)
        entries.append({
            "username": "本地图库",
            "tweet_url": "",
            "quote": quote,
            "image_name": os.path.basename(p),
            "image_path": p,
        })
    return entries