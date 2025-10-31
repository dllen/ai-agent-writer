#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
X(Twitter) 图片抓取 + 哲思文字配对，生成图文信息（支持单图或多图合集）。

特性：
- 支持多个 X 用户（用户名手工配置或通过 CLI 参数）
- 读取本地书籍文本（每行一条短句）随机挑选或用大模型生成哲思文字
- 下载图片并生成 Markdown 图文文件
- 可选上传到微信公众号草稿箱（单条草稿，内容为多图合集）

依赖：twikit、requests

用法示例：
  单图：
    python wx-sites/scripts/x_image_agent.py \
      --users "naval,OpenAI" \
      --output "tech-weekly/scripts/output" \
      --max-per-user 30 \
      --prefer-book "道德经"
  多图合集（一次抓取6张）：
    python wx-sites/scripts/x_image_agent.py \
      --users "naval,OpenAI" \
      --use-llm true \
      --count 6 \
      --wechat-upload true \
      --wechat-appid "$WECHAT_APPID" \
      --wechat-secret "$WECHAT_SECRET"

书籍文本位置（相对仓库根目录）：
  tech-weekly/data/philosophy/
    - 纳瓦尔宝典.txt
    - 宝贵的人生建议.txt
    - 论语.txt
    - 道德经.txt
    - 诗经.txt
    - 周国平语录.txt
    - 拉罗什富科·道德箴言录.txt

每个文件按行存放短句，脚本会随机挑选长度合适的一句，或通过 LLM 生成一条。
"""

import os
import re
import sys
import argparse
import random
import datetime as dt
import time
from typing import List, Dict

import requests
import json
from urllib.parse import urlparse, urlunparse

# 模块化组件导入
from modules.logger import setup_logger
from modules.metrics import Metrics
from modules.image_fetcher import (
    ensure_quality_and_compress,
)
from modules.local_image_scanner import (
    list_local_images,
    build_entries,
    generate_caption,
)
from modules.content_store import (
    compose_markdown as cs_compose_markdown,
    compose_markdown_collection as cs_compose_markdown_collection,
    dedupe_entries,
    auto_summary,
)
from modules.wechat_uploader import WeChatAPI

# 已移除 snscrape 依赖，改用 Twikit GuestClient

try:
    import yaml  # PyYAML
except Exception:
    yaml = None  # 未安装时可仅使用 JSON 配置

# Twikit (X 抓取替代方案，无需 API Key；优先使用 GuestClient)
GuestClient = None


# ---------------------------- helpers ----------------------------

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0 Safari/537.36 "
    "XImageAgent/1.0"
)
HEADERS = {"User-Agent": UA}

# 统一日志与性能指标
logger = setup_logger("x_agent")
metrics = Metrics()

def build_request_headers(image_url: str, referer: str | None = None) -> Dict[str, str]:
    """构造更接近浏览器的图片下载请求头。

    若提供 referer（通常为推文链接），会加入到请求头中，
    对 pbs.twimg.com 等来源可提升成功率。
    """
    headers = {
        "User-Agent": UA,
        "Accept": "image/avif,image/webp,image/apng,image/*;q=0.8,*/*;q=0.5",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
        "Connection": "keep-alive",
        # 下面两个字段模拟浏览器的取用场景
        "Sec-Fetch-Dest": "image",
        "Sec-Fetch-Mode": "no-cors",
        "Sec-Fetch-Site": "cross-site",
    }
    if referer:
        headers["Referer"] = referer
    else:
        # 根据图片域名推断一个合理的站点 Referer
        try:
            from urllib.parse import urlparse
            u = urlparse(image_url)
            if u.netloc.endswith("pbs.twimg.com"):
                headers["Referer"] = "https://x.com/"
            elif u.scheme and u.netloc:
                headers["Referer"] = f"{u.scheme}://{u.netloc}/"
        except Exception:
            pass
    return headers

# LLM Providers
DEEPSEEK_API_URL = "https://api.deepseek.com/v1/chat/completions"
DASHSCOPE_API_URL = "https://dashscope.aliyuncs.com/api/v1/services/aigc/text-generation/generation"

# WeChat API
WX_API_BASE = "https://api.weixin.qq.com"

def wx_get_access_token(appid: str, secret: str) -> str:
    if not appid or not secret:
        return ""
    try:
        url = f"{WX_API_BASE}/cgi-bin/token"
        params = {"grant_type": "client_credential", "appid": appid, "secret": secret}
        resp = requests.get(url, params=params, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        token = data.get("access_token", "")
        if not token:
            # 输出详细错误以便排查（例如 errcode/errmsg）
            errcode = data.get("errcode")
            errmsg = data.get("errmsg")
            log(f"ERROR: 获取 access_token 失败，errcode={errcode}, errmsg={errmsg}")
        return token
    except Exception as e:
        log(f"WARN: 获取微信 access_token 失败: {e}")
        return ""

def wx_add_material_image(access_token: str, image_path: str) -> str:
    if not access_token or not os.path.exists(image_path):
        return ""
    try:
        url = f"{WX_API_BASE}/cgi-bin/material/add_material?access_token={access_token}&type=image"
        with open(image_path, "rb") as f:
            files = {"media": f}
            resp = requests.post(url, files=files, timeout=30)
            resp.raise_for_status()
            data = resp.json()
            return data.get("media_id", "")
    except Exception as e:
        log(f"WARN: 上传永久图片素材失败: {e}")
        return ""

def wx_uploadimg_for_content(access_token: str, image_path: str) -> str:
    if not access_token or not os.path.exists(image_path):
        return ""
    try:
        url = f"{WX_API_BASE}/cgi-bin/media/uploadimg?access_token={access_token}"
        with open(image_path, "rb") as f:
            files = {"media": f}
            resp = requests.post(url, files=files, timeout=30)
            resp.raise_for_status()
            data = resp.json()
            return data.get("url", "")
    except Exception as e:
        log(f"WARN: 上传图文消息内图片失败: {e}")
        return ""

def wx_draft_add_news(access_token: str, article: Dict) -> Dict:
    if not access_token:
        return {"errcode": -1, "errmsg": "no_access_token"}
    try:
        url = f"{WX_API_BASE}/cgi-bin/draft/add?access_token={access_token}"
        headers = {"Content-Type": "application/json"}
        payload = {"articles": [article]}
        resp = requests.post(url, headers=headers, json=payload, timeout=30)
        resp.raise_for_status()
        return resp.json()
    except Exception as e:
        log(f"WARN: 新增微信草稿失败: {e}")
        return {"errcode": -2, "errmsg": str(e)}


def repo_root() -> str:
    # scripts/ -> tech-weekly/scripts
    cwd = os.path.dirname(os.path.abspath(__file__))
    return os.path.dirname(os.path.dirname(cwd))


def norm_space(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip())


def log(msg: str):
    try:
        logger.info(msg)
    except Exception:
        print(msg)


def normalize_tweet_url(url: str) -> str:
    """将推文链接统一规范为 https://x.com/<user>/status/<id>。

    - 处理 twitter.com、mobile.twitter.com → x.com
    - 确保 scheme 为 https
    - 其他域名保持原样
    """
    if not url:
        return url
    try:
        u = urlparse(url)
        netloc = u.netloc.lower()
        path = u.path
        if netloc in ("twitter.com", "www.twitter.com", "mobile.twitter.com"):
            netloc = "x.com"
        scheme = "https"
        # 保留原有 path/query/fragment
        new = urlunparse((scheme, netloc, path, u.params, u.query, u.fragment))
        return new
    except Exception:
        return url


# ---------------------------- images from X ----------------------------



async def _twikit_fetch_user_photos(username: str, max_per_user: int) -> List[Dict]:
    """使用 Twikit 的 GuestClient 抓取某用户近期含图片的推文（无登录，无 API Key）。

    返回结构：[{username, tweet_url, photo_url}]
    """
    items: List[Dict] = []
    try:
        client = GuestClient()  # 若未安装将抛异常
        await client.activate()
        user = await client.get_user_by_screen_name(username)
        tweets = await client.get_user_tweets(user.id)
        count = 0
        # Twikit 的 Result[Tweet] 支持普通迭代；必要时可通过 await tweets.next() 分页。
        for tweet in tweets:
            media_list = getattr(tweet, "media", []) or []
            for m in media_list:
                cls = m.__class__.__name__.lower()
                if "photo" in cls:
                    photo_url = getattr(m, "url", None) or getattr(m, "full_url", None) or getattr(m, "media_url_https", None)
                    if not photo_url:
                        continue
                    # 构造推文链接
                    tuser = getattr(tweet, "user", None)
                    screen_name = getattr(tuser, "screen_name", None) or username
                    tweet_url = normalize_tweet_url(f"https://x.com/{screen_name}/status/{getattr(tweet, 'id', '')}")
                    items.append({
                        "username": screen_name,
                        "tweet_url": tweet_url,
                        "photo_url": photo_url,
                    })
                    count += 1
                    if count >= max_per_user:
                        break
            if count >= max_per_user:
                break
    except Exception as e:
        log(f"WARN: Twikit Guest 抓取 @{username} 失败: {e}")
    return items


def fetch_photo_items_for_user_x(username: str, max_per_user: int) -> List[Dict]:
    """使用 Twikit 的 GuestClient 抓取（不依赖 snscrape）。失败则返回空列表。"""
    if GuestClient is None:
        log("WARN: 未安装 twikit，无法抓取 X 数据。请 pip install twikit")
        return []
    try:
        import asyncio
        return asyncio.run(_twikit_fetch_user_photos(username, max_per_user))
    except Exception as e:
        log(f"WARN: Twikit 抓取异常：{e}")
        return []


def fetch_photos(users: List[str], max_per_user: int) -> List[Dict]:
    all_items: List[Dict] = []
    for u in users:
        u = norm_space(u)
        if not u:
            continue
        log(f"抓取 @{u} 的图片推文…")
        items = fetch_photo_items_for_user_x(u, max_per_user)
        all_items.extend(items)
    # 去重（按 photo_url）
    seen = set()
    deduped = []
    for it in all_items:
        k = it.get("photo_url", "")
        if not k or k in seen:
            continue
        seen.add(k)
        deduped.append(it)
    return deduped


def download_image(url: str, out_path: str, timeout: int = 20, referer: str | None = None) -> bool:
    try:
        final_path = fetch_process_download(url, referer, out_path, timeout=timeout)
        return bool(final_path and os.path.exists(final_path))
    except Exception as e:
        log(f"WARN: 下载图片失败 {url}: {e}")
        return False


def extract_image_urls_from_tweet(tweet_url: str) -> List[str]:
    """代理到模块化提取逻辑，保持统一的回退策略"""
    try:
        return fetch_extract_image_urls_from_tweet(tweet_url)
    except Exception:
        return []


# ---------------------------- quotes from books ----------------------------

BOOK_FILES = {
    "纳瓦尔宝典": "纳瓦尔宝典.txt",
    "宝贵的人生建议": "宝贵的人生建议.txt",
    "论语": "论语.txt",
    "道德经": "道德经.txt",
    "诗经": "诗经.txt",
    "周国平语录": "周国平语录.txt",
    "拉罗什富科·道德箴言录": "拉罗什富科·道德箴言录.txt",
}


def load_quotes(data_dir: str) -> Dict[str, List[str]]:
    quotes: Dict[str, List[str]] = {}
    for book, fname in BOOK_FILES.items():
        path = os.path.join(data_dir, fname)
        if not os.path.exists(path):
            log(f"INFO: 缺少书籍文件 {path}，跳过该来源")
            continue
        try:
            with open(path, "r", encoding="utf-8") as f:
                lines = [norm_space(x) for x in f.read().splitlines()]
                lines = [x for x in lines if x]
                if lines:
                    quotes[book] = lines
        except Exception as e:
            log(f"WARN: 读取 {path} 失败: {e}")
    return quotes


def pick_quote(quotes_by_book: Dict[str, List[str]], prefer_book: str | None = None) -> Dict:
    """从所有书籍中挑选一条合适长度的短句。"""
    candidates = []
    books_order = list(quotes_by_book.keys())
    # 首选某本书
    if prefer_book and prefer_book in quotes_by_book:
        books_order = [prefer_book] + [b for b in books_order if b != prefer_book]
    for book in books_order:
        for q in quotes_by_book.get(book, []):
            ln = len(q)
            if 12 <= ln <= 120:
                candidates.append({"book": book, "text": q})
    if not candidates:
        # 回退：任意一句
        for book in books_order:
            for q in quotes_by_book.get(book, []):
                candidates.append({"book": book, "text": q})
    if not candidates:
        return {"book": "", "text": ""}
    return random.choice(candidates)


# ---------------------------- LLM generation ----------------------------

def build_llm_prompt(book: str, context_lines: List[str]) -> Dict[str, str]:
    """构造大模型提示词，要求生成中文哲思短句，主题受限于指定书籍。

    返回：{"system": ..., "user": ...}
    """
    examples = "\n".join([f"- {ln}" for ln in context_lines[:6]]) if context_lines else "(无示例)"
    system = (
        "你是一位中文哲思文字创作助手。请以经典书籍的思想内核为灵感，"
        "生成 1-2 句中文短句，简洁、含义清晰、富启发性。避免陈词滥调与空话。"
    )
    user = (
        f"仅以《{book}》的思想范围为主题进行创作。\n"
        f"风格与表达应与该书的思想气质相协调。\n"
        f"输出要求：\n"
        f"- 中文，优雅简洁，字数建议 20~100 字；\n"
        f"- 不要复述示例原文，不要逐字引用，进行凝练与再表达；\n"
        f"- 只返回短句正文，不要额外解释或加前后缀。\n"
        f"参考示例（节选）：\n{examples}"
    )
    return {"system": system, "user": user}


def llm_deepseek(prompt: Dict[str, str], api_key: str, temperature: float, max_tokens: int) -> str:
    if not api_key:
        return ""
    try:
        payload = {
            "model": "deepseek-chat",
            "messages": [
                {"role": "system", "content": prompt["system"]},
                {"role": "user", "content": prompt["user"]},
            ],
            "temperature": float(temperature),
            "max_tokens": int(max_tokens),
        }
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        resp = requests.post(DEEPSEEK_API_URL, headers=headers, json=payload, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        content = (
            data.get("choices", [{}])[0]
            .get("message", {})
            .get("content", "")
        )
        return norm_space(content)
    except Exception as e:
        log(f"WARN: DeepSeek 生成失败: {e}")
        return ""


def llm_qwen(prompt: Dict[str, str], api_key: str, temperature: float, max_tokens: int) -> str:
    if not api_key:
        return ""
    try:
        payload = {
            "model": "qwen-plus",
            "input": {
                "messages": [
                    {"role": "system", "content": prompt["system"]},
                    {"role": "user", "content": prompt["user"]},
                ]
            },
            "parameters": {"temperature": float(temperature), "max_tokens": int(max_tokens)},
        }
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        resp = requests.post(DASHSCOPE_API_URL, headers=headers, json=payload, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        # DashScope 返回结构：{output: {text: "..."}} 或 chat：choices -> message -> content
        content = (
            data.get("output", {}).get("text")
            or (data.get("choices", [{}])[0].get("message", {}).get("content"))
            or ""
        )
        return norm_space(content)
    except Exception as e:
        log(f"WARN: 通义千问生成失败: {e}")
        return ""


def pick_quote_llm(quotes_by_book: Dict[str, List[str]], prefer_book: str | None, provider: str, temperature: float, max_tokens: int) -> Dict:
    # 选择书籍
    books = list(quotes_by_book.keys())
    if not books:
        return {"book": "", "text": ""}
    if prefer_book and prefer_book in quotes_by_book:
        book = prefer_book
    else:
        book = random.choice(books)

    context_lines = quotes_by_book.get(book, [])
    prompt = build_llm_prompt(book, context_lines)

    text = ""
    if provider.lower() == "deepseek":
        api_key = os.environ.get("DEEPSEEK_API_KEY", "")
        text = llm_deepseek(prompt, api_key, temperature, max_tokens)
    elif provider.lower() in ("qwen", "dashscope", "tongyi"):
        api_key = os.environ.get("DASHSCOPE_API_KEY", "")
        text = llm_qwen(prompt, api_key, temperature, max_tokens)
    else:
        log(f"WARN: 未知 LLM 提供方 {provider}，回退到本地短句")

    if not text:
        # 回退到本地随机短句
        return pick_quote(quotes_by_book, prefer_book)
    return {"book": book, "text": text}


# ---------------------------- compose markdown ----------------------------

def compose_markdown(title: str, date_str: str, username: str, tweet_url: str, quote: Dict, image_name: str) -> str:
    fm = [
        "---",
        f"title: \"{title}\"",
        f"date: {date_str}",
        "draft: false",
        "tags: [\"AI-Agent\",\"X\",\"图片\"]",
        "categories: [\"MicroPost\"]",
        f"summary: \"来自 @{username} 的图片，配以哲思短句\"",
        "---",
        "",
    ]
    body = [
        f"来源：[@{username}]({tweet_url})",
        "",
        f"![image]({image_name})",
        "",
        f"> {quote.get('text','')}",
        f"—— {quote.get('book','')}",
        "",
    ]
    return "\n".join(fm + body)


def compose_markdown_collection(title: str, date_str: str, entries: List[Dict]) -> str:
    """生成多图合集的 Markdown。

    entries: [{username, tweet_url, quote: {text, book}, image_name}]
    """
    fm = [
        "---",
        f"title: \"{title}\"",
        f"date: {date_str}",
        "draft: false",
        "tags: [\"AI-Agent\",\"X\",\"图片\",\"合集\"]",
        "categories: [\"MicroPost\"]",
        f"summary: \"{len(entries)} 张图片合集，配以哲思短句\"",
        "---",
        "",
    ]
    body: List[str] = []
    for i, e in enumerate(entries, start=1):
        body.extend([
            f"## 第 {i} 张：@{e.get('username','')}",
            "",
            f"来源：[@{e.get('username','')}]({e.get('tweet_url','')})",
            "",
            f"![image]({e.get('image_name','')})",
            "",
            f"> {e.get('quote',{}).get('text','')}",
            f"—— {e.get('quote',{}).get('book','')}",
            "",
        ])
    return "\n".join(fm + body)


# ---------------------------- config ----------------------------

def default_config_path() -> str:
    root = repo_root()
    wx_cfg = os.path.join(root, "wx-sites", "config.yml")
    if os.path.exists(wx_cfg):
        return wx_cfg
    return wx_cfg


def load_config(path: str | None) -> Dict:
    """加载 YAML 或 JSON 配置文件。

    支持键：users(list[str]), prefer_book(str), use_llm(bool), llm_provider(str),
           llm_temperature(float), llm_max_tokens(int), llm_api_key(str), max_per_user(int), output(str)
    """
    cfg: Dict = {}
    final_path = path or default_config_path()
    if not final_path or not os.path.exists(final_path):
        return cfg
    try:
        ext = os.path.splitext(final_path)[1].lower()
        with open(final_path, "r", encoding="utf-8") as f:
            content = f.read()
            if ext in (".yml", ".yaml") and yaml is not None:
                cfg = yaml.safe_load(content) or {}
            elif ext == ".json":
                cfg = json.loads(content)
            else:
                # 尝试 YAML，然后回退 JSON
                if yaml is not None:
                    try:
                        cfg = yaml.safe_load(content) or {}
                    except Exception:
                        cfg = json.loads(content)
                else:
                    cfg = json.loads(content)
        if not isinstance(cfg, dict):
            cfg = {}
    except Exception as e:
        log(f"WARN: 加载配置失败 {final_path}: {e}")
        cfg = {}
    return cfg


# ---------------------------- main ----------------------------

def main():
    ap = argparse.ArgumentParser(description="从本地 x-images 目录读取图片，生成图文（支持多图合集）")
    ap.add_argument("--local-dir", type=str, default="", help="本地图片目录，默认 wx-sites/x-images")
    ap.add_argument("--output", type=str, default="wx-sites/output", help="输出目录（相对或绝对路径）")
    ap.add_argument("--config", type=str, default="", help="配置文件路径（YAML 或 JSON），默认 wx-sites/config.yml")
    ap.add_argument("--count", type=int, default=6, help="本次生成包含的图片数量（默认 6；0 表示全部）")
    # WeChat 上传
    ap.add_argument("--wechat-upload", type=lambda x: x.lower() == "true", default=None, help="生成后上传为微信草稿（默认 false）")
    ap.add_argument("--wechat-appid", type=str, default="", help="微信公众号 appid（可用环境变量 WECHAT_APPID）")
    ap.add_argument("--wechat-secret", type=str, default="", help="微信公众号 secret（可用环境变量 WECHAT_SECRET）")
    args = ap.parse_args()
    # 指标启动
    try:
        metrics.start("main")
    except Exception:
        pass
    # 加载配置并融合 CLI 参数（CLI 优先）
    cfg = load_config(args.config or None)
    local_dir = args.local_dir or str(cfg.get("local_dir", ""))
    if not local_dir:
        local_dir = os.path.join(repo_root(), "wx-sites", "x-images")

    root = repo_root()
    data_dir = os.path.join(root, "tech-weekly", "data", "philosophy")
    quotes_by_book = load_quotes(data_dir)
    if not quotes_by_book:
        log("WARN: 未找到任何书籍短句文件，将生成无配文的图文（仅图片与来源）")

    # 其他参数融合（仅本地与微信上传相关）
    output_dir = args.output or str(cfg.get("output", args.output))
    count = int(args.count if args.count is not None else int(cfg.get("count", cfg.get("image_count", 6))))
    # 上传设置：CLI 优先，其次配置
    wechat_upload = (args.wechat_upload if args.wechat_upload is not None else bool(cfg.get("wechat_upload", False)))
    wechat_appid = args.wechat_appid or str(cfg.get("wechat_appid", "")) or os.environ.get("WECHAT_APPID", "")
    wechat_secret = args.wechat_secret or str(cfg.get("wechat_secret", "")) or os.environ.get("WECHAT_SECRET", "")
    # 代理配置在本地模式下通常不需要，若配置存在则忽略

    # 图片来源：本地扫描，准备 entries 列表
    entries: List[Dict] = []
    # 输出目录
    ts = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = os.path.join(os.path.abspath(output_dir), f"x-agent-{ts}")
    os.makedirs(out_dir, exist_ok=True)

    # 扫描本地目录并复制到输出目录后做压缩
    count = max(0, count)
    all_paths = list_local_images(local_dir, None if count == 0 else count)
    if not all_paths:
        print(f"ERROR: 本地目录无可用图片：{local_dir}", file=sys.stderr)
        sys.exit(1)
    import shutil
    for idx, src in enumerate(all_paths, start=1):
        try:
            ext = os.path.splitext(src)[1].lower() or ".jpg"
            img_name = f"image-{idx}{ext}"
            dst = os.path.join(out_dir, img_name)
            try:
                metrics.start(f"download_{idx}")
            except Exception:
                pass
            shutil.copyfile(src, dst)
            final = ensure_quality_and_compress(dst)
            quote = generate_caption(src)
            entries.append({
                "username": "本地图库",
                "tweet_url": "",
                "quote": quote,
                "image_name": os.path.basename(final),
                "image_path": final,
            })
            try:
                metrics.inc("download.success")
                metrics.stop(f"download_{idx}")
            except Exception:
                pass
        except Exception as e:
            log(f"WARN: 处理图片失败：{src} — {e}")
            try:
                metrics.inc("download.fail")
                metrics.stop(f"download_{idx}")
            except Exception:
                pass

    # 去重处理，避免重复图片或推文
    try:
        entries = dedupe_entries(entries)
    except Exception:
        pass

    if not entries:
        print("ERROR: 未生成任何有效条目。", file=sys.stderr)
        sys.exit(1)

    # 生成 Markdown（合集或单图）
    date_str = dt.datetime.now().strftime("%Y-%m-%d")
    if len(entries) == 1:
        e = entries[0]
        title = f"图文：@{e.get('username','')} + {e.get('quote',{}).get('book','哲思')}"
        md = cs_compose_markdown(title, date_str, e.get("username",""), e.get("tweet_url",""), e.get("quote",{}), e.get("image_name","image.jpg"))
    else:
        title = f"图文合集：{len(entries)} 张图片 + 哲思"
        md = cs_compose_markdown_collection(title, date_str, entries)
    md_path = os.path.join(out_dir, "post.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md)

    log(f"生成成功：{md_path} (共 {len(entries)} 张图片，目录: {out_dir})")
    try:
        metrics.inc("entries_total", len(entries))
    except Exception:
        pass

    # 可选：上传到微信公众号草稿箱（单条草稿，内容包含多张图片）
    if wechat_upload:
        if not wechat_appid or not wechat_secret:
            log("ERROR: 缺少微信 appid/secret，无法上传草稿。请通过参数或环境变量提供。")
            sys.exit(2)
        api = WeChatAPI(wechat_appid, wechat_secret)
        access_token = api.get_access_token()
        if not access_token:
            log("ERROR: 获取 access_token 失败，终止上传。")
            sys.exit(2)
        # 封面采用第一张图片的永久素材
        thumb_media_id = api.add_material_image(entries[0]["image_path"]) if entries else ""
        if not thumb_media_id:
            log("ERROR: 上传永久图片素材失败，终止上传。")
            sys.exit(2)

        # 内容图片（每张上传换取可在内容中引用的 URL）
        content_blocks: List[str] = []
        for i, e in enumerate(entries, start=1):
            content_img_url = api.uploadimg_for_content(e["image_path"])  # 返回可用于内容的 URL
            if not content_img_url:
                log(f"WARN: 第 {i} 张内容图片上传失败，跳过该图片展示")
                try:
                    metrics.inc("wechat.content_upload_fail")
                except Exception:
                    pass
                continue
            try:
                metrics.inc("wechat.content_uploaded")
            except Exception:
                pass
            block = (
                f"<h2>第 {i} 张：@{e.get('username','')}</h2>"
                f"<p>来源：<a href=\"{e.get('tweet_url','')}\">@{e.get('username','')}</a></p>"
                f"<p><img src=\"{content_img_url}\" alt=\"image-{i}\" /></p>"
                f"<blockquote>{e.get('quote',{}).get('text','')}</blockquote>"
                f"<p>—— {e.get('quote',{}).get('book','')}</p>"
            )
            content_blocks.append(block)
        html = "".join(content_blocks)
        if not html:
            log("ERROR: 所有内容图片上传失败，终止上传。")
            sys.exit(2)

        try:
            digest = auto_summary(entries, max_len=54)
        except Exception:
            digest = norm_space(entries[0].get("quote", {}).get("text", ""))[:54]
        article = {
            "title": title,
            "author": f"@{entries[0].get('username','')}" if entries else "",
            "digest": digest,
            "content": html,
            "content_source_url": entries[0].get("tweet_url", "") if entries else "",
            "thumb_media_id": thumb_media_id,
            "need_open_comment": 0,
            "only_fans_can_comment": 0,
        }
        result = api.draft_add_news(article)
        errcode = result.get("errcode", 0)
        if errcode != 0:
            log(f"ERROR: 上传草稿失败: {result}")
            try:
                metrics.inc("wechat.draft_fail")
            except Exception:
                pass
            sys.exit(2)
        else:
            log(f"微信草稿上传成功: {result}")
            try:
                metrics.inc("wechat.draft_success")
            except Exception:
                pass

    # 结束与导出指标
    try:
        metrics.stop("main")
        mpath = os.path.join(out_dir, "metrics.json")
        metrics.dump_json(mpath)
        log(f"指标已保存：{mpath}")
    except Exception:
        pass


if __name__ == "__main__":
    main()