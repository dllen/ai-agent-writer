# wx-sites 子项目

面向微信公众号与个人站点的自动化内容生产与发布工具集。包含从 X(Twitter) 抓取图片、生成图文内容（Markdown/HTML）、并可选上传到微信公众号草稿箱的完整流程。

## 目录结构

```
wx-sites/
├── config.yml                 # 子项目配置（可选）
├── output/                    # 运行产物输出目录
└── scripts/
    ├── modules/               # 模块化组件（可独立复用）
    │   ├── __init__.py
    │   ├── config.py          # 统一配置加载与代理设置
    │   ├── content_store.py   # 内容清洗、去重、摘要与 Markdown 生成
    │   ├── image_fetcher.py   # 图片抓取、回退解析、质量检查与压缩
    │   ├── logger.py          # 控制台/文件日志
    │   ├── metrics.py         # 简单计时与计数指标收集
    │   └── wechat_uploader.py # 微信公众号 API 封装
    ├── requirements.txt       # Python 运行依赖
    └── x_image_agent.py       # 主脚本（命令行入口）
```

## 核心功能

- 图片抓取：
  - 支持直接图片链接或从推文页解析（syndication/widgets API 与 `r.jina.ai` 多层回退）。
  - 自动附带合理的 `User-Agent` 与 `Referer`，可配置代理。
  - 质量检查与压缩（确保图片可在微信和站点正常展示）。
- 内容生成：
  - 对图片与文案进行去重与清洗。
  - 自动摘要（合集）与 Markdown 生成（单图/多图）。
- 微信上传：
  - 获取 `access_token`，上传永久素材作为封面。
  - 上传正文图片并生成富文本 HTML 内容。
  - 以草稿形式发布（保留为多图单文稿，后续可扩展为多条批量草稿）。
- 可观测性：
  - 统一日志输出。
  - 计时与计数指标，运行结束导出为 `metrics.json`。

## 环境与安装

- Python 版本：建议 Python 3.10+
- 安装依赖：

```bash
pip install -r wx-sites/scripts/requirements.txt
```

## 配置

- 支持两种配置来源（按优先级）：
  1. 命令行参数（优先）
  2. 配置文件：
     - `wx-sites/config.yml`（若存在则优先）
     - 或 `tech-weekly/data/x_agent.yml`

- 配置示例（可根据需要裁剪）：

```yaml
# wx-sites/config.yml
users: ["naval", "OpenAI"]
max_per_user: 30
output: tech-weekly/scripts/output
count: 6
use_llm: false
llm_provider: deepseek      # deepseek|qwen（可选）
llm_temperature: 0.7
llm_max_tokens: 128
wechat_upload: false
proxy: "http://127.0.0.1:7890"
wechat_appid: "YOUR_APPID"
wechat_secret: "YOUR_SECRET"
```

- 环境变量（可替代配置文件字段）：
  - `WECHAT_APPID`、`WECHAT_SECRET`
  - 代理：`HTTP_PROXY`、`HTTPS_PROXY`、`ALL_PROXY`

## 使用示例

- 单图生成（抓取 1 张并生成 Markdown）：

```bash
python wx-sites/scripts/x_image_agent.py \
  --users "naval" \
  --count 1 \
  --output "tech-weekly/scripts/output"
```

- 多图合集（抓取多张并生成合集 Markdown）：

```bash
# 本地图片扫描模式（从 wx-sites/x-images 读取）
python wx-sites/scripts/x_image_agent.py \
  --local-dir "wx-sites/x-images" \
  --count 6 \
  --output "wx-sites/output"
```

- 手动指定图片与来源（跳过抓取）：

```bash
# 本地图片（自动扫描，无需提供 URL）
python wx-sites/scripts/x_image_agent.py \
  --local-dir "wx-sites/x-images" \
  --output "wx-sites/output"
```

- 使用代理：

```bash
python wx-sites/scripts/x_image_agent.py \
  --users "naval" \
  --count 3 \
  --proxy "http://127.0.0.1:7890"
```

- 上传到微信公众号草稿箱（需配置 `appid/secret`）：

```bash
export WECHAT_APPID=your_appid
export WECHAT_SECRET=your_secret
python wx-sites/scripts/x_image_agent.py \
  --local-dir "wx-sites/x-images" \
  --count 6 \
  --wechat-upload true \
  --output "wx-sites/output"
```

## 输出与文件

- 每次运行会在 `wx-sites/output/` 或你指定的 `--output` 路径下创建子目录：

```
output/x-agent-YYYYMMDD-HHMMSS/
├── image-1.jpg
├── image-2.jpg
├── ...
├── post.md          # 生成的 Markdown（单图或合集）
└── metrics.json     # 指标采集结果（计时与计数）
```

## 日志与指标

- 日志由 `modules/logger.py` 统一输出。
- 指标由 `modules/metrics.py` 采集：
  - 计时：`main`、`download_{i}`（每张图片下载）
  - 计数：`download.success`、`download.fail`、`entries_total`、`wechat.content_uploaded`、`wechat.content_upload_fail`、`wechat.draft_success`、`wechat.draft_fail`
- 运行结束自动写入 `metrics.json`。

## 模块说明

- `modules/image_fetcher.py`
  - `process_download(url, referer, out_path, timeout)`：下载图片（重试与质量检查）。
  - `extract_image_urls_from_tweet(tweet_url)`：从推文页解析图片链接（多层回退）。
- `modules/content_store.py`
  - `dedupe_entries(entries)`：去重。
  - `auto_summary(entries, max_len)`：自动摘要（合集）。
  - `compose_markdown(...)`、`compose_markdown_collection(...)`：生成 Markdown。
- `modules/wechat_uploader.py`
  - `WeChatAPI.get_access_token()`、`add_material_image(path)`、`uploadimg_for_content(path)`、`draft_add_news(article)`。
- `modules/logger.py`：`setup_logger(name, log_file)`。
- `modules/metrics.py`：`start(name)`、`stop(name)`、`inc(name, value=1)`、`dump_json(path)`。
- `modules/config.py`：`load_config(path)`、`merge_args_config(args, cfg)`、`apply_proxy_env(proxy)`（按需使用）。

## 测试与覆盖率

- 本子项目已在 `requirements.txt` 中包含测试依赖：`pytest`、`pytest-cov`。
- 运行测试与覆盖率：

```bash
pytest -q --cov=wx-sites/scripts/modules --cov-report=term-missing
```

- 建议为以下模块补充单元测试：
  - `image_fetcher.py`：下载回退与质量检查（可用 `responses/requests_mock`）。
  - `content_store.py`：去重、清洗与 Markdown 生成。
  - `wechat_uploader.py`：API 交互（用 `responses` 桩替换线上请求）。

## 常见问题（FAQ）

- 下载失败：
  - 请设置代理（`--proxy` 或环境变量），并确认推文页可访问。
  - 若原链接失效，脚本会尝试回退解析；仍失败时可手动指定 `--image-url`。
- 微信上传失败：
  - 请检查 `appid/secret` 是否正确；接口返回的 `errcode/errmsg` 会在日志中显示。
  - 图片大小与类型需符合公众号限制（脚本已做基础压缩处理）。
- 生成内容不满意：
  - 可切换为使用本地书籍短句或启用 LLM（需自行提供 API Key 与 provider）。

---

如需将该子项目集成到 CI 或站点构建流程，可在运行后将 `post.md` 文件移动到站点的内容目录（例如 `site/content/posts/` 或你自定义的位置）。