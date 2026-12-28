from agent import context


def result(call_id, text):
    return {"type": "function_result", "call_id": call_id, "name": "read_page", "result": text}


def test_short_task_is_left_alone():
    steps = [result(str(i), "short") for i in range(10)]

    assert context.clear_old_results(steps) == steps


def test_long_task_clears_only_the_old_results():
    question = {"type": "user_input", "content": [{"type": "text", "text": "Compare them"}]}
    results = [result(str(i), str(i) * 20_000) for i in range(6)]
    steps = [question, *results]

    assert context.clear_old_results(steps) == [
        question,
        *[{**step, "result": context.CLEARED} for step in results[:3]],
        *results[3:],
    ]
    assert all(step["result"] != context.CLEARED for step in results)


def test_long_history_summarises_only_old_messages():
    history = [{"role": "user", "text": f"{i} " * 10_000} for i in range(10)]

    def summarise(old):
        assert old == history[:4]
        return "Four earlier messages."

    assert context.shorten_history(history, summarise) == [
        {"role": "user", "text": "Summary of our conversation so far:\nFour earlier messages."},
        *history[-6:],
    ]


def test_short_history_never_calls_the_model():
    def summarise(old):
        raise AssertionError("Short history should be passed through")

    history = [{"role": "user", "text": "Hi"}] * 10
    assert context.shorten_history(history, summarise) == history


def test_empty_summary_preserves_history():
    history = [{"role": "user", "text": "More text " * 10_000}] * 7

    assert context.shorten_history(history, lambda old: " ") == history
