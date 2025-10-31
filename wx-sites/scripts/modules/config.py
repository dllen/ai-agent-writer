import os
import json
from typing import Dict, Any, Optional


def load_config(path: Optional[str]) -> Dict[str, Any]:
    cfg: Dict[str, Any] = {}
    if not path:
        return cfg
    if not os.path.exists(path):
        return cfg
    try:
        if path.lower().endswith(('.yml', '.yaml')):
            import yaml
            with open(path, 'r', encoding='utf-8') as f:
                data = yaml.safe_load(f) or {}
        else:
            with open(path, 'r', encoding='utf-8') as f:
                data = json.load(f) or {}
        if isinstance(data, dict):
            cfg.update(data)
    except Exception:
        pass
    return cfg


def merge_args_cfg(args: Any, cfg: Dict[str, Any]) -> Dict[str, Any]:
    merged = dict(cfg)
    for k, v in vars(args).items():
        if v is None:
            continue
        merged[k] = v
    return merged


def apply_proxy_env(proxy: str | None):
    if not proxy:
        return
    os.environ["HTTP_PROXY"] = proxy
    os.environ["HTTPS_PROXY"] = proxy
    os.environ["ALL_PROXY"] = proxy