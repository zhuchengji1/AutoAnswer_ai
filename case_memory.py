"""案例分析模式：跨轮状态记忆的持久化。"""
import json
import os
import re
from typing import Dict

STATE_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "case_state.json"
)


def normalize_task(text: str) -> str:
    """用于判断是否还是同一道题；忽略空白和常见标点。"""
    text = re.sub(r'\s+', '', text or '')
    return re.sub(r'[，。；、,.!！?？:：()（）\[\]【】"“”\'‘’]+', '', text)


def load_state() -> Dict:
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, OSError, ValueError):
        return {}


def save_state(final_task: str, current_round, total_rounds, state_text: str):
    if not final_task or not state_text:
        return
    data = {
        "final_task": final_task,
        "task_key": normalize_task(final_task),
        "last_round": current_round,
        "total_rounds": total_rounds,
        "state": state_text[:2000],
    }
    try:
        tmp_file = STATE_FILE + ".tmp"
        with open(tmp_file, "w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2)
        os.replace(tmp_file, STATE_FILE)
    except OSError:
        pass


def previous_state_for(final_task: str, current_round) -> str:
    """只复用同一最终任务、且不是回到更早轮次的状态。"""
    if not final_task or current_round == 1:
        return ""
    state = load_state()
    if not state:
        return ""
    if state.get("task_key") != normalize_task(final_task):
        return ""
    last_round = state.get("last_round")
    try:
        if current_round is not None and last_round is not None:
            if int(current_round) < int(last_round):
                return ""
    except (TypeError, ValueError):
        pass
    return str(state.get("state") or "")


def clear_state():
    try:
        os.remove(STATE_FILE)
    except OSError:
        pass
