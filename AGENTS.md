# AutoAnswer_ai — Agent 部署说明

本文件写给要自动部署本项目的 AI Agent。目标是在 **Windows 10/11** 上准备 Python 环境、安装依赖、配置用户自己的 DeepSeek API Key，并验证程序可以启动。

> **使用边界**：本项目是本地屏幕 OCR + 大模型辅助工具，不是浏览器自动化程序，不会自动点击、填写或提交网页。仅用于允许使用辅助工具的练习、模拟、复盘和学习场景；不要用于违反考试、竞赛或平台规则的实时答题。

## 一句话部署

如果 Agent 已获得用户授权，并且用户能提供自己的 `DEEPSEEK_API_KEY`：

```powershell
git clone https://github.com/zhuchengji1/AutoAnswer_ai.git
cd AutoAnswer_ai
.\setup.bat
# 让用户在 .env 中填入自己的 Key（不要打印 Key，不要提交 .env）
.\.venv\Scripts\python.exe verify_install.py
.\start.bat
```

`start.bat` 会打开桌面悬浮窗；需要用户在真实桌面会话中运行并完成窗口绑定。

## 环境要求

- Windows 10/11
- Python **3.10+**（本项目在 Python 3.14 上验证）
- 可以访问 https://platform.deepseek.com/ 获取 API Key
- Python 包可访问 PyPI（如果网络受限，请让用户先修复网络/代理）
- 首次 OCR 会下载或加载 RapidOCR/ONNX 依赖，之后可离线运行识别；模型推理仍然需要访问 DeepSeek API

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
2. 安装 `requirements.txt` 中的依赖；
3. 如果 `.env` 不存在，从 `.env.example` 复制一份（不会产生真实 Key）。

不要把包安装到全局 Python。后续所有命令使用：

```powershell
.\.venv\Scripts\python.exe
```

### 3. 配置 API Key

让用户自己编辑项目目录下的 `.env`：

```dotenv
DEEPSEEK_API_KEY=用户自己的Key
```

可选配置：

```dotenv
DEEPSEEK_BASE_URL=https://api.deepseek.com/v1
DEEPSEEK_MODEL=deepseek-chat
DEEPSEEK_ENABLE_SEARCH=false
```

或使用环境变量 `DEEPSEEK_API_KEY`、`DEEPSEEK_BASE_URL`、`DEEPSEEK_MODEL`。

**安全要求：**

- 不要打印、回显、截图或提交 API Key；
- 不要修改 `config.py` 硬编码 Key；
- `.env` 已在 `.gitignore` 中，提交前用 `git status` 确认它没有被暂存；
- 如果用户不能提供 Key，部署可以完成，但程序无法调用 DeepSeek；`verify_install.py` 会返回 2。

### 4. 验证安装

```powershell
.\.venv\Scripts\python.exe verify_install.py
```

预期：

- 依赖完整；
- 平台/版本满足；
- `DEEPSEEK_API_KEY: present (value hidden)`；
- 返回码 0。

这一步不会调用 API。

运行项目自带的离线测试（不调用真实 API）：

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe test_case_mode.py
.\.venv\Scripts\python.exe test_option_labels.py
.\.venv\Scripts\python.exe test_question_types.py
.\.venv\Scripts\python.exe test_overlay_long.py
.\.venv\Scripts\python.exe test_overlay_multi.py
.\.venv\Scripts\python.exe test_overlay_persist.py
```

预期每个脚本最终输出 `ALL PASS` 或 `PASS`。`test_real_api.py`、`test_subjective_api.py`、`test_ocr_local.py` 需要真实 API Key 或外部图片，不是离线冒烟测试。

### 5. 启动

```powershell
.\start.bat
```

程序启动后**默认暂停**，不会自动扫描。指导用户按以下顺序操作：

1. 打开真正的题目页（不是网站首页或答题卡）；
2. 把目标浏览器窗口置于前台，按 `Ctrl+Alt+B` 绑定窗口；
3. 按 `Ctrl+F2` 开始连续扫描；
4. 只想识别当前一次，可以按 `Ctrl+F3`；
5. 退出旧实例用 `Ctrl+Q`，再重新运行 `start.bat` 才会加载新代码。

在当前版本中，程序会：

- 用 OCR 识别当前窗口；
- 对选择题，按题号锚点最多采样 4 次（默认 temperature 全为 0）；
- 第 1 次结果先显示，随后继续请求第 2～4 次，第 4 次后汇总；
- 绿色区域显示 `选项字母 + 选项内容`；有票数分歧时，下方红色区域显示未选中的备选；
- 不会自动点击、填写或提交网页。

### 6. 验证运行（需要用户桌面）

Agent 若在无桌面会话中运行，无法验证悬浮窗/键鼠。此时：

- 完成 `verify_install.py` 和离线测试；
- 让用户双击 `start.bat`；
- 让用户确认能看到悬浮窗，并按 `Ctrl+Alt+B`、`Ctrl+F2` 测试；
- 如果用户看到网盘/浏览器首页被识别，先确认其已进入题目页并重新绑定窗口。

## 常见问题

### `Python environment not found`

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

低完整性进程的全局键盘钩子通常收不到普通浏览器里的按键，但悬浮窗和 OCR 仍能正常启动。

### `DEEPSEEK_API_KEY is missing`

让用户在项目目录的 `.env` 中填写自己的 Key。Agent 不应替用户生成、猜测或读取 Key。

### 无法连接 GitHub / PyPI

这是网络问题，不代表代码问题。先检查用户网络或代理；API Key 也不要放进聊天记录。

### 界面能启动但没有识别结果

确认：

- 当前是真正的题目页，不是首页、答题卡汇总页或题库列表；
- 浏览器窗口未被终端遮挡；
- 已按 `Ctrl+Alt+B` 重新绑定；
- 已按 `Ctrl+F2` 开始（默认不自动扫描）；
- 悬浮窗没有被其他窗口覆盖。

## 修改代码时的注意点

- 运行离线测试；至少通过 `test_case_mode.py`、`test_option_labels.py`、`test_question_types.py`。
- 不要提交：`.env`、`api_key.txt`、日志、`capture_region.json`、`window_target.json`、`overlay_position.json`、`case_state.json`。
- 默认配置是 `AUTO_START_SCANNING = False`、4 次同题采样、4 次 temperature 均为 0。不要为了“更快”擅自减少采样次数或改成更高温度，除非用户明确同意。
- 不加入浏览器自动点击/提交、验证码绕过、考试系统规避或任何绕过平台规则的功能。

## 文件入口

| 文件 | 用途 |
|---|---|
| `start.bat` | 启动桌面程序 |
| `setup.bat` | 创建 `.venv`、安装依赖、生成 `.env` |
| `verify_install.py` | 离线检查依赖和 Key 是否配置 |
| `main.py` | 主程序、截图循环、热键、结果调度 |
| `ocr_engine.py` | RapidOCR、水印清理、题号锚点、题目/选项解析 |
| `ai_solver.py` | DeepSeek 调用、提示词、采样汇总、案例模式 |
| `overlay.py` | PyQt5 半透明悬浮窗 |
| `config.py` | 配置项（API Key 从 `.env`/环境变量读取） |
| `README.md` | 完整使用说明 |

## Agent 完成清单

- [ ] 已运行 `setup.bat`
- [ ] 用户自己的 API Key 已通过 `.env` 或环境变量配置，且未打印/未提交
- [ ] `verify_install.py` 返回 0
- [ ] 离线测试通过
- [ ] 已让用户启动 `start.bat` 验证悬浮窗和窗口绑定
- [ ] 已确认不会把该工具用于违反考试/平台规则的场景
