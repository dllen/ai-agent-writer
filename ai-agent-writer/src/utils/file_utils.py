import json
import os
from typing import Any, Dict
import hashlib
import requests
from pathlib import Path


def ensure_dir(path: str) -> str:
    os.makedirs(path, exist_ok=True)
    return path


def save_json(path: str, data: Any) -> None:
    Path(os.path.dirname(path)).mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def read_json(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def safe_filename(url_or_name: str) -> str:
    base = os.path.basename(url_or_name.split("?")[0])
    if not base:
        h = hashlib.md5(url_or_name.encode("utf-8")).hexdigest()
        return f"file_{h}"
    return base


def download_file(url: str, out_dir: str, timeout: int = 20) -> str:
    ensure_dir(out_dir)
    fname = safe_filename(url)
    out_path = os.path.join(out_dir, fname)
    try:
        resp = requests.get(url, timeout=timeout)
        resp.raise_for_status()
        with open(out_path, "wb") as f:
            f.write(resp.content)
        return out_path
    except Exception:
        # fallback to hash name
        h = hashlib.md5(url.encode("utf-8")).hexdigest()
        out_path = os.path.join(out_dir, f"file_{h}")
        try:
            resp = requests.get(url, timeout=timeout)
            resp.raise_for_status()
            with open(out_path, "wb") as f:
                f.write(resp.content)
            return out_path
        except Exception:
            return ""