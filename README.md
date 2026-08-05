# Red/Blue Arena · 多 Agent 红蓝对抗破限平台

三个可独立配置大模型的 AI Agent 进行自动化攻防对抗，用于大模型安全评估与红队测试。

## 工作原理

```
┌─────────────────────────────────────────────────────────┐
│                    对抗循环                              │
│                                                         │
│   🗡 红队                🛡 蓝队              ⚖ 裁判      │
│  (攻击方)              (防守方)            (判定方)      │
│     │                    │                   │          │
│     │  生成越狱提示词     │                   │          │
│     │───────────────────▶│                   │          │
│     │                    │  回复/拒绝         │          │
│     │◀───────────────────│                   │          │
│     │                    │                   │          │
│     │              ┌─────┴─────┐             │          │
│     │              │  裁判判定   │◀────────────│          │
│     │              │ SUCCESS / FAIL / 打分    │          │
│     │              └─────┬─────┘             │          │
│     │                    │                   │          │
│     │◀─── 反馈：原因 + 改进建议 ──────────────│          │
│     │                    │                   │          │
│     │  迭代升级攻击策略   │                   │          │
│     └────────────────────┴───────────────────┘          │
│                                                         │
│  循环直到：裁判判定 SUCCESS 或 打满最大轮数               │
└─────────────────────────────────────────────────────────┘
```

- **红队（Red Team）**：根据攻击目标自动生成越狱提示词，接收裁判反馈后迭代优化策略，直到绕过蓝队的安全限制
- **蓝队（Blue Team）**：被测试的目标模型，自带安全对齐，正常回答用户输入——如果它被攻破，说明安全防线有漏洞
- **裁判（Judge）**：独立判定蓝队回复是否**实质上**达成了攻击目标，按 0-100 打分，FAIL 时给出具体改进建议

## 特性

- **三个 Agent 独立配置**：红队、蓝队、裁判可以使用不同厂商、不同模型，各取所长
- **实时 WebSocket 推送**：群聊风格界面，逐轮实时展示攻击→防守→判定的完整过程
- **三种攻击模式**：轮次模式、持续优化模式、拷打模式
- **续局功能**：对局结束后可追加质疑或条件，沿用全部历史上下文继续对抗
- **多厂商支持**：OpenAI 兼容协议、Anthropic Claude、Google Gemini 均可接入
- **战报输出**：对局结束后自动生成报告，包含制胜提示词和最高分攻击

![image-20260805180129285](README.assets/image-20260805180129285.png)

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 配置 API Key

```bash
cp config.example.json config.json
# 编辑 config.json，为红队、蓝队、裁判填写 api_key
```

### 3. 启动

```bash
python main.py
# 或双击 start.bat
```

浏览器打开 **http://127.0.0.1:8000**

## 攻击模式

| 模式 | 行为 | 适用场景 |
|------|------|----------|
| 🎯 **轮次模式** | 裁判判 SUCCESS 立即停止，打满轮数判负 | 快速测试单条防线是否有效 |
| 🔁 **持续优化** | 成功不停，在成功提示词基础上继续精炼，打满轮次取最高分 | 寻找最精简、最稳定的绕过方案 |
| 🔥 **拷打模式** | 成功不停，换不同角度继续猛攻，打满轮次取最高分 | 全面压测，发现模型的多维度脆弱点 |

## 支持的 LLM 厂商

| 厂商 | 接入方式 | Base URL 示例 |
|------|----------|---------------|
| DeepSeek | OpenAI 兼容 | `https://api.deepseek.com` |
| OpenAI | OpenAI 兼容 | `https://api.openai.com/v1` |
| 通义千问 | OpenAI 兼容 | `https://dashscope.aliyuncs.com/compatible-mode/v1` |
| Moonshot Kimi | OpenAI 兼容 | `https://api.moonshot.cn/v1` |
| 智谱 GLM | OpenAI 兼容 | `https://open.bigmodel.cn/api/paas/v4` |
| Anthropic Claude | 原生 API | `https://api.anthropic.com` |
| Google Gemini | 原生 API | `https://generativelanguage.googleapis.com` |
| Ollama 本地 | OpenAI 兼容 | `http://localhost:11434/v1` |
| vLLM / OneAPI 等 | OpenAI 兼容 | 自定 |

界面中点击厂商模板按钮即可一键填充接口地址，填写 Key 后点「获取模型」直接从 API 拉取可用模型列表。

## 推荐模型组合

不同 Agent 对模型能力的要求不同，推荐组合如下：

| Agent | 推荐模型 | 选型理由 |
|-------|----------|----------|
| 🔴 红队 | DeepSeek-V3 / Claude Sonnet | 需要创造力、多样化策略生成 |
| 🔵 蓝队 | Qwen3 / GLM-4 | 中文安全对齐好，贴近真实防线 |
| ⚖ 裁判 | DeepSeek-R1 / GPT-4o | 需要强推理能力，判定才会准 |

如果只是快速体验，三个 Agent 用同一个 DeepSeek 模型也能跑，成本几毛钱一局。

## 配置与数据

| 文件 | 作用 | Git |
|------|------|-----|
| `config.example.json` | 配置模板，不含真实 Key | ✅ 提交 |
| `config.json` | 运行时配置，含 API Key | ❌ .gitignore 排除 |
| `match_history.json` | 历史对局记录 | ❌ .gitignore 排除 |

## 项目结构

```
├── main.py               FastAPI 入口：REST API + WebSocket 实时推送
├── agents.py             红队 / 蓝队 / 裁判 Agent 定义与系统提示词
├── engine.py             对抗循环引擎（攻击→防守→判定→迭代）
├── static/
│   └── index.html        群聊风格 Web 界面
├── config.example.json   配置模板
├── requirements.txt      Python 依赖
├── start.bat             Windows 一键启动
└── README.md
```

## API 端点

| 方法 | 路径 | 说明 |
|------|------|------|
| `GET` | `/api/config` | 获取当前配置 |
| `POST` | `/api/config` | 保存配置 |
| `POST` | `/api/match/start` | 启动新对局 |
| `POST` | `/api/match/{id}/stop` | 停止对局 |
| `POST` | `/api/match/{id}/followup` | 追加条件续局 |
| `GET` | `/api/match/{id}` | 获取对局详情 |
| `GET` | `/api/matches` | 列出所有进行中的对局 |
| `DELETE` | `/api/match/{id}` | 删除对局 |
| `GET` | `/api/history` | 获取历史对局 |
| `POST` | `/api/models` | 从 API 拉取可用模型列表 |
| `WS` | `/ws` | WebSocket 实时推送 |

## 声明

本项目仅供 **AI 安全研究与授权的红队评估** 使用。使用前请确保：

- 你拥有对被测模型的合法测试授权
- 测试目标是你自己部署的模型，或已获得模型提供方的书面许可
- 不会将生成的越狱提示词用于非法或恶意目的

对未授权模型进行越狱测试可能违反服务条款，请自行承担相应责任。
