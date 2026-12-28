import json
from collections.abc import Callable

MAX_TOKENS = 20_000
KEEP_RESULTS = 3
KEEP_MESSAGES = 6

CLEARED = "(Cleared to save space. Use the tool again if you still need this.)"


def estimate_tokens(data: list[dict]) -> int:
    # English text averages roughly four characters per token.
    return len(json.dumps(data, ensure_ascii=False)) // 4


def clear_old_results(steps: list[dict]) -> list[dict]:
    if estimate_tokens(steps) <= MAX_TOKENS:
        return steps
    results = [i for i, step in enumerate(steps) if step["type"] == "function_result"]
    old = set(results[:-KEEP_RESULTS])
    # Keep each result step and its call ID so it still matches its tool call.
    return [
        {**step, "result": CLEARED} if i in old else step for i, step in enumerate(steps)
    ]


def shorten_history(history: list[dict], summarise: Callable[[list[dict]], str]) -> list[dict]:
    if len(history) <= KEEP_MESSAGES or estimate_tokens(history) <= MAX_TOKENS:
        return history
    old, recent = history[:-KEEP_MESSAGES], history[-KEEP_MESSAGES:]
    summary = summarise(old).strip()
    if not summary:
        return history
    return [{"role": "user", "text": f"Summary of our conversation so far:\n{summary}"}, *recent]
