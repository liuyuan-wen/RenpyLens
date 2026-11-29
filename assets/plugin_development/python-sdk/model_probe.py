"""Provider-specific reasoning controls for connection probes only."""

import re


def model_probe_payload(payload, protocol, model, profile="generic"):
    """Keep the selected model; disable reasoning only with its API's controls.

    Forced reasoning models retain a supported minimum effort where available.
    In particular, hiding reasoning output is not a way to disable inference.
    """
    payload = dict(payload)
    name = model.lower().rsplit("/", 1)[-1]
    disabled = {"type": "disabled"}
    if protocol == "builtin":
        # The translation-size cap can exhaust a forced-reasoning model's budget.
        payload.pop("max_tokens", None)

    if protocol == "gemini":
        thinking = None
        if name.startswith("gemini-2.5-flash") and "image" not in name:
            thinking = {"thinkingBudget": 0}
        elif name.startswith("gemini-2.5-pro"):
            thinking = {"thinkingBudget": 128}
        elif re.match(r"gemini-[3-9](?:[.-]|$)", name):
            minimal = re.match(r"gemini-3(?:\.0)?-flash|gemini-3\.1-flash-lite", name)
            thinking = {"thinkingLevel": "minimal" if minimal else "low"}
        if thinking is not None:
            payload["generationConfig"] = {
                **payload["generationConfig"],
                "thinkingConfig": {"includeThoughts": False, **thinking},
            }
        return payload

    if protocol == "anthropic":
        if any(part in name for part in ("mythos", "fable", "opus-5-5", "opus-5.5")):
            payload["thinking"] = {"type": "adaptive"}
            payload["output_config"] = {"effort": "low"}
            payload.pop("temperature", None)
        elif re.search(r"sonnet-5[.-]5", name):
            payload["thinking"] = {"type": "between_tools"}
            payload["output_config"] = {"effort": "low"}
            payload.pop("temperature", None)
        else:
            payload["thinking"] = disabled
            if re.search(r"(?:opus|haiku)-5", name):
                payload["output_config"] = {"effort": "low"}
        return payload

    if protocol == "zhipu":
        if name.startswith("glm-5.3"):
            payload["reasoning_effort"] = "low"
        else:
            payload["thinking"] = disabled
        return payload

    if protocol == "ollama":
        # This translator uses /v1/chat/completions, not native /api/chat's think.
        payload["reasoning_effort"] = "none"
        return payload

    if profile == "openrouter":
        payload["reasoning"] = {"enabled": False}
    elif profile in ("deepseek", "volcengine"):
        payload["thinking"] = disabled
    elif profile == "moonshot":
        if re.match(r"kimi-k2\.[5-9](?:[.-]|$)", name):
            payload["thinking"] = disabled
    elif profile == "minimax":
        if name == "minimax-m3":
            payload["thinking"] = disabled
        elif name.startswith("minimax-m3.1"):
            payload["reasoning_effort"] = "low"
    elif profile in ("alibaba", "siliconflow"):
        if not re.search(r"(?:r1|qwq|qvq|thinking)(?:[.:_-]|$)", name):
            payload["enable_thinking"] = False
    elif profile == "groq":
        if name.startswith("qwen3"):
            payload["reasoning_effort"] = "none"
        elif name.startswith("gpt-oss"):
            payload["reasoning_effort"] = "low"
    elif profile == "xai":
        if name.startswith("grok-3-mini") or re.match(r"grok-4\.[5-9]", name):
            payload["reasoning_effort"] = "low"
    elif profile in ("generic", "custom", "openai", "builtin"):
        gpt = re.match(r"gpt-(\d+)(?:\.(\d+))?(?:-|$)", name)
        if gpt and int(gpt[1]) >= 5 and "chat" not in name:
            version = (int(gpt[1]), int(gpt[2] or 0))
            if "pro" in name:
                payload.pop("temperature", None)
            elif "codex" in name:
                payload["reasoning_effort"] = "low"
                payload.pop("temperature", None)
            elif version >= (5, 1):
                payload["reasoning_effort"] = "none"
            else:
                payload["reasoning_effort"] = "minimal"
                payload.pop("temperature", None)
            payload.pop("max_tokens", None)
        elif re.match(r"o[134](?:-|$)", name):
            payload.pop("temperature", None)
            payload.pop("max_tokens", None)
            if name not in ("o1-mini", "o1-preview") and "pro" not in name:
                payload["reasoning_effort"] = "low"
        elif name.startswith("qwen3") and "thinking" not in name:
            payload["chat_template_kwargs"] = {"enable_thinking": False}
    return payload
