from typing import List, Dict
import os


def to_wechat_html(title: str, quote: str, selected: List[Dict]) -> str:
    # Simple WeChat-friendly HTML with images stacked and body text paragraph
    imgs_html = "\n".join(
        [f"<p><img src='{_rel_path(i.get('path',''))}' style='max-width:100%;height:auto'/></p>" for i in selected]
    )
    body_html = f"<p>{quote}</p>"
    html = f"""
<!DOCTYPE html>
<html lang=\"zh-CN\">
<head>
  <meta charset=\"utf-8\" />
  <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\" />
  <title>{escape(title)}</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'PingFang SC', 'Microsoft YaHei', sans-serif; line-height: 1.8; padding: 16px; }}
    h1 {{ font-size: 22px; margin-bottom: 12px; }}
    p {{ font-size: 16px; color: #333; }}
  </style>
</head>
<body>
  <h1>{escape(title)}</h1>
  {body_html}
  {imgs_html}
</body>
</html>
"""
    return html.strip()


def escape(s: str) -> str:
    return (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\"", "&quot;")
        .replace("'", "&#39;")
    )


def _rel_path(path: str) -> str:
    # editor usually accepts relative path; keep file name only
    return os.path.basename(path)