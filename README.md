# 🧠 AutoAnswer 智答助手 — AI 智能屏幕答题工具

![Python](https://img.shields.io/badge/Python-3.10%2B-blue?logo=python&logoColor=white)
![RapidOCR](https://img.shields.io/badge/OCR-RapidOCR-orange?logo=opencv&logoColor=white)
![AI](https://img.shields.io/badge/AI-DeepSeek%20%2F%20ChatGPT-green?logo=openai&logoColor=white)
![PyQt5](https://img.shields.io/badge/GUI-PyQt5-purple?logo=qt&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-yellow)

> **AutoAnswer — AI-Powered Screen OCR Quiz Solver**
>
> **智答助手 — 基于 AI 的屏幕 OCR 智能答题工具**

一款基于 AI 的桌面辅助答题工具。框选屏幕区域，程序截图、识别题目文字、解析选项，调用大模型推理出答案，结果显示在半透明悬浮窗上。支持单选题、多选题、判断题、填空题以及没有选项的主观题/开放题；选项没有 A/B/C/D 标签时会按版面顺序拆开，并用“第一个选项/第二个选项”这种中文序号表述；还支持“案例背景 + AI 协作对话 + 初步观点”三栏页面：非最后一轮给出当前分析、缺失数据、可追问的思考问题和提问模板，最后一轮才给最终判断；可维护本地题库，命中即返回，未命中时默认用 **ChatGPT网页** 作答。用户也可以自行选择启用 **DeepSeek网页备选** 或只用 **DeepSeek网页**。网页模式会把普通题的当前截图上传一次，并在本次运行中复用同一个对话；同一道题被 OCR 多次识别到不会重复上传，新题会继续上传到同一个对话。案例模式使用 OCR 文本。OCR 引擎采用 RapidOCR，体积小，无需安装庞大的深度学习框架，开箱即用。支持全局快捷键一键框选、暂停、手动触发识别，操作顺滑不打断工作流。适用于允许使用辅助工具的练习、模拟测验、案例复盘等场景。

> **当前默认是直接截图模式（`DIRECT_SCREENSHOT_MODE=True`）**：按鼠标侧键只截取绑定窗口的原图并提交给 ChatGPT，**不运行 OCR、不去水印、不做题目身份/图像去重**。`Ctrl+F2` 连续扫描和 `Ctrl+Alt+C` 案例模式在该模式下停用。要恢复旧的 OCR/去重/连续扫描行为，把 `config.py` 的 `DIRECT_SCREENSHOT_MODE` 改为 `False`。

> **使用边界**：本项目不会操作、点击、填写或提交被识别的题目页面。网页模式只会在单独启动的 Microsoft Edge 调试窗口中操作对应的 AI 对话页：默认普通题把当前题目窗口截图上传给 ChatGPT；只有用户自行启用 DeepSeek 备选/DeepSeek 模式时才会使用 DeepSeek 网页。案例模式使用 OCR 文本。它不会对题目页面做任何自动点击或提交。截图可能包含页面上的其他信息，请只在允许的场景使用。不得用于违反考试、竞赛或平台规则的实时答题。请先确认目标场景允许使用此类辅助工具。

---

## 🤖 给 AI Agent 的部署入口

如果由 AI Agent 负责部署，请先阅读 **[AGENTS.md](AGENTS.md)**，其中包含环境要求、安装、网页登录、离线验证、启动和合规边界。

最短流程：

```powershell
git clone https://github.com/zhuchengji1/AutoAnswer_ai.git
cd AutoAnswer_ai
.\setup.bat
# 不需要任何 API Key；默认只打开 ChatGPT 调试窗口并登录。DeepSeek 备选由用户自行选择启用
.\.venv\Scripts\python.exe verify_install.py
.\start.bat
```

项目要求 **Windows 10/11 + Python 3.10+**。`setup.bat` 会在项目目录创建 `.venv`，不会把依赖装进全局 Python。

---

## 📖 目录

- [给 AI Agent 的部署入口](#-给-ai-agent-的部署入口)
- [项目简介](#-项目简介)
- [功能特性](#-功能特性)
- [系统架构](#-系统架构)
- [快速开始](#-快速开始)
- [配置说明](#-配置说明)
- [快捷键](#-快捷键)
- [项目结构](#-项目结构)
- [性能指标](#-性能指标)
- [常见问题](#-常见问题)
- [开发计划](#-开发计划)
- [许可证](#-许可证)

---

## 🔍 项目简介

**AutoAnswer 智答助手** 是一款结合实时屏幕捕获、光学字符识别（OCR）和大语言模型（LLM）推理的桌面智能答题工具。

它在后台静默运行，持续监控用户指定的屏幕区域。当检测到新题目时，自动提取文字、解析题干与选项、查询 AI 模型，并在悬浮窗中展示答案——全程仅需数秒。

### 使用平台
- Windows 10 / 11
- 目前以源码方式运行，不提供预编译 exe

### 适用场景

- 📚 线上知识竞赛与答题活动
- 🏛️ 时政学习与模拟测验
- 📝 限时考试练习与自我评估
- 🎮 趣味问答与互动竞猜

---

## ✨ 功能特性

### 🔤 智能 OCR 识别
- 基于 **RapidOCR**（ONNX Runtime 推理后端），轻量高效，无需安装 PaddlePaddle 框架
- 自动检测并结构化解析题干与 A/B/C/D 选项；没有选项的题目按主观题/开放题处理
- 支持多种选项格式：`A.` / `A、` / `A)` / `A：` / `①` 等
- **无字母选项**：像网页单选框那样只显示四行选项、没有 A/B/C/D 的题目，会按版面从上到下拆开；答案和解析用“第一个选项/第二个选项”这种中文序号表述，不再显示 ABCD；答案区还会显示所选选项的文字方便对照
- 带题号的主观题（如“1. 请简述……”）不会被误当成选项
- **默认单题模式**：每次只识别一道题，不自动拆题；如需一屏多题，可在 `config.py` 将 `SINGLE_QUESTION_MODE` 设为 `False`
- 基于置信度过滤低质量识别结果，减少误判
- **灰色水印预处理**：浅色页面检测到较多灰色文字时，OCR 前自动把低饱和浅灰像素擦白；默认用 Otsu 自动估算阈值，能处理深浅不一的灰色水印，同时保留黑色正文和彩色文字；清理后若识别无效会自动回退原图
- **网页单选题适配**：自动清理单选框圆圈在 OCR 中产生的 `（`、`）`、`Q`、`O` 等前缀，避免选项丢失或合并（例如 `QD.` 恢复为 `D.`）；支持清理在线笔试框架文字（`第X套`、`第X/Y题`、`单选·5分`、提交按钮、题型参考、顶部用户名等）
- **非题目页保护**：首页导航、答题卡、题库/考试列表等页面即使有可点击文字，也会因为没有题目线索而被跳过，避免把导航误当题目乱选
- **题号锚点**：在过滤页面 UI 之前，从原始 OCR 中识别 `第X/Y题`、`第X题`、`第X套`、`题号：X` 或行首编号，结合套号生成如 `set1|q3` 的锚点；水印里的用户名/学号数字不会当成题号。锚点用于日志和辅助定位；本次运行判断“是否同一道题”使用 OCR 正文+选项，而不是只看题号
- **漏行兜底**：水印遮挡导致选项少于 4 个时，自动将清理后的画面先放大 1.5 倍重跑 OCR；仍不足时再放大 2.0 倍，始终保留更完整的选项
- 完整支持中文、中英混排等复杂文本版式

### 🤖 AI 智能推理
- **默认只用 ChatGPT 网页**：`chatgpt_web_only` 是默认模式，不启动 DeepSeek 窗口，也不自动回退。DeepSeek 备选需要用户自行在 `.env` 中选择 `chatgpt_web_first`（ChatGPT 主选 + DeepSeek 网页备选）或 `deepseek`（只用 DeepSeek 网页）。不再调用 DeepSeek API，也不需要任何 API Key。
- **DeepSeek 备选由用户选择**：`chatgpt_web_first` 下，ChatGPT 未连接、未登录、遇到 Cloudflare/人机验证、页面异常、发送失败或等待超时时，才改用同一个调试 Edge 中独立窗口里的 **DeepSeek网页**；默认模式下 ChatGPT 失败就直接提示失败，不启动 DeepSeek。
- **本次运行一次对话**：默认每次启动后首次使用 ChatGPT 时新建一个对话，并把对话名称设为当时的 `YYYY-MM-DD HH:MM:SS`，本次运行中该网页的所有题目都复用这一个对话（包括不同的新题）。如果指定了本次任务的 ChatGPT 对话 URL，则优先打开并复用它；否则按配置新建/继续当前对话。ChatGPT 和 DeepSeek 是两个不同网站，因此各自使用自己的对话；程序不会在每题之间反复新建对话。
- **每题只上传一次**：ChatGPT / DeepSeek 网页都按“每题只请求一次、普通题只上传一次当前截图”执行。程序会拿 OCR 识别出的题目正文+选项作为本次运行的题目身份：同一道题即使被多次截图/OCR，也不会再次上传；OCR 确认是新题时才上传，并仍发到同一个对话里。题号相同但 OCR 内容已经变化，也会当作新题处理。
- **调试 Edge**：启动时如果没有调试端口，会自动启动独立的 Microsoft Edge（可用 `CHATGPT_WEB_AUTO_LAUNCH_EDGE` 关闭）。默认只准备 ChatGPT 窗口；只有用户选择启用 DeepSeek 时才另开 DeepSeek 独立窗口。首次登录状态由独立用户目录长期保存。窗口可以放在其他窗口后面，但不要最小化，也不要在窗口内切走聊天标签页。
- 支持 **主观题作答**：无选项题目会分点给出要点，默认提示控制在 300 字以内；长答案自动换行并保持在屏幕内。字数上限可在 `ai_solver.py` 的 `SUBJECTIVE_MAX_CHARS` 调整
- **解析分点**：解析会用编号分点说明依据（最多 3 点），不再只给一行短句
- **先解析后答案**：客观题改为先写计算/理由，再在最后输出最终答案；模型先给答案时也不会与后续解析互相矛盾
- **一题一次，不再四次采样**：`SAME_QUESTION_MAX_SAMPLES` 默认已改为 `1`；网页 AI 即使该值被调大，也会在首个网页答案返回后立即固定，避免重复上传截图。原先的多次采样聚合代码仅作为本地/显式扩展保留。
- **答案带内容**：悬浮窗绿色答案区会同时显示选项字母和选项文字；无字母选项会用“第一个选项/第二个选项”表述
- **悬浮窗加宽**：普通题目内容区宽度从 620/800 调整为 900/1180，方便完整显示较长选项；案例页也同步加宽
- **数值与约束核对**：题目含退款、补贴、成本、容量、依赖、互斥或组合选项时，提示词会要求先列硬约束、逐步计算、逐项排错；程序还会对“B依赖A”这类依赖关系做选项预检，提前排除缺少前置项的不可交付组合
- **题型判断**：根据题干和选项区分单选题、多选题、判断题、填空题和主观题；不会因为选项里出现“是否”就误判成判断题；也不会因为“最多选两项”中出现“多选”二字就误判成多选题
- 可选 **多题模式**：将 `SINGLE_QUESTION_MODE` 设为 `False` 后，同一画面拆分出的题目分别作答，按“第1题/第2题”列出；相同题目会缓存，重复扫描不重复调用 AI
- 可在 `config.py` 的 `LOCAL_KNOWLEDGE` 中维护 **本地题库**，命中即返回，无需调用 AI
- 多级应答策略：本地知识库 → ChatGPT网页（默认）；用户启用后才加入 DeepSeek网页备选
- 自动重试机制（最多 3 次），含指数退避策略；主选网页失败后会短暂冷却，避免每次重复等待和重复发送

### 🧩 案例分析与 AI 协作
- 适配“左侧题目 / 中间 AI 协作区 / 右侧初步观点”的三栏页面（牛客 AI 能力考核这类任务）
- 按下 `Ctrl+Alt+C` 后识别整页三栏文字，并从页面识别“第X轮/共Y轮”
- 会从左侧“你需要回答”中提取最终任务，显示在悬浮窗顶部；后面的当前分析、数据请求、思考问题、提问模板和最终判断都必须围绕这个最终任务
- 五步提问架构会自动按轮次切换（同时适配流程诊断类和策略/方案类案例）：
  - 第1轮：对齐目标与数据口径
  - 第2轮：拆解关键对象与边界
  - 第3轮：比较方案与竞争解释
  - 第4轮：反证、取舍与验证
  - 第5轮：收敛成稿
- 非最后一轮的“本轮提问模板”按四段式组织：① 目标/假设 ② 已知关键事实 ③ 要补的数据/拆分/口径 ④ 要 AI 做的反证、判断或取舍；会自然融入一段话，不会机械写成小标题
- 跨轮状态记忆：每轮会把已确认事实、假设、已定决策/边界/规则和仍缺数据写入 `case_state.json`，下一轮自动带入；回到第1轮、换最终任务或换任务时会自动清空旧记忆
- 同一轮去重：同一最终任务、同一轮次再次按 `Ctrl+Alt+C` 时直接复用该轮缓存的结果，不重复调用 AI；只有轮次变化后才重新分析
- 悬浮窗标题会显示识别到的轮次和本轮定位，例如【本轮提问模板】（第4/5轮·反证、取舍与验证）或【最终判断】（第5/5轮·收敛成稿）；如果截取范围里没有顶部轮次，会显示“（轮次未识别）”
- **非最后一轮**只做四件事，不给最终结论：
  - **【当前分析（待验证）】**：目前能确认的现象、可能假设、还不能下结论的地方
  - **【还缺的数据】**：最值得向 AI 追问的指标、拆分维度和口径
  - **【可追问的思考问题】**：不只问数据，而是追问假设、反证条件、竞争解释、证据强度和决策标准
  - **【本轮提问模板】**：可直接复制到中间 AI 协作区的具体提问，把关键数据请求和思考型追问串起来
- **最后一轮**（例如第5/5轮）才输出 **【最终判断】**，优先逐项回答最终任务里的小问；流程分析类按“结论/核心问题 → 关键证据 → 方向判断 → 优先动作 → 风险与待验证 → 对初步观点的修正”组织；策略/方案类会要求给出明确结论与条件、开放/执行范围、人群/场景/功能限制、灰度路径、可执行指标与取舍依据，不能只复述数据
- 最后一轮还会把生成的备忘录交给模型二次复核：对照最终任务检查是否漏掉人群分层、场景边界、功能限制、灰度路径、可执行指标或取舍依据；有缺项会直接重写补全（`CASE_FINAL_REVIEW=True` 时生效）
- 悬浮窗底部提供复制按钮：非最后一轮是“复制提问模板”“复制分析/追问”，最后一轮是“复制最终判断”；不会自动填写或点击题目页面（网页模式只会操作单独启动的调试浏览器）
- 案例模式期间会暂停普通连续扫描；离开案例页后自动恢复，也可以用 `Ctrl+F2` 手动恢复。普通连续扫描会自动跳过案例页，避免把整页案例误当成一道主观题；普通题目仍用 `Ctrl+F3` 识别

### 🖥️ 无感桌面体验
- **半透明悬浮窗**（置顶显示、圆角设计），展示答案不遮挡工作界面
- **可视化区域选择器**，拖拽框选任意屏幕区域作为监控目标
- **浏览器窗口适配**：绑定 Edge/Chrome 等 Chromium 窗口时只截取网页正文，不包含标签栏/地址栏
- **悬浮窗不参与截屏**（Windows 10 2004+），避免 OCR 读到悬浮窗自己的文字
- **答案与解析常驻**：识别出的答案和解析会一直保留，直到下一题或退出程序；状态提示显示在底部状态栏，不会覆盖解析
- **全局快捷键** 控制，无需切换窗口
- 线程安全架构：UI 线程与捕获线程通过 Qt 信号完全解耦
- 内容去重：题目文字与上一次基本相同（忽略空格、标点，相似度默认 ≥ 0.90）时自动跳过；本次运行内相同 OCR 题目身份也会复用答案，不重新上传/调用 AI

### ⚡ 性能优化
- 启动时模型预热，消除首次推理延迟
- 轻量 ONNX 推理，CPU 占用与内存消耗极低
- 可配置扫描间隔，灵活平衡响应速度与资源占用
- 精简 Prompt 设计（客观题 `max_tokens=450`，主观题 `max_tokens=1000`，`temperature=0.0`）；网页模式每题固定一次请求

---

## 🏗️ 系统架构

```mermaid
graph TB
    subgraph 主线程 - UI
        HK[HotkeyHandler<br/>全局热键]
        OV[AnswerOverlay<br/>悬浮窗]
        RS[RegionSelector<br/>区域选择]
        APP[AutoAnswerApp]
    end

    subgraph 捕获线程 - 后台
        CT[CaptureThread]
        MSS[mss<br/>屏幕截图]
        OCR[OCREngine<br/>RapidOCR]
        AI[DeepSeekSolver<br/>本地库 + 主备路由]
    end

    HK -- Qt信号 --> APP
    APP -- Qt信号 --> OV
    APP -- 启动 --> RS
    APP -- 管理 --> CT
    MSS -- 图像 --> OCR
    OCR -- 题目数据 --> AI
    AI -- 答案 --> APP

    style HK fill:#4a9eff,stroke:#fff,color:#fff
    style OV fill:#00c853,stroke:#fff,color:#fff
    style RS fill:#ff9800,stroke:#fff,color:#fff
    style APP fill:#7c4dff,stroke:#fff,color:#fff
    style CT fill:#455a64,stroke:#fff,color:#fff
    style MSS fill:#78909c,stroke:#fff,color:#fff
    style OCR fill:#ef6c00,stroke:#fff,color:#fff
    style AI fill:#2e7d32,stroke:#fff,color:#fff
```

**数据流：**
1. `mss` 对用户指定的屏幕区域进行截图
2. `OCREngine`（RapidOCR）提取文字并解析为结构化题目数据
3. `DeepSeekSolver` 优先查询本地知识库，未命中则按 `AI_PROVIDER_MODE` 调用 ChatGPT网页（默认）；只有用户显式启用时才会使用 DeepSeek网页备选/DeepSeek模式
4. 结果通过 Qt 信号传递至 `AnswerOverlay` 悬浮窗展示


---

## 🚀 快速开始

### 环境要求

- Python 3.10 及以上（本项目在 Python 3.14 上验证）
- Windows 10 / 11（主要适配平台；Linux / macOS 需针对 `keyboard` 和 `mss` 做适配调整）

### 安装依赖

```powershell
# 克隆仓库
git clone https://github.com/zhuchengji1/AutoAnswer_ai.git
cd AutoAnswer_ai

# 创建 .venv、安装依赖、生成 .env 模板
.\setup.bat
```

不想用批处理时也可以手动执行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env
```


### 登录网页（无需 API Key）

本版本**不再调用 DeepSeek API，也不需要任何 API Key**。`.env` 中的 `DEEPSEEK_API_KEY` 已不再读取，可以删除。

默认只用 ChatGPT 网页。直接运行 `start.bat`，程序会准备一个独立的 Microsoft Edge 调试窗口（独立用户目录，端口 `127.0.0.1:9222`）：

- **ChatGPT 窗口**：登录 https://chatgpt.com/

DeepSeek 网页**默认不启动、不使用**。如果用户自行选择启用 DeepSeek 备选（启动时按 `Y`，或把 `.env` 设为 `AI_PROVIDER_MODE=chatgpt_web_first`）或只用 DeepSeek（`deepseek`），程序才会另开一个 **DeepSeek 窗口**，届时需要在该窗口登录一次 https://chat.deepseek.com/。

### 起始对话：时间命名的新对话（默认）

默认情况下，程序每次启动后首次使用 ChatGPT 时新建一个对话，并把这个对话的名称设为当时的 `YYYY-MM-DD HH:MM:SS`。本次运行中所有截图都固定提交到这个对话；程序退出后，下次启动会再新建一个时间命名的新对话。

### 可选：固定复用某个已有 ChatGPT 对话

如果某次希望复用已有对话，而不是新建时间命名的对话，可以在 `.env` 中填写该对话 URL：

```dotenv
CHATGPT_WEB_CONVERSATION_URL=https://chatgpt.com/c/你的对话ID
```

- 首次使用 ChatGPT 时程序会打开这个对话，本次运行的所有题目都固定提交到这里，不会新建对话。
- 如果打不开这个对话（链接失效/无法加载等），程序会新建一个对话，并把对话名称改成当前具体时间（`YYYY-MM-DD HH:MM:SS`）；同一次运行的所有截图仍然都走这个新对话。
- 留空时不指定对话，按 `CHATGPT_WEB_NEW_CHAT` 的规则处理（默认首次新建一个对话）。

登录状态会长期保存在 `%LOCALAPPDATA%\AutoAnswer_ai\chatgpt-browser-profile`，以后不需要重复登录。如果出现 Cloudflare、验证码或其他验证，请先在对应调试窗口里手动完成，程序不会绕过验证。

调试窗口保持当前活动标签页打开即可放在其他窗口后面，但**不要最小化**、不要在窗口里切换到其他标签页；程序不会对题目页面做任何点击或提交。也可以先手动运行 `start_chatgpt_browser.bat` 只打开 ChatGPT 调试窗口。若不想自动启动 Edge，可设置 `CHATGPT_WEB_AUTO_LAUNCH_EDGE=false`。

> 如果 `.env` 保持默认的 `chatgpt_web_only`，运行 `start.bat` 时控制台会询问：
>
> `Enable DeepSeek web backup for this run? [Y=yes / N=ChatGPT only; default N after 10s]`
>
> 按 `Y` 才启用，`N` 或 10 秒不操作都默认只用 ChatGPT；这个选择只影响本次启动。若直接把 `.env` 改成 `chatgpt_web_first` 或 `deepseek`，启动时不再询问。批处理提示使用英文是为了避免 Windows 命令行的中文编码解析问题。

### AI 网页模式与配置（DeepSeek 备选默认关闭）

`.env` 默认使用 `AI_PROVIDER_MODE=chatgpt_web_only`：

```dotenv
AI_PROVIDER_MODE=chatgpt_web_only
# 下面均为可选，默认值如下
CHATGPT_WEB_CDP_URL=http://127.0.0.1:9222
CHATGPT_WEB_TIMEOUT=120
CHATGPT_WEB_RETRY_COOLDOWN=60
CHATGPT_WEB_NEW_CHAT=true
CHATGPT_WEB_AUTO_LAUNCH_EDGE=true
# 可选：本次任务固定复用的 ChatGPT 对话 URL；留空时按 CHATGPT_WEB_NEW_CHAT 处理
# CHATGPT_WEB_CONVERSATION_URL=https://chatgpt.com/c/你的对话ID
# 只有用户自行启用 DeepSeek 备选/DeepSeek 模式时才会用到：
# DEEPSEEK_WEB_CHAT_URL=https://chat.deepseek.com/
# DEEPSEEK_WEB_TIMEOUT=120
# DEEPSEEK_WEB_NEW_CHAT=true
```

- `chatgpt_web_only`（默认）：只用 ChatGPT 网页；**不启动 DeepSeek 窗口，也不会自动回退 DeepSeek**。ChatGPT 失败时直接提示失败。
- `chatgpt_web_first`（用户自行启用，别名 `gpt_web_first`）：ChatGPT 网页主选；失败、未登录、Cloudflare/验证、页面异常、发送失败或超时时改用 DeepSeek 网页。启用后程序会打开 DeepSeek 独立窗口。
- `deepseek`：只用 DeepSeek 网页，不调用 ChatGPT；用户需自行在 DeepSeek 窗口登录。
- 别名 `chatgpt` / `gpt` / `gpt_web` / `chatgpt_web` 等价于 `chatgpt_web_only`。
- 启用方式：运行 `start.bat` 时按控制台询问选择 `Y`（只对本次启动生效）；或把 `.env` 中的 `AI_PROVIDER_MODE` 永久改为 `chatgpt_web_first`（带备选）/`deepseek`（只用 DeepSeek）后重启。也可以在启动命令前设置同名环境变量。是否需要 DeepSeek 由用户自己决定；默认 `chatgpt_web_only` 下不会自动启动 DeepSeek 窗口或回退。
- `CHATGPT_WEB_CONVERSATION_URL`：可选。填写本次任务的对话 URL 后，首次使用 ChatGPT 直接打开并固定复用这个对话，不再新建；打不开时新建对话并把名称设为当前具体时间，本次运行仍只用这个新对话。
- `CHATGPT_WEB_NEW_CHAT`：仅在未指定 `CHATGPT_WEB_CONVERSATION_URL` 时生效。`true`：每次启动后首次使用 ChatGPT 时新建对话，并把名称设为当时的 `YYYY-MM-DD HH:MM:SS`，本次运行中所有 ChatGPT 题目复用它；`false`：继续固定使用当前对话。DeepSeek 同理使用 `DEEPSEEK_WEB_NEW_CHAT`。
- 普通题：ChatGPT / DeepSeek 都只看上传的截图（不把 OCR 文本作为提示词）；案例模式使用 OCR 文本。
- **同一道题不重复上传**：每次运行中，程序用 OCR 识别出的题目正文+选项（含题型）判断题目身份；先前已上传/回答过的同一道题再次出现在截图中时直接复用答案，不再上传；OCR 确认是新题时才上传，并继续使用**同一个对话**。题号相同但内容变化也按新题处理。
- **一次运行一个对话（每个启用的网站）**：不同的新题都追加到该网站本次运行固定的对话里，不会每题新建对话。ChatGPT 和 DeepSeek 是不同的网站，各自使用自己的对话；如果用户启用了回退，某道题由 ChatGPT 失败后交给 DeepSeek，它会在 DeepSeek 的本次运行对话中，后续可继续在该对话中追加。
- 每题只请求一次；原先 DeepSeek 的 4 次采样不再用于网页 AI。`CHATGPT_WEB_RETRY_COOLDOWN` 是主选失败后跳过等待的冷却秒数（仅在启用回退时生效）。
- 普通题、案例模式都不会操作题目页面；程序只操作已启用网页的调试 Edge 窗口中的 AI 对话页。

悬浮窗来源会显示 `[ChatGPT网页]` 或 `[DeepSeek]`（后者表示 DeepSeek 网页）。截图会临时写入系统临时目录，并在一帧处理结束后删除。若调试端口 `http://127.0.0.1:9222` 没有监听，请先关闭该独立 Edge 的所有调试窗口，再重新运行 `start.bat` 或 `start_chatgpt_browser.bat`。

### 启动运行

```powershell
.\start.bat
```

也可以直接运行（在受限/沙盒终端中，`.venv\Scripts\python.exe` 可能被标记为低完整性，导致全局快捷键无效；此时请优先使用 `start.bat`）：

```powershell
.\.venv\Scripts\python.exe main.py
```

先运行一次离线检查（不联网）：

```powershell
.\.venv\Scripts\python.exe verify_install.py
```


首次启动：
1. 按 `Ctrl+F1` 框选包含题目的屏幕区域（可以包含多道带题号的题）；或者把目标窗口点到最前面，按 `Ctrl+Alt+B` 绑定该窗口（识别范围会跟随窗口移动/缩放）
2. 程序启动后默认是**直接截图的手动模式**，不会自动扫描；先打开真正的题目页，按 `Ctrl+Alt+B` 绑定该浏览器窗口，然后每题按一次**鼠标侧键（X1/X2）**，程序把当前窗口原始截图直接提交给 ChatGPT；`Ctrl+F3` 效果相同。当前默认不运行 OCR、不去水印、不做题目去重。
3. 请让测试页面所在的浏览器窗口保持在最前面、不要被终端或其他窗口挡住；网页回复时间取决于 ChatGPT / DeepSeek 在线生成速度，每题只请求一次。
4. 用鼠标按住悬浮窗可以拖动位置，松手后会自动记住

> 默认启动程序时只准备 ChatGPT 的独立 Edge 调试窗口；首次登录 ChatGPT（登录状态会保留），再回到题目窗口按 `Ctrl+Alt+B` 绑定。只有你在启动提示中按 `Y` 或在 `.env` 中选择启用 DeepSeek 备选/DeepSeek 模式时，程序才会另开 DeepSeek 窗口并需要登录。调试窗口保持打开但不必置于最前；不要在窗口内切走聊天标签页。

> 如果希望启动后立即自动扫描，可在 `config.py` 把 `AUTO_START_SCANNING` 设为 `True`；默认是 `False`。

> 默认手动触发是**鼠标侧键 X1/X2**（`MOUSE_CAPTURE_ENABLED=True`、`MOUSE_CAPTURE_BUTTONS=("x1", "x2")`）。程序运行时用全局低层鼠标钩子拦截两个侧键，所以浏览器不会收到后退/前进等默认行为，只触发一次普通识别；退出程序后侧键恢复正常。若只想用一个侧键，可把 `MOUSE_CAPTURE_BUTTONS` 改为 `("x1",)` 或 `("x2",)`；想用中键则改为 `("middle",)`；设为 `False` 可关闭鼠标触发。

> 首页、答题卡、题库导航等页面没有题目，不会作答；程序会跳过这些页面，避免把“首页/搜公司/答题卡”误当成题目。必须进入真正的答题页。

> 自动扫描只会在绑定的目标窗口位于前台时进行；切到终端、聊天窗口或其他程序时会暂停截图，切回测试窗口后恢复。同一浏览器的其他标签页仍算同一个窗口，切换标签后插件会读取当前标签内容；离开测试标签页前建议按 `Ctrl+F2` 暂停，或者把测试页面放到独立浏览器窗口再绑定。这里的“目标窗口”是你绑定题目的浏览器；调试 Edge 窗口保持打开即可，不需要置于最前。

> 窗口模式下截取的是“窗口当前可见的内容区域”。对 Edge / Chrome 等 Chromium 浏览器，会自动只截取网页正文（不包含标签栏/地址栏）；其他窗口截取客户区。如果窗口被其他窗口完全挡住或最小化，将无法读取，请让它保持可见。悬浮窗默认不会出现在截屏结果中（Windows 10 2004+），所以即使悬浮在网页上也不会干扰识别；如果确实需要把悬浮窗也截进去，可在 `config.py` 把 `EXCLUDE_OVERLAY_FROM_CAPTURE` 设为 `False`。

> 默认是单题模式：每次只识别一道题。若一次框选里确实包含多道题，可在 `config.py` 把 `SINGLE_QUESTION_MODE` 设为 `False`；程序会按题号（如 `1.`、`第2题`）或星号 `*` 等标记自动拆分，逐题调用模型并在悬浮窗里按题列出答案。题目越多耗时越长；相同 OCR 题目会缓存，避免重复调用/重复上传。

### 案例分析与 AI 协作页

遇到“左边是案例背景，中间是 AI 协作对话，右边是初步观点”的页面（例如模拟考核中的 AI 能力题）：

1. 先点一下浏览器，按 `Ctrl+Alt+B` 绑定整个浏览器窗口（必须让三栏都在截取范围内）；
2. 在当前案例页按 `Ctrl+Alt+C`；
3. 非最后一轮时，悬浮窗顶部会显示【最终任务】，下面是【本轮提问模板】以及【当前分析（待验证）】【还缺的数据】【可追问的思考问题】，点“复制提问模板”粘贴到中间 AI 协作区；
4. 最后一轮（页面显示如第5/5轮）时，悬浮窗才显示【最终判断】，并逐项回答顶部【最终任务】中的小问；用“复制最终判断”即可；
5. 每轮 AI 回答完或页面内容变化后，再按一次 `Ctrl+Alt+C` 重新分析。普通题目的 `Ctrl+F3` / `Ctrl+F2` 行为不变。

> 案例模式会从页面上的“第4轮/共5轮”识别当前轮次。识别不到轮次时会保守地按“还没到最后一轮”处理，不会提前给最终判断；如果你看到“（轮次未识别）”，说明顶部轮次文字没有落在截取范围里，请重新用 `Ctrl+Alt+B` 绑定整个浏览器窗口。它是单次分析，不会自动往浏览器输入框里打字或提交；分析期间会暂停普通连续扫描，离开案例页后自动恢复（窗口模式依赖页面/标签标题变化；如果标题没变，可按 `Ctrl+F2` 手动恢复）。普通扫描检测到案例页文字时会自动跳过，不会把整页案例当主观题作答。

---


## ⚙️ 配置说明

所有配置项集中在 `config.py` 中：

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `AI_PROVIDER_MODE` | `"chatgpt_web_only"` | AI 模式：默认 `chatgpt_web_only` 只用 ChatGPT网页；`chatgpt_web_first` 才启用 DeepSeek网页备选；`deepseek` 只用 DeepSeek网页。别名 `chatgpt`/`gpt_web`/`chatgpt_web` 等价于只用 ChatGPT；可在 `.env` 设置 |
| `CHATGPT_WEB_CDP_URL` | `http://127.0.0.1:9222` | Edge 调试浏览器的本机 CDP 地址；端口需与自动启动/`start_chatgpt_browser.bat` 一致 |
| `CHATGPT_WEB_CHAT_URL` | `https://chatgpt.com/` | ChatGPT对话页地址，一般无需修改 |
| `CHATGPT_WEB_TIMEOUT` | `120` | 单次等待 ChatGPT 网页回复的最长秒数；复杂问题可能需要更久 |
| `CHATGPT_WEB_RETRY_COOLDOWN` | `60` | 仅在启用 DeepSeek 备选时生效：主选网页失败后多少秒内直接使用备选 |
| `CHATGPT_WEB_CDP_TIMEOUT` | `3` | 连接调试端口的短超时（秒） |
| `CHATGPT_WEB_NEW_CHAT` | `True` | 未指定 `CHATGPT_WEB_CONVERSATION_URL` 时：每次启动后首次使用 ChatGPT 是否新建对话；新建对话的名称设为当时的 `YYYY-MM-DD HH:MM:SS`；`False` 表示继续固定使用当前对话 |
| `CHATGPT_WEB_CONVERSATION_URL` | `""` | 可选：固定复用的 ChatGPT 对话 URL；指定后不新建，打不开则新建并把名称设为当前具体时间（`YYYY-MM-DD HH:MM:SS`） |
| `CHATGPT_WEB_AUTO_LAUNCH_EDGE` | `True` | 启动程序时若调试端口未打开，是否自动启动独立的 Microsoft Edge 调试窗口；默认只准备 ChatGPT 窗口；启用 DeepSeek 备选时才另开 DeepSeek 独立窗口 |
| `DEEPSEEK_WEB_CHAT_URL` | `https://chat.deepseek.com/` | DeepSeek网页地址，一般无需修改 |
| `DEEPSEEK_WEB_TIMEOUT` | `120` | 单次等待 DeepSeek 网页回复的最长秒数 |
| `DEEPSEEK_WEB_NEW_CHAT` | `True` | 每次启动后首次使用 DeepSeek 时是否新建一个对话；本次运行所有 DeepSeek 题目复用该对话 |
| `SCAN_INTERVAL` | `1.0` | 屏幕扫描间隔（秒） |
| `DEDUPE_SIMILARITY` | `0.90` | 前后文字相似度达到该值就认为页面未变，跳过重复识别（0～1，越大越严格） |
| `SINGLE_QUESTION_MODE` | `True` | 每次只识别一道题；设为 `False` 才启用一屏多题自动拆分（仅旧 OCR 模式） |
| `DIRECT_SCREENSHOT_MODE` | `True` | 直接截图模式：侧键只传原图给 GPT，不跑 OCR、不去水印、不做题目去重；`Ctrl+F2`/案例模式停用。设为 `False` 恢复旧 OCR/去重/连续扫描 |
| `CAPTURE_REGION` | `{left, top, width, height}` | 默认捕获区域（可通过区域选择器覆盖） |
| `HOTKEY_SELECT_WINDOW` | `ctrl+alt+b` | 把当前前台窗口设为识别目标（不用 Ctrl+F4，避免误关浏览器标签页） |
| `HOTKEY_CASE` | `ctrl+alt+c` | 案例分析页：非最后一轮给分析/数据缺口/思考问题/提问模板，最后一轮才给最终判断 |
| `MOUSE_CAPTURE_ENABLED` | `True` | 是否启用鼠标手动触发；默认启用鼠标侧键 |
| `MOUSE_CAPTURE_BUTTONS` | `("x1", "x2")` | 鼠标触发按键：`x1`/`x2`（侧键）、`middle`（中键）；可填多个。程序运行时这些按键会被拦截，退出后恢复 |
| `AUTO_START_SCANNING` | `False` | 启动后是否自动开始连续扫描；默认关闭，默认用手动触发（鼠标侧键或 `Ctrl+F3`），需要连续扫描再按 `Ctrl+F2` |
| `SAME_QUESTION_MAX_SAMPLES` | `1` | 已改为每题一次；ChatGPT / DeepSeek 网页即使调大该值也会在首个网页答案后固定，不再重复上传截图。多次采样聚合代码仅保留为显式扩展 |
| `SAME_QUESTION_SAMPLE_TEMPERATURES` | `(0.0, 0.0, 0.0, 0.0)` | 旧多次采样的 temperature 配置；当前网页模式每题一次，不生效 |
| `SCAN_ONLY_WHEN_TARGET_FOREGROUND` | `True` | 绑定窗口模式下，只有目标窗口位于前台时才自动截图识别，避免扫到终端/其他窗口 |
| `OCR_WATERMARK_MODE` | `"auto"` | 灰色水印处理：`off` 关闭；`auto` 浅色页面检测到较多灰字时处理；`always` 始终处理 |
| `OCR_WATERMARK_METHOD` | `"otsu"` | 水印清理阈值：`otsu` 自动估算（推荐）；`threshold` 使用固定灰度阈值 |
| `OCR_WATERMARK_GRAY` | `210` | 固定阈值模式下，亮度高于该值的低饱和像素会被擦白；水印残留调低，题干/选项变淡调高 |
| `OCR_WATERMARK_SATURATION` | `45` | 只处理低饱和灰色像素，保留彩色文字 |
| `CASE_PANEL_RATIOS` | `(0.29, 0.70)` | 案例页三栏的宽度切分比例（左/中/右） |
| `CASE_FINAL_REVIEW` | `True` | 最后一轮是否让模型二次复核并重写最终备忘录，检查策略要点是否齐全；关闭可减少一次额外模型调用 |
| `OVERLAY_POSITION` | `"bottom-right"` | 悬浮窗初始位置：`bottom-right` / `top-right` / `bottom-left` / `top-left` / `center`，或 `{"x": 200, "y": 300}` |
| `EXCLUDE_OVERLAY_FROM_CAPTURE` | `True` | 让悬浮窗不出现在截屏中，避免 OCR 读到自己的内容（Windows 10 2004+） |

---

## ⌨️ 快捷键

| 快捷键 | 功能 |
|--------|------|
| `Ctrl + F1` | 打开区域选择器 — 拖拽框选屏幕监控区域 |
| `Ctrl + Alt + B` | 绑定当前前台窗口，之后识别范围跟随该窗口 |
| `Ctrl + F2` | 开始 / 暂停连续扫描（仅旧 OCR 模式；直接截图模式停用） |
| `Ctrl + F3` | 手动触发一次（直接截图模式 = 提交当前截图给 GPT；与鼠标侧键等价） |
| 鼠标侧键 X1/X2 | 默认手动触发一次（当前直接截图模式 = 提交截图给 GPT）；会被程序拦截，不触发浏览器后退/前进 |
| `Ctrl + Alt + C` | 案例分析页：非最后一轮给分析、数据缺口、思考问题和提问模板，最后一轮给最终判断 |
| `Ctrl + Q` | 退出程序 |

> 绑定窗口没有使用 `Ctrl+F4`：在浏览器里它通常是“关闭当前标签页”，一旦程序未运行或按键拦截失效就容易误操作。程序运行时这些热键会被它拦截，不会传给浏览器；鼠标侧键也会被全局拦截，不会触发浏览器后退/前进。退出程序后全部恢复，但仍建议把这些快捷键当作本程序专用。

悬浮窗可以用鼠标左键按住拖动；松手后位置保存到 `overlay_position.json`，下次启动自动恢复。把该文件删掉即可恢复 `config.py` 中的初始位置设置。

---

## 📁 项目结构


AutoAnswer_ai/
├── AGENTS.md             # AI Agent 自动部署说明
├── setup.bat             # 创建 .venv、安装依赖、生成 .env
├── start.bat             # 启动桌面程序（优先用 .venv 的基础 Python + 依赖，避开低完整性启动器）
├── start_chatgpt_browser.bat  # 手动启动带调试端口的独立 Edge（通常由 start.bat 自动启动）
├── verify_install.py     # 离线检查依赖、Microsoft Edge 和配置（不联网）
├── requirements.txt      # Python 依赖
├── LICENSE               # MIT 许可证
├── main.py               # 程序入口，线程调度，快捷键管理
├── ocr_engine.py         # RapidOCR 封装 — 图像预处理、文字提取、题目解析、案例三栏拆分
├── ai_solver.py          # AI 解题器 — 本地知识库、提示词、响应解析、主备切换
├── llm_providers.py      # ChatGPT网页 / DeepSeek网页提供方与失败回退路由
├── chatgpt_web.py        # 通过 CDP 操作外部 ChatGPT 网页的客户端
├── deepseek_web.py       # 通过 CDP 操作外部 DeepSeek 网页的客户端（独立窗口、截图上传）
├── chatgpt_browser.py    # 按需自动启动带调试端口的独立 Edge（网页模式）
├── browser_cdp.py        # Chrome DevTools Protocol 最小客户端（只用标准库）
├── mouse_hotkeys.py      # 全局鼠标侧键/中键监听与拦截（默认 X1/X2 = 手动识别一次）
├── image_dedupe.py       # 题目截图视觉去重缓存（OCR 身份之外的兜底）
├── case_memory.py        # 案例模式跨轮状态记忆
├── option_labels.py      # 选项中文序号处理（第一个选项/第二个选项……）
├── overlay.py            # PyQt5 悬浮窗 — 答案展示、自适应尺寸、复制按钮、拖动并记住位置
├── window_target.py      # Windows 窗口绑定 — 获取前台窗口并跟随其客户区
├── region_selector.py    # 可视化屏幕区域选择器，支持实时坐标反馈
├── config.py             # 集中配置 — AI 网页主备模式、ChatGPT/DeepSeek网页、快捷键、本地知识库
├── capture_region.json   # 持久化的捕获区域坐标（自动生成）
├── case_state.json       # 案例模式跨轮记忆（自动生成，回到第1轮时清空）
└── README.md             # 本文件


---

## 📊 性能指标

以下数据在典型桌面环境（Intel i5-12400, 16 GB RAM, 无 GPU）下测得：

| 阶段 | 典型耗时 |
|------|----------|
| 屏幕截图（`mss`） | ~10–30 ms |
| OCR 推理（RapidOCR ONNX） | ~1.7–4.5 s（遮挡严重时会自动 1.5×/2.0× 放大重试） |
| 本地知识库查询 | < 1 ms |
| ChatGPT网页调用（单次） | 约 5–30 s，取决于 ChatGPT 生成速度和是否深度思考；默认超时 120 s 后回退 |
| DeepSeek网页调用（单次） | 约 5–30 s，取决于 DeepSeek 是否深度思考和网页响应；默认超时 120 s |
| **第一次答案（截图+OCR+网页AI）** | 取决于所登录网页的在线生成速度（通常十几秒到数十秒） |
| **端到端（本地命中）** | **~150–400 ms** |

> 网页模式每题只请求一次并上传一次截图，同一网站本次运行的所有题目共用一个对话；耗时主要受网页响应速度、登录状态、Cloudflare/人机验证和对话变长影响。默认模式下 ChatGPT 失败会直接报错；只有用户启用 `chatgpt_web_first` 时，失败后才会经历一次连接/超时/错误等待，然后由 DeepSeek 网页备选；两者是不同网站，备选题会在 DeepSeek 自己的本次对话里。若调试浏览器未运行，程序不会调用任何 API，而是等连接失败后尝试备选（如已启用）/报错。


> 💡 **提示：** 在 `config.py` 的 `LOCAL_KNOWLEDGE` 中添加领域相关条目，可以最大化本地命中率，减少网页 AI 调用次数与等待时间。

---

## ❓ 常见问题

<details>
<summary><b>页面文字没变，会不会重复作答？</b></summary>

不会。程序会把当前识别出的题目文字与上一次比较，忽略空格和标点，用相似度判断是否基本一致；达到 `DEDUPE_SIMILARITY`（默认 `0.90`）就直接跳过，不重新调用模型，原来的答案和解析保持显示。阈值可以在 `config.py` 中调整：调高会更严格（更容易重新作答），调低会更宽松。

</details>

<details>
<summary><b>识别后的答案和解析会自动消失吗？</b></summary>

不会。答案和解析会保留到下一次识别或退出程序；底部状态栏只会显示“正在识别 / 已绑定窗口”等临时提示，不会覆盖答案解析。

如果整个悬浮窗突然消失，通常是程序退出了。启动目录下的 `main.log` 会记录运行日志，`crash.log` 会记录原生崩溃；把控制台里的报错或这两个文件发给开发者即可排查。

</details>

<details>
<summary><b>按了 Ctrl+Alt+B / Ctrl+F2 / Ctrl+F3 没反应怎么办？</b></summary>

先确认控制台里有 `热键已注册: ...`。如果有，但仍没反应，通常是**进程完整性级别太低**导致的：

- 某些沙盒目录会把 `.venv\Scripts\python.exe` 标记为 Low integrity；用它启动时，全局键盘钩子收不到普通浏览器里的按键；
- 请从**资源管理器双击 `start.bat`**，不要从受限终端/沙盒终端启动。新版 `start.bat` 会使用 `pyvenv.cfg` 记录的基础 Python，并以普通权限（Medium integrity）启动；
- 如果仍然不行，右键 `start.bat` → “以管理员身份运行”，并确认没有旧的程序实例在后台运行。

</details>

<details>
<summary><b>单选、多选、判断、主观题是怎么区分的？</b></summary>

- **判断题**：只有两个选项，且选项是“正确/错误”“对/错”“是/否”“√/×”等，或题干明确写着“判断题/是否正确”等；选项超过两个时不会仅凭题干/选项里的“是否”判成判断题。
- **多选题**：题干里有“多选、多项选择、不定项、可多选、哪些、哪几项、正确的有”等提示。
- **单选题**：有选项，但没有多选/判断线索时默认按单选。
- **主观题**：没有可靠选项，也不是判断题/填空题。
- **填空题**：没有选项，并带有横线、括号空位或“填空题”等提示。

题型只在题干和选项上判断，不会把选项文字里的“是否”“哪些”当成题型提示。

</details>

<details>
<summary><b>选项没有 A/B/C/D 标签，OCR 能分开吗？</b></summary>

能。对于没有字母标签的选项（例如网页上的单选框选项），程序会结合题干末尾的问号/冒号/括号，以及行与行之间的间距，把选项逐行拆开。因为原页面没有字母，答案会显示成“第三个选项”“第二个选项”这样的中文序号，解析里也要求模型使用“第一个选项”等表述，不会出现 A/B/C/D；悬浮窗还会额外显示选中选项的文字，方便对照。有字母标签的题目仍按 A/B/C/D 显示。

</details>

<details>
<summary><b>同一画面里有多道题，是怎么处理的？</b></summary>

默认是**单题模式**，不自动拆题。需要一屏多题时，在 `config.py` 中把 `SINGLE_QUESTION_MODE` 设为 `False`；程序会按题号行（如 `1.`、`2.`、`第3题`）或必答题星号 `*` 等标记把 OCR 文本切成多个题目块，再逐个解析、逐个调用模型，最后在悬浮窗中按“第1题、第2题……”列出答案和解析。每道题单独调用模型，所以题目越多耗时越长；解析过的题目会在内存中缓存，重复扫描同一道题不会再次上传/请求 AI。

</details>

<details>
<summary><b>为什么选择 RapidOCR 而不是 PaddleOCR？</b></summary>

RapidOCR 使用 ONNX Runtime 作为推理后端，无需安装庞大的 PaddlePaddle 框架（约 1.5 GB+），优势包括：
- **安装体积大幅缩小**（约 50 MB vs 约 1.5 GB）
- **启动速度更快** — 无框架初始化开销
- **跨平台兼容性更好** — ONNX Runtime 在 Windows、Linux、macOS 上均可稳定运行
- **识别精度相当** — RapidOCR 底层使用与 PaddleOCR 相同的 PP-OCR 模型架构（ONNX 格式）

</details>

<details>
<summary><b>ChatGPT 网页模式怎么启用？DeepSeek 备选怎么开/怎么关？</b></summary>

1. 默认模式已经是 `chatgpt_web_only`，`.env` 中不需要任何 API Key。直接运行 `start.bat`，只需要登录 ChatGPT。默认**不会**打开 DeepSeek 窗口，也不会自动回退 DeepSeek；`start.bat` 启动时若问是否启用备选，`N` 或 10 秒不按即为只用 ChatGPT。
2. 如果用户自己决定启用 DeepSeek 备选，把 `.env` 改成 `AI_PROVIDER_MODE=chatgpt_web_first` 并重启程序。程序才会另开一个独立的 DeepSeek 调试窗口；首次登录 https://chat.deepseek.com/。只用 DeepSeek 则设为 `deepseek`。
3. 正常时来源会显示 `[ChatGPT网页]`；若出现了 `[DeepSeek]`，说明你启用了备选且 ChatGPT 调用失败。若启用了备选但一直回退，请检查：
   - 调试浏览器是否仍在运行（默认端口 `http://127.0.0.1:9222`）；
   - ChatGPT 窗口里的 ChatGPT 是否仍处于登录状态，是否弹出了 Cloudflare/验证码/安全验证；
   - 启用备选时，ChatGPT / DeepSeek 是否各自在独立调试窗口的当前活动标签页；不要把 DeepSeek 作为标签页塞进 ChatGPT 窗口，也不要在窗口内切走聊天标签页；
   - `CHATGPT_WEB_CDP_URL` 是否与 `start_chatgpt_browser.bat` 的端口一致，`CHATGPT_WEB_AUTO_LAUNCH_EDGE` 是否为 `true`；
   - 是否已有另一个 Edge 使用同一用户目录以非调试模式运行（需关闭后重启）；
   - ChatGPT / DeepSeek 网页是否改版导致输入框、图片上传入口、新建对话或消息读取失效（可查看 `main.log` 的具体错误）。

   程序不会绕过登录或人机验证；需要先在调试窗口里人工完成。普通题上传截图失败时，只有启用了 `chatgpt_web_first` 才会尝试 DeepSeek 网页；案例模式始终使用 OCR 文本。启用备选时 ChatGPT 失败后默认 60 秒内不再重复尝试，直接使用 DeepSeek 网页；可调整 `CHATGPT_WEB_RETRY_COOLDOWN`。默认 `chatgpt_web_only` 下失败就直接提示，不会启动或回退 DeepSeek。

</details>

<details>
<summary><b>为什么 ChatGPT 又新建了一个对话？怎么固定用本次任务的第一个对话？</b></summary>

默认不需要设置；程序每次启动后首次使用 ChatGPT 时会新建一个对话，并把名称设为当时的 `YYYY-MM-DD HH:MM:SS`，本次运行的所有截图都走这个对话。如果确实想复用已有对话，在 `.env` 里设置 `CHATGPT_WEB_CONVERSATION_URL=https://chatgpt.com/c/当前任务对话ID`，程序会打开并固定复用它；若这个 URL 无法打开，才会新建时间命名的新对话。留空时按 `CHATGPT_WEB_NEW_CHAT` 的规则首次新建。
</details>

<details>
<summary><b>为什么 ChatGPT 回答几题后会卡住、一直不返回，甚至出现很多重复提问？</b></summary>

ChatGPT 的长对话会在网页里虚拟化历史消息：较早的消息不再挂在页面上，页面上可见的消息数量会停在一个小数值。程序现在用每条消息的唯一 ID 判断“新问题是否发出、新回复是否出现”，不再依赖可见消息数量；复用长对话前也会等历史加载完。

正常情况下仍然保持**同一次运行只用一个时间命名的对话**。如果当前对话无法加载、截图上传入口异常或页面 CDP 超时，程序会关闭并重启 AutoAnswer 专用的调试 Edge，然后自动新建一个时间命名的对话重试当前题目，避免整个程序卡死；如果只是消息可能已经发出但无法确认回复，程序会**暂停自动扫描并提示检查 ChatGPT 对话，本次运行不会自动重发**，防止重复提问。自动重启失败时，可手动运行 `start_chatgpt_browser.bat` 后重启程序。

如果旧对话里已经出现大量重复提问，建议手动删除该对话；程序会在下次启动时新建时间命名的对话。
</details>

<details>
<summary><b>同一道题的截图会不会被重复上传？</b></summary>

不会。每次运行中，程序用 OCR 识别出的题目正文+选项（含题型）作为题目身份：同一道题被截到多次、OCR 多次识别到时，会复用本次运行已经得到的答案，不再上传给 ChatGPT 或 DeepSeek；OCR 确认是新题时才上传，并且继续追加到本次运行固定的同一个对话里。题号相同但 OCR 内容变成另一道题，也会按新题处理。ChatGPT 答案和 DeepSeek 备选答案各自只请求一次。

> **图像像素去重当前按 99% 阈值启用。** 程序使用 `ImageDeduper` 按整张题目窗口截图逐像素比较：每个像素的 RGB 三个通道差值都不超过 10（`IMAGE_DEDUPE_PIXEL_TOLERANCE=10`）才算相同，相同像素占比达到 99% 才视为同题。实测那套 20 道不同题：95% 阈值会合并成 2 组，99% 阈值下 20 题全部保留、未见误合并（页面内容测试，不含浏览器栏）。它只是 OCR 身份去重之外的兜底；整窗截图、窗口平移、浏览器栏/遮挡仍可能影响结果，正式使用前需要验证目标页面。

> 部分测评页面顶部会显示每秒变化的北京时间和每题倒计时。OCR 会把这两行读进题目文本；程序现在会先去掉“当前时间…（北京时间）”行和独立的倒计时行（如 `72s`），避免同一题因为时间变化被当成新题。

</details>

<details>
<summary><b>为什么 ChatGPT 和 DeepSeek 不是同一个对话？</b></summary>

它们是两个不同的网站，无法共享同一个网页对话。程序保证：在同一个网站里，本次运行所有不同的题目都追加到本次启动时新建的那个对话；如果你启用了回退且某道题由 ChatGPT 失败后交给 DeepSeek，它会在 DeepSeek 自己的本次运行对话中，之后 DeepSeek 的题目继续复用该对话。两个网站各保持一个对话，不会每题新建。

</details>

<details>
<summary><b>DeepSeek 网页窗口提示未登录/验证失败怎么办？</b></summary>

只有用户启用了 `chatgpt_web_first` 或 `deepseek` 时才会打开这个窗口。在**独立 DeepSeek 调试窗口**中登录 https://chat.deepseek.com/；如果出现 Cloudflare 或人机验证，手动完成后保持窗口打开。不要关闭它，也不要把它作为标签页放在 ChatGPT 窗口里。程序启动时如果发现 DeepSeek 页面在后台标签页，会尝试重新打开独立窗口。若窗口被最小化，请先恢复显示。

</details>

<details>
<summary><b>支持 Linux 或 macOS 吗？</b></summary>

核心逻辑是跨平台的，但需注意：
- `keyboard` 库在 Linux 上需要 **root / sudo** 权限
- `mss` 屏幕截图在所有平台均可正常工作
- PyQt5 悬浮窗在非 Windows 窗口合成器下的渲染效果可能略有差异

</details>

<details>
<summary><b>如何向本地知识库添加自定义题目？</b></summary>

编辑 `config.py` 中的 `LOCAL_KNOWLEDGE` 字典：


"你的条目名称": {
    "keys": ["关键词1", "关键词2", "关键词3"],  # 匹配触发词
    "answer": "A",                               # 正确选项字母
    "detail": "简要解释说明"                       # 可选的解析
},


识别出的题目文本中只要包含至少一个关键词，即可触发本地匹配。

</details>

<details>
<summary><b>OCR 识别部分文字不准确怎么办？</b></summary>

- 适当放大捕获区域，确保文字没有被裁切
- 确保监控区域有足够的对比度（避免透明或重叠窗口干扰）
- 调整 OCR 过滤中的置信度阈值（默认 `0.2`）— 调高可过滤噪声，调低可捕获更多文字
- 灰色水印：默认 `OCR_WATERMARK_MODE="auto"`、`OCR_WATERMARK_METHOD="otsu"` 会自动处理浅色页面里的灰字。若水印仍残留，可把模式设为 `always`，或把方法改成 `threshold` 并调低 `OCR_WATERMARK_GRAY`（如 180/160）；若题目/选项被擦淡，调高到 220/230，或关闭模式。若水印与正文严重重叠，阈值处理可能伤到正文，需要改用更强的 OCR 模型或图像修复方案

</details>

---

## 🔮 开发计划

- [ ] 多显示器支持
- [ ] OCR GPU 加速（ONNX CUDA / DirectML）
- [ ] 答题历史记录与导出
- [ ] 大模型服务商插件化
- [ ] 系统托盘集成与通知推送
- [ ] 本地知识库在线更新

---

## 📜 许可证

本项目基于 [MIT 许可证](LICENSE) 开源。

---

<p align="center">
  <sub>使用 RapidOCR、ChatGPT/DeepSeek 网页版和 PyQt5 构建 ❤️</sub>
</p>



