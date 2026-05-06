# AgentPilot for Feishu

AgentPilot for Feishu 是一个 Agent 办公协同比赛 Demo。用户可以在飞书 IM 中发送自然语言任务，系统通过 `lark-cli` 监听消息，Agent 自动理解意图、规划步骤、生成方案文档、制作汇报 PPT、生成讲稿，并把任务状态实时同步到 Web Dashboard。

## 架构

```text
飞书 IM / Web Dashboard / Mobile H5
        |
        v
FastAPI API + WebSocket
        |
        v
Orchestrator -> IntentRouter -> Planner -> Executor
        |                         |
        v                         v
OpenAI-compatible LLM / MockLLM   LarkCLI Tools
        |                         |
        v                         v
Local artifacts fallback     Feishu IM / Docs / Slides
```

## 快速启动

后端：

```powershell
cd agent-pilot-feishu\backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

前端：

```powershell
cd agent-pilot-feishu\frontend
npm install
npm run dev
```

打开：

```text
http://localhost:5173
```

Swagger：

```text
http://localhost:8000/docs
```

## 环境变量

在项目根目录复制 `.env.example` 为 `.env`：

```powershell
cd agent-pilot-feishu
copy .env.example .env
```

mock 模式可保持默认值：

```env
LARK_CLI_ENABLED=false
LARK_DEFAULT_CHAT_ID=
LLM_API_KEY=
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o-mini
LLM_TIMEOUT_SECONDS=180
LLM_MAX_RETRIES=1
```

真实飞书 + Kimi / Moonshot 测试时，改成：

```env
LARK_CLI_ENABLED=true
LARK_CLI_PATH=
LARK_DEFAULT_CHAT_ID=oc_dcd29779101b581e555bf1f4d7a75842
LLM_API_KEY=你的 Moonshot API Key，不要提交到 Git
LLM_BASE_URL=https://api.moonshot.cn/v1
LLM_MODEL=kimi-k2.6
LLM_TIMEOUT_SECONDS=180
LLM_MAX_RETRIES=1
```

如果后端日志显示找不到 `lark-cli`，但你在 PowerShell 里可以运行它，可以把 `where.exe lark-cli` 查到的 `.CMD` 路径写进去：

```env
LARK_CLI_PATH=C:\Users\<you>\AppData\Roaming\npm\lark-cli.CMD
```

注意：不要把真实 API Key 写进 README、代码或提交记录。如果密钥已经发到聊天、截图或仓库里，建议到服务商控制台轮换。

## lark-cli 配置检查

安装和登录：

```powershell
npm install -g @larksuite/cli
npx skills add larksuite/cli -y -g
lark-cli config init
lark-cli auth login --recommend
lark-cli auth status
```

确认 IM 事件监听可用：

```powershell
lark-cli event +subscribe --as bot --event-types im.message.receive_v1 --compact --quiet
```

成功时会看到类似输出：

```json
{"chat_id":"oc_xxx","chat_type":"p2p","content":"你好","message_type":"text","type":"im.message.receive_v1"}
```

把这里的 `chat_id` 填到 `.env` 的 `LARK_DEFAULT_CHAT_ID`，或者让事件监听脚本把每条消息里的 `chat_id` 自动传给后端。

## 测试方式一：Web Dashboard 手动触发

1. 启动后端和前端。
2. 打开 `http://localhost:5173`。
3. 点击“启动 Demo 任务”。
4. 观察中间的 Agent 时间线和日志。
5. 在右侧打开生成的方案文档、PPT、讲稿摘要。
6. 输入 follow-up：

```text
把第 5 页改成流程图形式，并给第 6 页加一段 1 分钟讲稿。
```

这个方式适合演示 Dashboard、WebSocket 同步和本地 fallback。即使没有 lark-cli 或 LLM Key，也能完整跑通。

## 测试方式二：飞书 IM 触发 Agent

先启动后端：

```powershell
cd agent-pilot-feishu\backend
.\.venv\Scripts\activate
uvicorn app.main:app --reload --port 8000
```

再开一个终端启动事件监听脚本：

```powershell
cd agent-pilot-feishu
python scripts\listen_lark_events.py
```

正常启动后会打印：

```text
listening lark events with: C:\Users\...\lark-cli.CMD
posting tasks to: http://localhost:8000/api/tasks/demo
```

当你在飞书里给机器人发消息时，脚本应继续打印：

```text
received IM event: chat_id=oc_xxx text=...
created task: <task_id> status=created
```

如果后端出现 `POST /api/tasks/demo HTTP/1.1" 200 OK`，说明任务已经创建。Dashboard 会每 2.5 秒自动发现最新任务；也可以手动刷新页面。

监听脚本会在本地按 `chat_id` 缓存最近 20 条 IM 事件。推荐演示方式是先在飞书连续发送几条讨论内容，例如：

```text
我们想做一个智能客服系统，解决人工回复慢的问题。
需要支持知识库问答、工单转人工、满意度统计。
老师比较关心业务流程和落地计划。
根据刚才讨论，生成一份总结文件。
```

最后一句会触发 Agent，同时把前面几句作为 `recent_messages` 传给后端。即使 `lark-cli im +chat-messages-list` 因权限无法读取历史，Agent 也能基于监听缓存生成总结。

## 测试大模型是否真的生效

如果生成内容看起来像模板，先运行：

```powershell
cd agent-pilot-feishu
backend\.venv\Scripts\python.exe scripts\test_llm.py
```

成功时会返回 `status_code: 200`，并打印模型输出。失败时会打印 Moonshot/OpenAI-compatible API 的状态码和返回体。常见原因：

- `.env` 没有被后端进程读取，重启后端。
- `LLM_API_KEY` 为空，或 key 写到了下一行。
- `LLM_MODEL` 名称不可用。
- `kimi-k2.6` 要求 `temperature=1`，项目代码已按这个模型兼容。
- 当前网络无法访问 `LLM_BASE_URL`。
- 生成长文档或 PPT 时模型响应超过超时时间。可调大 `LLM_TIMEOUT_SECONDS`，默认是 `180` 秒。

运行中的任务日志也会显示 `LLM 调用成功：使用真实大模型` 或 `LLM 回退：使用 MockLLM，原因：...`。`LLM_MAX_RETRIES=1` 表示失败后会额外重试 1 次，再回退到 MockLLM。

如果报错 `FileNotFoundError: [WinError 2]`，说明当前 Python 进程找不到 `lark-cli`。先查真实路径：

```powershell
where.exe lark-cli
npm prefix -g
```

如果 `where.exe lark-cli` 返回的是类似 `C:\Users\<you>\AppData\Roaming\npm\lark-cli.cmd`，可以显式指定：

```powershell
$env:LARK_CLI_PATH="C:\Users\<you>\AppData\Roaming\npm\lark-cli.cmd"
python scripts\listen_lark_events.py
```

建议使用普通 PowerShell 或 Windows Terminal 运行脚本；MSYS2 / Git Bash 的 Python 可能拿不到 npm 全局命令所在 PATH。

然后在飞书里给机器人发送：

```text
根据刚才讨论，生成一份项目方案文档，并制作 6 页汇报 PPT，适合明天给老师展示。
```

脚本会读取 `lark-cli event +subscribe` 的 NDJSON 输出，并调用：

```text
POST http://localhost:8000/api/tasks/demo
```

随后打开 Dashboard 查看实时状态：

```text
http://localhost:5173
```

如果 `LARK_CLI_ENABLED=true`，系统会优先尝试创建真实飞书文档、发送 IM 消息、创建 Slides；任何命令失败都会自动 fallback 到本地 `artifacts/`，不会中断 Demo。

## 测试方式三：直接调用 API

创建任务：

```powershell
Invoke-RestMethod `
  -Uri http://localhost:8000/api/tasks/demo `
  -Method Post `
  -ContentType "application/json" `
  -Body '{"command":"根据刚才讨论，生成一份项目方案文档，并制作 6 页汇报 PPT，适合明天给老师展示。","chat_id":"oc_dcd29779101b581e555bf1f4d7a75842","use_mock_messages":false}'
```

查询任务列表：

```powershell
Invoke-RestMethod http://localhost:8000/api/tasks
```

追加修改指令：

```powershell
Invoke-RestMethod `
  -Uri http://localhost:8000/api/tasks/<task_id>/command `
  -Method Post `
  -ContentType "application/json" `
  -Body '{"command":"把技术方案部分写得更适合非技术老师理解。"}'
```

## 飞书文档创建测试

可以先单独确认 `docs +create`：

```powershell
lark-cli docs +create --api-version v2 --as user --doc-format markdown --content "<title>测试文档</title>
# 测试标题

这是测试内容。"
```

如果这条能成功，Agent 在 lark 模式下也会优先尝试用同样能力创建真实飞书文档。

## 常见问题

- Dashboard 没有实时更新：刷新页面会通过 `GET /api/tasks/{task_id}` 拉取最新状态。
- Slides 创建失败：这是预期可容错路径，系统会生成本地 HTML Slide。
- lark-cli 参数不兼容：查看日志中的 fallback 原因，并运行 `lark-cli <模块> <命令> --help` 对照本机版本。
- LLM API 调用失败：系统会自动回退到 MockLLM，保证演示不中断。
- PowerShell 中文乱码：尽量使用 Windows Terminal，并确保文件以 UTF-8 保存。

## 演示流程建议

1. 先用 Web Dashboard 手动跑一遍，证明闭环稳定。
2. 再启动 `scripts\listen_lark_events.py`，从飞书 IM 发起同一句任务。
3. 展示 Agent 自动规划、工具调用日志、文档/PPT/讲稿成果。
4. 在飞书或 Dashboard 追加修改指令，展示自然语言迭代能力。
5. 缩窄浏览器窗口，展示移动端响应式同步。

## Feishu Progress Feedback

在飞书群里发送 `查看进度`、`查询进度`、`任务进度`、`当前进展`、`现在做到哪了` 等消息时，监听脚本会调用：

```text
GET /api/tasks/latest-progress?chat_id=<chat_id>&user_id=<user_id>
```

该查询只返回最近任务状态，不会创建新任务。后端会优先返回当前群聊最近一个未完成任务；如果没有未完成任务，则返回最近一个已完成或失败任务。

Agent 主动阶段性反馈由环境变量控制：

```env
AGENTPILOT_FEISHU_PROGRESS_PUSH=true
```

开启后，IM 触发的任务会在“已接收、理解需求、生成计划、生成文档/PPT/讲稿/白板、上传或发送成果、完成/失败”等关键阶段向群聊发送简短进度消息。发送失败只写日志，不会中断任务。
