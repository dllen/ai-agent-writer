import os
import re
from typing import List, Dict, Optional


def norm_space(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip())


def clean_text(text: str) -> str:
    t = norm_space(text)
    t = t.replace("\u3000", " ")
    return t


def dedupe_entries(entries: List[Dict]) -> List[Dict]:
    seen = set()
    result = []
    for e in entries:
        key = norm_space(e.get("quote", {}).get("text", ""))
        if not key:
            key = e.get("image_name", "")
        if key in seen:
            continue
        seen.add(key)
        result.append(e)
    return result


def auto_summary(entries: List[Dict], max_len: int = 80) -> str:
    texts = [norm_space(e.get("quote", {}).get("text", "")) for e in entries]
    texts = [t for t in texts if t]
    joined = "；".join(texts[:3])
    return joined[:max_len]


def compose_markdown(title: str, date: str, username: str, tweet_url: str, quote: Dict, image_name: str) -> str:
    return (
        f"---\n"
        f"title: {title}\n"
        f"date: {date}\n"
        f"tags: [哲思, 图片]\n"
        f"---\n\n"
        f"![image]({image_name})\n\n"
        f"> {clean_text(quote.get('text',''))}\n\n"
        f"—— {quote.get('book','')}\n\n"
        f"来源：[{username}]({tweet_url})\n"
    )


def compose_markdown_collection(title: str, date: str, entries: List[Dict]) -> str:
    lines = [
        "---",
        f"title: {title}",
        f"date: {date}",
        "tags: [哲思, 图片合集]",
        "---",
        "",
    ]
    for i, e in enumerate(entries, start=1):
        lines.extend([
            f"## 第 {i} 张：@{e.get('username','')}",
            f"来源：[{e.get('username','')}]({e.get('tweet_url','')})",
            f"![image-{i}]({e.get('image_name','')})",
            f"> {clean_text(e.get('quote',{}).get('text',''))}",
            f"—— {e.get('quote',{}).get('book','')}",
            "",
        ])
    return "\n".join(lines)


def compose_html_collection(entries: List[Dict]) -> str:
    blocks: List[str] = []
    for i, e in enumerate(entries, start=1):
        block = (
            f"<h2>第 {i} 张：@{e.get('username','')}</h2>"
            f"<p>来源：<a href=\"{e.get('tweet_url','')}\">@{e.get('username','')}</a></p>"
            f"<p><img src=\"{e.get('image_url','')}\" alt=\"image-{i}\" /></p>"
            f"<blockquote>{clean_text(e.get('quote',{}).get('text',''))}</blockquote>"
            f"<p>—— {e.get('quote',{}).get('book','')}</p>"
        )
        blocks.append(block)
    return "".join(blocks)