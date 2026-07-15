from __future__ import annotations

import json
from typing import Any
from urllib import error, request


OLLAMA_GENERATE_URL = "http://127.0.0.1:11434/api/generate"
DEFAULT_MODEL = "qwen2.5:7b"
DEFAULT_TIMEOUT = 120


class LocalLLMError(RuntimeError):
    """Raised when local Ollama request fails."""


def generate_text(
    prompt: str,
    model: str = DEFAULT_MODEL,
    timeout: int = DEFAULT_TIMEOUT,
    url: str = OLLAMA_GENERATE_URL,
) -> str:
    """
    Call local Ollama generate API and return plain text response.

    Args:
        prompt: User prompt text.
        model: Ollama model name, e.g. 'qwen2.5:7b'.
        timeout: Request timeout in seconds.
        url: Ollama generate API URL.

    Returns:
        Model response text.

    Raises:
        ValueError: If prompt is empty.
        LocalLLMError: If request fails or response is malformed.
    """
    if not prompt or not prompt.strip():
        raise ValueError("prompt 不能为空。")

    payload: dict[str, Any] = {
        "model": model,
        "prompt": prompt,
        "stream": False,
    }

    data = json.dumps(payload).encode("utf-8")
    req = request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
    except error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", errors="ignore")
        except Exception:
            pass
        raise LocalLLMError(
            f"Ollama HTTPError: status={e.code}, reason={e.reason}, body={body}"
        ) from e
    except error.URLError as e:
        raise LocalLLMError(
            "Ollama URLError: "
            f"{e}. 请检查：1) SSH 隧道是否开启；2) ollama serve 是否在 M1 上运行。"
        ) from e
    except Exception as e:
        raise LocalLLMError(f"Ollama 请求失败: {e}") from e

    try:
        result = json.loads(raw)
    except json.JSONDecodeError as e:
        raise LocalLLMError(f"Ollama 返回的不是合法 JSON: {raw}") from e

    text = result.get("response")
    if not isinstance(text, str):
        raise LocalLLMError(f"Ollama 返回缺少 response 字段: {result}")

    return text.strip()


def generate_plain_explainer(
    *,
    company_name: str,
    price: str,
    pe_ttm: str,
    tag_reason: str,
    risk: str,
    action_hint: str,
    model: str = "qwen2.5:7b",
) -> str:
    prompt = f"""
你是 A 股基本面研究助手。请把下面这家公司的当前状态，改写成一段给普通投资者看的“大白话解释”。

你的任务不是重复原文，也不是补充你自己猜测的内容，而是把已给信息翻译成人话。

硬性要求：
1. 只写 1 段，100~160 字。
2. 语言朴素、具体，像“研究备忘录”，不要像宣传文案。
3. 只回答三件事：
   - 这家公司现在大概属于什么类型；
   - 为什么目前更适合观察/跟踪，而不是直接重仓；
   - 接下来最该盯的 1~2 个变化信号。
4. 只能基于已给信息改写，不得自行补充未提供的事实或判断。
5. 禁止输出以下类型的内容：
   - 复述股价、PE 数字；
   - “整体表现不错”“值得关注”“前景很好”这类空话；
   - 没有依据的推断，例如“现金流不稳定”“利润增长难持续”等，如果输入里没明确给出，就不要写。
6. 不要输出标题，不要分点，不要 markdown，不要使用引号。
7. 如果信息不足，就保守表达，宁可少说，也不要编。

请尽量用下面这种结构组织语言，但不要分点输出：
先说“它更像什么类型的公司”，
再说“为什么现在先观察、不直接重仓”，
最后说“下一步最该盯什么变化”。

公司名：{company_name}
当前价格：{price}
PE(TTM)：{pe_ttm}
标签理由：{tag_reason}
主要风险：{risk}
动作建议：{action_hint}
""".strip()

    return generate_text(prompt=prompt, model=model)


def main() -> None:
    prompt = "请用大白话解释什么是自由现金流，控制在120字内。"
    print(generate_text(prompt))


if __name__ == "__main__":
    main()
