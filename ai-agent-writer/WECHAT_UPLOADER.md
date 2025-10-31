# 微信公众号草稿上传脚本使用说明

主脚本：`wechat_uploader.py`

## 功能
- 读取 Markdown 或 HTML 草稿
- 自动打开并登录（或复用会话）微信公众号后台
- 将内容填充到图文编辑器，设置标题与封面
- 保存为草稿；支持多图文消息（多篇文章）

## 环境
- Python 3.8+
- Playwright（Chromium），首次需安装：
  - `playwright install chromium --with-deps`

## 依赖安装
```bash
pip install -r requirements.txt
```

## 配置
示例：`wechat_uploader.example.yml`
```yaml
use_own_browser: true
mp_base_url: "https://mp.weixin.qq.com"
content_format: "markdown"   # 或 "html"
articles:
  - title: "叔本华《人生的智慧》：哲思语录精选"
    cover_path: "samples/cover1.jpg"
    content_path: "samples/article1.md"
  - title: "尼采《查拉图斯特拉如是说》：思想的锋刃"
    cover_path: "samples/cover2.jpg"
    content_path: "samples/article2.html"
```

环境变量（`.env`）：
```env
BROWSER_PATH="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
BROWSER_USER_DATA="/Users/YourName/Library/Application Support/Google/Chrome"
```
开启 `use_own_browser: true` 后将复用本地浏览器数据，通常可保持已登录状态；否则会打开新浏览器并提示扫码登录。

## 运行
```bash
python wechat_uploader.py --config wechat_uploader.example.yml
```

## 说明与限制
- 微信公众平台的前端结构可能变化；脚本尝试多种选择器，但在少数情况下可能需要更新选择器。
- 若页面跳到登录，脚本会等待你在打开的浏览器内扫码登录，然后继续执行。
- 多图文：脚本会尝试点击“添加”按钮增加文章槽位，并依次设置标题、封面与内容。

## 错误代码对照表
| 代码 | 含义 |
|------|------|
| E_LOGIN_REQUIRED | 需要登录或会话失效 |
| E_SELECTOR_NOT_FOUND | 编辑器元素未找到 |
| E_UPLOAD_FAILED | 封面或图片上传失败 |
| E_SAVE_FAILED | 保存草稿失败 |
| E_UNSUPPORTED_FORMAT | 不支持的草稿格式 |
| E_CONFIG_INVALID | 配置缺失或无效 |

## 测试
- 单元测试：解析与格式化、配置校验
- 集成测试：需要真实账号与已登录浏览器；默认跳过，可在 CI 之外本地运行。