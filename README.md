# 📕 小红书评论采集 SaaS

多平台社交媒体评论批量采集与分析平台。支持用户注册/登录、积分计费、AI 智能分析。

## ✨ 核心功能

- 🔍 **关键词搜索** → 自动搜索笔记 → 批量采集评论
- 🤖 **AI 智能分析** — 集成阿里云百炼（全模型）+ DeepSeek，自动情感分析/摘要/报告
- 💳 **积分计费系统** — 用户注册赠积分、采集扣积分、管理后台充值
- 🏠 **IP 隔离代理模式** — 每个用户本地运行 Agent，流量走自己IP，不连累服务器
- 🛡️ **管理后台** — 用户管理、积分充值、数据统计
- 📥 **CSV 一键导出** — 带情感标签和质量评分

## 🚀 快速启动

### 零依赖版本（推荐新手）

```bash
python start.py
```

浏览器打开 http://localhost:5050 ，管理员: `admin@saas.com` / `admin123`

### 完整版本（全部功能）

```bash
pip install flask flask-cors requests xhshow
npm install
npm run build
python server.py
```

## 📂 项目结构

```
├── start.py                # 零依赖一键启动（纯标准库）
├── server.py               # Flask 完整后端
├── models.py               # 数据库模型（用户/积分/日志）
├── ai_service.py           # AI 服务（百炼 + DeepSeek）
├── collector_agent.py      # 本地采集代理
├── start_agent.bat         # Windows 一键启动 Agent
├── start_agent.sh          # Mac/Linux 一键启动 Agent
├── src/
│   ├── App.tsx             # React 前端主界面
│   └── utils/analysis.ts   # 情感分析/广告检测/质量评分
└── dist/                   # 构建后的前端静态文件
```

## 🔑 启用 AI 分析

```bash
# 百炼（阿里云）— 免费额度 100万 tokens/月
export DASHSCOPE_API_KEY=sk-你的key

# DeepSeek — ¥0.2/百万输入 tokens
export DEEPSEEK_API_KEY=sk-你的key
```

## ⚠️ 免责声明

本项目仅供学习研究使用。请遵守小红书用户协议、《网络安全法》《数据安全法》《个人信息保护法》。使用者自行承担相关责任。

## 📄 License

MIT
