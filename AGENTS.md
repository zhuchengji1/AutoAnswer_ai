# AutoAnswer_ai — Agent 部署说明

本文件写给要自动部署本项目的 AI Agent。目标是在 **Windows 10/11** 上准备 Python 环境、安装依赖、启动程序，并让用户在调试 Microsoft Edge 中登录 **ChatGPT 网页**（默认）。**DeepSeek 网页备选默认关闭，只有在用户自己要求启用时才会启动/使用它**。当前版本**不需要任何 API Key，也不调用 DeepSeek API**。

> **使用边界**：本项目是本地屏幕 OCR + 网页 AI 辅助工具，不会操作、点击、填写或提交被识别的题目页面。网页模式只操作单独启动的 Microsoft Edge 调试窗口中的 AI 对话页：默认普通题会把当前窗口截图上传给 ChatGPT；只有用户自行启用 DeepSeek 备选/DeepSeek 模式时才会用 DeepSeek。案例模式使用 OCR 文本。仅用于允许使用辅助工具的练习、模拟、复盘和学习场景；不要用于违反考试、竞赛或平台规则的实时答题。

## 一句话部署

```powershell
git clone https://github.com/zhuchengji1/AutoAnswer_ai.git
cd AutoAnswer_ai
.\setup.bat
.\.venv\Scripts\python.exe verify_install.py
.\start.bat
```

`start.bat` 会打开桌面悬浮窗；默认只准备 ChatGPT 的独立 Microsoft Edge 调试窗口。需要用户在真实桌面会话中登录 ChatGPT，再完成窗口绑定。DeepSeek 窗口不会自动打开；只有用户选择启用备选时才需要登录它。

## 环境要求

- Windows 10/11
- Python **3.10+**（本项目在 Python 3.14 上验证）
- Microsoft Edge
- 用户能访问 https://chatgpt.com/，并拥有可登录的账号；DeepSeek 账号只在用户自行启用备选/DeepSeek 模式时需要
- Python 包可访问 PyPI（如果网络受限，请让用户先修复网络/代理）
- 首次 OCR 会下载或加载 RapidOCR/ONNX 依赖，之后可离线运行识别；AI 推理通过调试 Edge 中的网页完成

不需要 `DEEPSEEK_API_KEY`，不要向用户索要或生成 API Key。

## 逐步操作

### 1. 获取代码

```powershell
git clone https://github.com/zhuchengji1/AutoAnswer_ai.git
cd AutoAnswer_ai
```

如果仓库已存在，先检查工作区，不要覆盖用户未提交的修改：

```powershell
git status --short
```

### 2. 安装依赖

```powershell
.\setup.bat
```

`setup.bat` 会：

1. 在项目目录下创建 `.venv`；
2. 安装 `requirements.txt` 中的依赖（不含 OpenAI SDK）；
3. 如果 `.env` 不存在，从 `.env.example` 复制一份。`.env` 默认已设置 `AI_PROVIDER_MODE=chatgpt_web_only`（只用 ChatGPT，DeepSeek 备选关闭），不需要 API Key。
   - 默认行为：每次启动后首次使用 ChatGPT 时新建一个对话，并把名称设为当时的 `YYYY-MM-DD HH:MM:SS`；同一次运行所有截图固定走这个对话。
   - 如果用户明确要求复用某个已有 ChatGPT 对话，在 `.env` 设置 `CHATGPT_WEB_CONVERSATION_URL=https://chatgpt.com/c/<id>`；程序会直接复用该对话。打不开时会新建时间命名的新对话，同一次运行所有截图仍走这个新对话。
4. 安装完成后，在资源管理器中打开项目目录，运行 `start.bat`。

不要把包安装到全局 Python。后续所有命令使用：

```powershell
.\.venv\Scripts\python.exe
```

### 3. 登录 ChatGPT（DeepSeek 可选）

1. 运行 `start.bat`。默认程序只会启动/复用独立的 Microsoft Edge 调试浏览器（`%LOCALAPPDATA%\AutoAnswer_ai\chatgpt-browser-profile`，端口 `127.0.0.1:9222`）并打开 ChatGPT 窗口：登录 https://chatgpt.com/。
2. 登录状态由该独立用户目录长期保存。遇到 Cloudflare、验证码或其他人机验证时，请用户手动完成；程序不会绕过验证。
3. 对话框保持当前活动标签页即可放在其他窗口后面，但不要最小化、不要在窗口里切走聊天标签页。
4. 如果自动启动关闭了，先运行 `start_chatgpt_browser.bat` 打开 ChatGPT 调试窗口。登录仍是必需的。
5. **DeepSeek 备选由用户在启动时自行选择**：默认 `.env` 是 `chatgpt_web_only`，`start.bat` 会在启动前用英文询问 `Enable DeepSeek web backup for this run? [Y=yes / N=ChatGPT only; default N after 10s]`，`N` 或 10 秒不操作默认不启用；按 `Y` 才只为本次启动启用，并另开 DeepSeek 窗口。Agent 不要替用户按 `Y`，除非用户明确要求。永久启用才把 `.env` 改成 `AI_PROVIDER_MODE=chatgpt_web_first`（或只用 DeepSeek 的 `deepseek`），届时让用户登录 https://chat.deepseek.com/。
6. 不要把 `%LOCALAPPDATA%\AutoAnswer_ai\chatgpt-browser-profile` 或其中的登录信息提交到仓库，也不要读取/打印其中的 cookie。

**安全要求：**

- 不需要 API Key；若旧 `.env` 里仍有 `DEEPSEEK_API_KEY`，可以删除，但不要把它发给任何人。
- 普通题的当前窗口截图会发送给 ChatGPT 或 DeepSeek；提醒用户确认目标页面允许分享，截图里可能包含页面其他信息。
- 不要绕过登录、Cloudflare 或其他验证。
- `.env`、日志、截图、`capture_region.json`、`window_target.json`、`overlay_position.json`、`case_state.json` 不要提交。
- 不要用 `taskkill /IM msedge.exe` 这类宽泛命令关闭浏览器；只关闭程序自己启动的调试窗口，或让用户手动关闭。

### 4. 验证安装

```powershell
.\.venv\Scripts\python.exe verify_install.py
```

预期：

- 依赖完整；
- 平台/版本满足；
- 找到 Microsoft Edge；
- `AI_PROVIDER_MODE` 显示为 `chatgpt_web_only`（默认，只用 ChatGPT）或用户指定模式；
- 返回码 0，不使用任何 API Key。

这一步不联网，也不检查网页登录状态。登录/Cloudflare 需要用户在调试窗口里完成。

离线测试（不访问真实网页 AI；DeepSeek 网页测试使用假的客户端）：

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe test_case_mode.py
.\.venv\Scripts\python.exe test_option_labels.py
.\.venv\Scripts\python.exe test_question_types.py
.\.venv\Scripts\python.exe test_dedupe.py
.\.venv\Scripts\python.exe test_mouse_hotkeys.py
.\.venv\Scripts\python.exe test_screenshot_only.py
.\.venv\Scripts\python.exe test_chatgpt_web_mode.py
.\.venv\Scripts\python.exe test_deepseek_web_mode.py
.\.venv\Scripts\python.exe test_chatgpt_auto_launch.py
.\.venv\Scripts\python.exe test_screenshot_capture.py
.\.venv\Scripts\python.exe test_overlay_long.py
.\.venv\Scripts\python.exe test_overlay_multi.py
.\.venv\Scripts\python.exe test_overlay_persist.py
```

预期每个脚本最终输出 `ALL PASS` 或 `PASS`。`test_ocr_local.py` 需要外部图片，不是离线冒烟测试。旧的 DeepSeek API 测试脚本已删除。

### 5. 启动

```powershell
.\start.bat
```

程序启动后**默认暂停/手动模式**，不会自动扫描。指导用户按以下顺序操作：

1. 确认调试 Edge 中 ChatGPT 已登录；只有用户启用了 DeepSeek 备选/DeepSeek 模式时，才检查 DeepSeek 窗口。出现验证时先手动完成；
2. 打开真正的题目页（不是网站首页或答题卡）；
3. 把目标浏览器窗口置于前台，按 `Ctrl+Alt+B` 绑定窗口；
4. 每题按一次**鼠标侧键（X1/X2）**，程序把当前窗口原始截图直接提交给 ChatGPT（`Ctrl+F3` 效果相同）；当前默认不运行 OCR、不去水印、不做题目去重。`Ctrl+F2` 连续扫描和案例模式在直接截图模式下停用；
5. 退出旧实例用 `Ctrl+Q`，再重新运行 `start.bat` 才会加载新代码。

当前版本：

- **当前默认是直接截图模式**（`DIRECT_SCREENSHOT_MODE=True`）：按鼠标侧键/`Ctrl+F3` 只截取目标窗口原图并提交给 ChatGPT，不初始化 OCR、不去水印、不做题目身份/图像去重，也不会自动连续扫描；`Ctrl+F2` 与案例模式停用。把 `DIRECT_SCREENSHOT_MODE` 改为 `False` 才恢复旧的 OCR/去重/连续扫描逻辑；
- 默认 `chatgpt_web_only`：只用 ChatGPT 网页，不启动 DeepSeek 窗口，也不自动回退；ChatGPT 失败时直接提示。只有用户显式选择 `chatgpt_web_first` 时才启用 DeepSeek 网页备选，`deepseek` 模式只用 DeepSeek 网页；
- 若 `.env` 的 `CHATGPT_WEB_CONVERSATION_URL` 指定了本次任务对话，程序优先打开并固定复用该对话，不会新建；打不开时新建一个对话并按首次使用时的具体时间命名，同一次运行所有截图仍走该新对话；
- 每次手动触发只请求一次、上传一张截图；直接截图模式按用户最新要求不做同题去重，每次侧键/`Ctrl+F3` 都提交一张；旧 OCR 模式才把 OCR 文本用于本地解析和去重；
- 同一网站本次运行固定一个对话：默认首次使用 ChatGPT 时新建一个对话，并把名称设为当时的 `YYYY-MM-DD HH:MM:SS`；指定了 `CHATGPT_WEB_CONVERSATION_URL` 就复用该对话；否则按 `CHATGPT_WEB_NEW_CHAT` 新建/继续当前对话；所有不同题目都追加到这一个对话。启用 DeepSeek 时它和 ChatGPT 各一个独立对话，不会每题新建；
- 旧 OCR 模式（`DIRECT_SCREENSHOT_MODE=False`）才用 OCR 题目正文+选项判重：同一道题被多次截图/OCR 时不重复上传；直接截图模式不做任何题目去重，每次侧键/`Ctrl+F3` 都提交一张截图；
- 每题返回首个网页答案后即固定，不跑第 2~4 次采样；`SAME_QUESTION_MAX_SAMPLES` 默认 `1`（直接截图模式下同题不缓存、不合并）；
- 默认手动触发是**鼠标侧键 X1/X2**（`MOUSE_CAPTURE_ENABLED=True`、`MOUSE_CAPTURE_BUTTONS=("x1", "x2")`）：直接截图模式下按侧键提交一次原图；程序运行时用全局低层鼠标钩子拦截侧键，浏览器不会收到后退/前进等默认行为，退出后恢复；`Ctrl+F3` 仍等价。`Ctrl+F2` 仅旧 OCR 模式可用；需要时可改为只用 `x1`/`x2`、改用 `middle` 中键，或关闭；
- 普通题和案例页都不会自动点击/填写/提交题目页面；默认只操作 ChatGPT 调试窗口，启用 DeepSeek 时才额外操作其独立窗口。

### 6. 验证运行（需要用户桌面）

Agent 若在无桌面会话中运行，无法验证悬浮窗/键鼠。此时：

- 完成 `verify_install.py` 和离线测试；
- 让用户双击 `start.bat`；
- 让用户登录 ChatGPT 调试窗口，确认没有停在登录/验证页；只有用户启用了 DeepSeek 备选/DeepSeek 模式时，才一并检查 DeepSeek 窗口；
- 让用户确认能看到悬浮窗，并按 `Ctrl+Alt+B`、鼠标侧键测试；旧 OCR 模式才按 `Ctrl+F2`；
- 如果用户看到网盘/浏览器首页被识别，先确认其已进入题目页并重新绑定窗口。

Agent 不应替用户输入账号、验证码、扫码或完成 Cloudflare；这些需要用户本人操作。

## 常见问题

### Python environment not found

先在项目目录运行 `setup.bat`；或手动创建：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

`start.bat` 也兼容上一级目录的 `.venv`，用于已有开发环境。新版 `start.bat` 会使用 `pyvenv.cfg` 记录的基础 Python，而不是直接启动可能被沙盒标记为低完整性的 `.venv\Scripts\python.exe`。

### 快捷键没反应

先确认日志里有 `热键已注册`。如果仍没反应，检查启动进程是否为低完整性（受沙盒/受限终端影响）：

- 让用户从 **Windows 资源管理器双击 `start.bat`**，不要从低完整性终端或沙盒工作区终端启动；
- 仍不行时右键 `start.bat` → “以管理员身份运行”；
- 确认没有旧实例在后台（避免多个悬浮窗/热键钩子）。

低完整性进程的全局键盘/鼠标钩子通常收不到普通浏览器里的按键，但悬浮窗和 OCR 仍能正常启动。若日志里有 `鼠标按键已注册` 但鼠标侧键无效，先确认程序是从资源管理器启动、且启动后没有其他实例；程序运行期间侧键会被全局拦截，退出后恢复。

### 找不到 Microsoft Edge / 调试端口没开

确认本机安装了 Edge。若自动启动失败：

- 先关闭旧的独立调试 Edge 窗口，再重新运行 `start.bat`；
- 或运行 `start_chatgpt_browser.bat` 后重试；
- 不要使用普通 Edge 窗口做自动化，也不要用同一用户目录同时以非调试模式运行；
- `CHATGPT_WEB_AUTO_LAUNCH_EDGE=false` 时不会自动启动，需要手动打开。

### ChatGPT / DeepSeek 提示未登录或验证

在对应的独立调试窗口中登录/完成验证。保持窗口打开、不要最小化、不要切走聊天标签页。若显示 `[DeepSeek]`，说明当前由 DeepSeek 网页备选回答；检查 ChatGPT 窗口的状态即可。程序不会绕过验证。

### DeepSeek 窗口在后台标签页

如果用户手动把 DeepSeek 放到 ChatGPT 窗口的标签页里，程序会尝试打开独立的 DeepSeek 窗口；请让 DeepSeek 在自己的窗口中保持活动标签页。窗口最小化也会使它不可见，先恢复显示。

### 无法连接 GitHub / PyPI

这是网络问题，不代表代码问题。先检查用户网络或代理。

### 界面能启动但没有识别结果

确认：

- 当前是真正的题目页，不是首页、答题卡汇总页或题库列表；
- 浏览器窗口未被终端遮挡；
- 已按 `Ctrl+Alt+B` 重新绑定；
- 已按鼠标侧键（或 `Ctrl+F3`）提交截图；直接截图模式下 `Ctrl+F2` 停用，旧 OCR 模式才用于连续扫描；
- 悬浮窗没有被其他窗口覆盖。

## 修改代码时的注意点

- 运行离线测试；至少通过 `test_case_mode.py`、`test_option_labels.py`、`test_question_types.py`、`test_deepseek_web_mode.py`、`test_chatgpt_web_mode.py`。
- ChatGPT 长对话会虚拟化历史消息；判断是否收到新问题时必须使用页面消息 ID（`data-chatgpt-search-unit-key`），不要用可见 `userCount`/`assistantCount` 的增长。发送后无法确认的状态必须禁止自动重试/回退并暂停扫描，否则会把同一题重复发出很多次。复用对话前要等历史消息真正加载完。
- 正常保持一次运行一个对话；如果当前对话无法加载、截图上传入口异常或 CDP 超时，才允许自动重启专用调试 Edge 并新建时间对话继续当前题。用户明确选择了这个“只在失败时恢复”的策略，不要擅自改成每 N 题自动换对话。自动重启不要使用宽泛的 `taskkill /IM msedge.exe`。
- 图像像素去重（`image_dedupe.py`）当前按用户要求设为 `IMAGE_DEDUPE_ENABLED=True`、阈值 99%、像素容差 10（每个通道差值 ≤10 才算相同）。实测 95% 会把这套 20 题合并成 2 组；99% 下 20 题全部保留、未见误合并（仅页面内容，不含浏览器栏）。它只是 OCR 题目身份缓存之外的兜底；修改阈值/截图为整窗后必须重新验证，防止不同题目被合并。
- 有些测评页顶部显示当前北京时间和每题倒计时，OCR 会把它们读进题目。`_strip_volatile_ui_text` 必须继续去掉“当前时间…（北京时间）”行和独立倒计时行；否则同一题每轮身份都变，会反复上传（真实案例：2026-12-30 15:33 对话里第 11 题重复 5 次）。
- 不要提交：`.env`、日志、`capture_region.json`、`window_target.json`、`overlay_position.json`、`case_state.json`、`autoanswer_screenshot_*.png` 或其他题目截图。
- 当前默认配置是 `DIRECT_SCREENSHOT_MODE = True`、`AUTO_START_SCANNING = False`、`AI_PROVIDER_MODE = "chatgpt_web_only"`、`SAME_QUESTION_MAX_SAMPLES = 1`。`start.bat` 在默认模式下会询问一次是否启用 DeepSeek 备选（10 秒默认不启用）；这是用户选择，不要替用户自动选 `Y`。用户已明确要求：
  - 默认每次运行新建一个 ChatGPT 对话，并用具体时间命名；同一次运行所有截图走同一个对话。只有用户明确要求时才复用指定的已有对话 URL。
  - 每次手动触发只请求一次、只上传一张截图；直接截图模式不做同题去重，可按侧键多次提交；
  - 每个网站本次运行只用一个对话；默认 ChatGPT 新建时间命名对话；只有用户明确指定已有对话时才复用；
  - 旧 OCR 模式下同一 OCR 题目不重复上传；当前直接截图模式按用户最新要求每次侧键都提交一张截图，不做同题去重；不同截图仍追加到同一个对话；
  - DeepSeek API 已删除，不要重新引入 API Key 或 OpenAI SDK 调用；
  - 两个网站各用一个独立的调试 Edge 窗口/活动标签页；
  - DeepSeek 备选默认关闭，只有用户自己选择启用时才启动 DeepSeek 窗口和回退；不要默认打开或替用户开启。
  不要擅自改回每题新建对话、自动连续扫描/自动重复上传或恢复第 2~4 次采样；当前直接截图模式按侧键每次提交一张是用户最新要求。
- 不加入对题目页面的自动点击/提交、验证码绕过、考试系统规避或任何绕过平台规则的功能；网页 AI 模式只能操作独立调试浏览器中的 ChatGPT / DeepSeek 对话页，并在登录/验证时提示用户，不绕过。
- 不要把 `DeepSeekSolver` 这个历史类名当成 API 客户端；它现在是本地知识库 + 网页提供方路由。

## 文件入口

| 文件 | 用途 |
|---|---|
| `start.bat` | 启动桌面程序 |
| `start_chatgpt_browser.bat` | 手动启动带本地调试端口的独立 Microsoft Edge（通常由 `start.bat` 自动启动；DeepSeek 窗口由程序打开） |
| `setup.bat` | 创建 `.venv`、安装依赖、生成 `.env` |
| `verify_install.py` | 离线检查依赖、Edge 和配置（不联网、不需要 Key） |
| `main.py` | 主程序、截图循环、热键、OCR 题目身份判重、结果调度 |
| `ocr_engine.py` | RapidOCR、水印清理、题号锚点、题目/选项解析 |
| `ai_solver.py` | 本地知识库、提示词、采样汇总（旧扩展）、案例模式、网页提供方调度 |
| `llm_providers.py` | ChatGPT网页 / DeepSeek网页提供方与失败回退 |
| `chatgpt_web.py` | 通过 CDP 操作外部 ChatGPT 网页的客户端 |
| `deepseek_web.py` | 通过 CDP 操作外部 DeepSeek 网页的客户端（独立窗口、截图上传） |
| `chatgpt_browser.py` | 按需自动启动带调试端口的独立 Microsoft Edge |
| `browser_cdp.py` | Chrome DevTools Protocol 最小客户端（只用标准库） |
| `mouse_hotkeys.py` | 全局鼠标侧键/中键监听与拦截（默认 X1/X2 = 手动提交一次） |
| `image_dedupe.py` | 题目截图的视觉去重缓存（OCR 身份之外的兜底） |
| `overlay.py` | PyQt5 半透明悬浮窗 |
| `config.py` | 配置项（AI 主备模式、ChatGPT/DeepSeek 网页、快捷键等；不需要 API Key） |
| `README.md` | 完整使用说明 |

## Agent 完成清单

- [ ] 已运行 `setup.bat`
- [ ] 不需要、也没有向用户索要 API Key
- [ ] `verify_install.py` 返回 0
- [ ] 离线测试通过
- [ ] 已让用户启动 `start.bat`，默认只需登录 ChatGPT 调试窗口；只有用户要求启用时才登录 DeepSeek
- [ ] 已让用户验证悬浮窗和窗口绑定
- [ ] 已确认不会把该工具用于违反考试/平台规则的场景
