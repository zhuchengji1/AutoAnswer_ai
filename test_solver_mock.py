"""验证 DeepSeekSolver 到 OpenAI 兼容接口的调用与答案解析。"""
import json

from ai_solver import DeepSeekSolver

question_data = {
    "question": "下列哪一项属于可再生能源？",
    "options": {"A": "煤炭", "B": "风能", "C": "石油", "D": "天然气"},
    "question_type": "choice",
    "raw_text": "下列哪一项属于可再生能源？\nA. 煤炭\nB. 风能\nC. 石油\nD. 天然气",
    "is_valid": True,
}

solver = DeepSeekSolver(
    api_key="mock-key",
    base_url="http://127.0.0.1:8766/v1",
    model="mock-model",
    enable_search=False,
)
print(json.dumps(solver.solve(question_data), ensure_ascii=False, indent=2))
