"""模型输出里的 JSON 提取（统一收口）

2026-12-04 事故：一次「一只橘猫」的文本任务直接 FAILED，日志只有一句
`TaskRouter返回为空计划` —— 表面像模型没拆解，实际是平台侧的
deepseek-ai/DeepSeek-V3 开始先吐一段思维链再给 JSON：

    **检查是否需要拆解子任务：**
    ...
    </think>
    {"intent": "single_text", "subtasks": [...]}

`json.loads(整段)` 因此必崩，而崩溃点被 except 吞成"空计划"，
整条链路在最开头就死掉，却看不出任何模型报错。这类"模型侧话术漂移"
（思维链外泄、Markdown 围栏、前后寒暄）会反复出现，所以统一在这里兜住：

- strip_reasoning : 丢掉 <think>...</think>（含只有闭标签的残段）
- extract_json_object : 从任意文本里按括号配平抠出第一个完整 JSON 对象

调用方拿到干净的 JSON 字符串再 json.loads，解析失败才算真失败。
"""
import json
import re
from typing import Optional

# 思维链标签：平台/模型不同时期的写法都覆盖一遍
_REASONING_BLOCK_RE = re.compile(
    r"<think(?:ing|er)?>.*?</think(?:ing|er)?>", re.S | re.I)
_REASONING_CLOSE_RE = re.compile(r"</think(?:ing|er)?>", re.I)


def strip_reasoning(text: str) -> str:
    """剥掉思维链片段，只留"正文"。

    兼容三种形态：
      1. 成对的 <think>...</think>；
      2. 只有收尾标签的残段（开头被截断，如本次事故现场：思维链没有开标签）；
      3. 完全无标签（原样返回）。
    """
    if not text:
        return ""
    out = _REASONING_BLOCK_RE.sub("", text)
    # 孤立的收尾标签：说明前面整段都是思维链，正文从其之后开始
    closes = list(_REASONING_CLOSE_RE.finditer(out))
    if closes:
        out = out[closes[-1].end():]
    return out.strip()


def extract_json_object(text: str) -> Optional[str]:
    """按花括号配平抠出第一个完整 JSON 对象（字符串内的括号不计数）。

    比 `text[find("{"): rfind("}")+1]` 稳：思维链里常常夹着示例 JSON，
    直接首尾一切会把示例和正文粘成一个非法片段。
    """
    if not text:
        return None
    start = text.find("{")
    while start != -1:
        depth = 0
        in_string = False
        escaped = False
        for i in range(start, len(text)):
            ch = text[i]
            if in_string:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == '"':
                    in_string = False
                continue
            if ch == '"':
                in_string = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return text[start:i + 1]
        # 这个 "{" 配不平（被截断），换下一个起点再试
        start = text.find("{", start + 1)
    return None


def load_json_from_text(text: str):
    """strip → extract → json.loads 的一步到位封装；失败返回 None"""
    candidate = extract_json_object(strip_reasoning(text))
    if candidate is None:
        return None
    try:
        return json.loads(candidate)
    except (ValueError, TypeError):
        return None
