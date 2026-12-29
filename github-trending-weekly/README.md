# GitHub 每周 & 每月热门项目 Top 20 自动周报

自动抓取 GitHub Trending 官方 **每周（Weekly）Top 20** 与 **每月（Monthly）Top 20** 排行榜，结合仓库描述与 README 内容通过 **Gemini API** 生成简短、直白的中文功能与作用说明（附完整项目链接），并于 **每天北京时间 09:20** 自动通过 Gmail SMTP 推送至指定邮箱。

## 核心功能

- **双榜抓取**：实时解析 GitHub Trending 官方 `weekly` 和 `monthly` 全语言总榜前 20 名（若官方页面某周期上榜项目不足 20 个，则自动展示全部上榜项目），自动提取编程语言、总 Star 数、本周/本月新增 Star 数及双榜重合标识。
- **中文功能与作用总结**：自动抓取每个不重复仓库的 README 摘要，批量调用 Gemini API（默认 `gemini-3.5-flash-lite`）生成 1~2 句精炼中文功能与作用说明；若未配置 API Key 或接口异常，自动降级为免费中文翻译或原生简介，保证任务稳定送达。
- **多端兼容邮件排版**：同时生成适配 Gmail 与 Outlook/企业邮箱的响应式 HTML 邮件和纯文本备选版本，每个项目均带可点击标题及明文链接 URL。
- **零维护定时推送**：通过 GitHub Actions 定时触发（`cron: '20 1 * * *'`，对应北京时间每天 09:20），同时发送至 `worth0307@gmail.com` 和 `Jie.Ren@adidas.com`，支持随时在 Actions 页面手动触发测试（含 `dry_run` 预览模式）。

## 目录结构

```text
github-trending-weekly/
├── README.md
├── requirements.txt
├── .env.example
├── src/
│   ├── config.py          # 环境变量配置加载
│   ├── models.py          # 数据模型定义
│   ├── scraper.py         # GitHub Trending 抓取与 README 摘要提取
│   ├── summarizer.py      # Gemini API 批量中文总结与自动降级
│   ├── email_renderer.py  # HTML & 纯文本邮件渲染
│   ├── mailer.py          # Gmail SMTP (SSL/STARTTLS) 发信模块
│   └── main.py            # CLI 主入口
└── tests/
    └── test_pipeline.py   # 单元测试
```

## 快速启用（GitHub Actions 配置）

在 GitHub 仓库页面进入 **Settings → Secrets and variables → Actions → Repository secrets**，添加以下 3 个密钥：

| Secret 名称 | 是否必填 | 说明 |
| --- | --- | --- |
| `SMTP_USER` | **必填** | 发件人 Gmail 邮箱地址（例如 `yourname@gmail.com`） |
| `SMTP_PASSWORD` | **必填** | Gmail **16 位应用专用密码**（非登录密码） |
| `GEMINI_API_KEY` | 推荐 | Google AI Studio 免费申请的 Gemini API Key（未填则自动降级为免费翻译） |

### 如何获取 Gmail 应用专用密码？
1. 打开你的 Google 账号安全设置：https://myaccount.google.com/security
2. 确保已开启 **两步验证（2-Step Verification）**。
3. 访问 https://myaccount.google.com/apppasswords 创建一个应用密码（名称可填 `GitHub Trending`）。
4. 复制生成的 16 位密码（去掉空格或保留均可，建议去掉空格）填入仓库 Secret `SMTP_PASSWORD`。

### 如何获取免费的 Gemini API Key？
1. 访问 Google AI Studio：https://aistudio.google.com/apikey
2. 点击 **Create API key** 生成密钥，填入仓库 Secret `GEMINI_API_KEY`。

### 可选 Variables（自定义收件人或模型）
如需修改默认收件人或模型，可在 **Settings → Secrets and variables → Actions → Variables** 中设置：
- `EMAIL_TO`：默认 `worth0307@gmail.com,Jie.Ren@adidas.com`（英文逗号分隔）
- `GEMINI_MODEL`：默认 `gemini-3.5-flash-lite`
- `SMTP_HOST`：默认 `smtp.gmail.com`
- `SMTP_PORT`：默认 `465`（SSL；若使用 `587` 将自动启用 STARTTLS）

## 手动测试运行

配置完 Secrets 后，可在 GitHub 仓库顶部进入 **Actions → GitHub Trending Weekly Digest → Run workflow**：
- 勾选 **dry_run** 可仅抓取并生成 `digest-preview.html`（可在运行结果的 Artifacts 中下载预览），不发邮件。
- 不勾选 **dry_run** 将立即发送一封真实邮件到收件箱，验证 Gmail 和公司邮箱是否都能正常收到。

> **关于定时精度说明**：GitHub Actions 的 `cron` 任务在整点/高峰时段偶尔会有 5~15 分钟的官方调度队列延迟，属于 GitHub 平台正常特性；每天上午仍会稳定完成推送。

## 本地运行与测试

```bash
cd github-trending-weekly
pip install -r requirements.txt

# 运行单元测试
python -m unittest discover -s tests -v

# 本地试跑（不发邮件，同时输出 HTML 预览文件）
python -m src.main --dry-run --output-html digest-preview.html
```
