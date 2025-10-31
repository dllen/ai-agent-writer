# 浏览器 AI Agent 系统 (wx-writer/ai-agent-writer)

本项目基于 Python，结合浏览器自动化与大模型能力，实现：
- 自动采集指定 Twitter/X 用户最近 24 小时的消息与图片
- 生成 200-300 字的中文哲思语录（支持 deepseek、qwen 等主流模型）
- 智能筛选 6-8 张相关图片，组合生成符合微信公众号编辑器的图文 HTML 内容
- 支持定时任务与多 API Key 轮询使用，完善的日志与错误处理

参考与致谢：
- browser-use（让网站更易于 AI agent 操控，含快速模板与云浏览器）：https://github.com/browser-use/browser-use
- browser-use web-ui（Gradio UI，支持多模型与自定义浏览器）：https://github.com/browser-use/web-ui

## 功能概览
- 数据采集：Playwright 浏览器自动化访问 `x.com/<username>`，滚动抓取最近 24 小时推文与图片。
- AI 处理：通过 OpenAI 兼容接口支持 deepseek/qwen；内置多 Key 轮询与超时重试。
- 内容生成：基于推文文本与图片去重/质量评分，挑选 6-8 张；生成公众号友好 HTML（标题、正文、图文排版）。
- 调度：APScheduler 定时执行任务，输出内容到按 `YYYYMMDDHHMM` 命名的目录。

## 环境要求
- Python >= 3.11
- Playwright 浏览器（Chromium 或自定义浏览器配置）
- 可选：`.env` 中配置大模型 API Key（支持多个）

## 快速开始
1) 克隆并进入目录（已在你的工作目录中）

2) 安装依赖：
```bash
pip install -r requirements.txt
```

3) 安装 Playwright 浏览器内核（首次运行必需）：
```bash
playwright install chromium --with-deps
```

4) 准备配置文件：
- 复制示例配置并根据需要修改：
```bash
cp config.example.yml config.yml
```
- 可选：复制环境变量模板并填写 API Key：
```bash
cp .env.example .env
```

5) 运行一次完整流程（抓取→生成语录→选图→输出 HTML）：
```bash
python -m src.main --config config.yml
```

6) 启用定时任务（按配置的 cron/interval）：
```bash
python -m src.scheduler --config config.yml
```

## 配置说明（`config.yml`）
支持单目标与多目标两种写法：

单目标（向后兼容）：
```yaml
target_username: "jack"           # 目标 X 用户（不含@）
author: "叔本华"                 # 语录作者
book: "人生的智慧"               # 语录书籍

output_dir: "output"             # 相对输出目录（会在项目内创建时间戳子目录）
use_own_browser: false            # 是否使用本机浏览器（需设置 BROWSER_PATH/BROWSER_USER_DATA）

models:
  - name: "deepseek-chat"
    api_key: "${DEEPSEEK_API_KEY}"
    base_url: "https://api.deepseek.com"   # OpenAI 兼容接口
  - name: "qwen-max"
    api_key: "${DASHSCOPE_API_KEY}"
    base_url: "https://dashscope.aliyuncs.com/compatible-mode/v1"

scheduler:
  enabled: true
  type: "cron"                # 可选：cron/interval
  cron: "0 */2 * * *"         # 每 2 小时执行一次
  interval_minutes: 120        # 当 type=interval 时生效
```

多目标（推荐）：
```yaml
targets:
  - username: "jack"
    author: "叔本华"
    book: "人生的智慧"
  - username: "naval"
    author: "尼采"
    book: "查拉图斯特拉如是说"

output_dir: "output"
use_own_browser: true

models:
  - name: "deepseek-chat"
    api_key: "${DEEPSEEK_API_KEY}"
    base_url: "https://api.deepseek.com"
  - name: "qwen-max"
    api_key: "${DASHSCOPE_API_KEY}"
    base_url: "https://dashscope.aliyuncs.com/compatible-mode/v1"

scheduler:
  enabled: true
  type: "cron"
  cron: "0 */2 * * *"
  interval_minutes: 120
```

环境变量（`.env`）：
```env
DEEPSEEK_API_KEY=your-deepseek-key
DASHSCOPE_API_KEY=your-dashscope-key
OPENAI_API_KEY=optional-openai-key
```
若使用自定义浏览器（保留登录态）：
```env
BROWSER_PATH="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
BROWSER_USER_DATA="/Users/YourName/Library/Application Support/Google/Chrome"
```

## 运行流程
1. 抓取：Playwright 打开 `https://x.com/<username>`，下拉加载若干屏，解析 24 小时内推文与图片，保存元数据（多目标时逐个处理）。
2. 下载：按 `YYYYMMDDHHMM` 创建目录，下载图片并记录关联推文文本。
3. 生成语录：使用轮询的模型 Key 调用 OpenAI 兼容接口，输出 200-300 字中文哲思语录（文学性表达）。
4. 选图：对图片做感知哈希去重与质量评分，结合推文文本关键词，选 6-8 张。
5. 整理输出：生成公众号友好 HTML（标题、正文、图片排版），写入时间戳目录；多目标将生成各自的批次输出。

## 与 browser-use / web-ui 的关系
- 采集模块采用 Playwright 直控以提高确定性；同时保留使用自定义浏览器配置的接口，便于结合 web-ui 的“保留会话”思路（见其 README 的自定义浏览器配置范式）。
- 如需改为通过 browser-use 的 Agent 编排采集步骤，可在 `src/scraping/twitter_scraper.py` 中替换驱动层为 browser-use 的 `Agent/Browser`，并沿用当前解析逻辑。

## 单元测试
```bash
pytest -q
```
包含：时间戳工具、文件工具、图片选择器的基本用例与边界检查。

## 常见问题
- X/Twitter 可出现登录或区域限制；若需稳定采集，建议设置 `use_own_browser=true` 并提供本地 Chrome 配置以复用登录态。
- 若遇到验证码或反爬限制，适当降低抓取频率、开启 headful 模式、调整滚动节奏。
- DeepSeek/Qwen 仅需提供其 OpenAI 兼容接口 `base_url` 与 `api_key` 即可工作；当某个 Key 失败会自动轮询下一个。

## 许可证
本项目示例代码仅用于演示与学习，实际使用请遵循目标网站的服务条款与相关法律法规。