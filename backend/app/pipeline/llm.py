from __future__ import annotations

import importlib.util
import json
import re
import threading
from typing import Any, Optional

from ..config import AVAILABLE_LLM_MODELS, DEFAULT_LLM_MODEL

_LLM_LOCK = threading.Lock()
_LOADED_MODELS: dict[str, tuple[Any, Any]] = {}


def is_llm_available() -> bool:
    """Return True if mlx_lm is installed in the current Python environment."""
    return importlib.util.find_spec("mlx_lm") is not None


def _get_model(model_id: str) -> tuple[Any, Any]:
    with _LLM_LOCK:
        if model_id not in _LOADED_MODELS:
            from mlx_lm import load

            model, tokenizer = load(model_id)
            _LOADED_MODELS[model_id] = (model, tokenizer)
        return _LOADED_MODELS[model_id]


def parse_llm_json(raw_text: str) -> tuple[Optional[float], Optional[str], Optional[list[str]]]:
    """Extract score, title, and hashtags from raw model output (handles fences & extra prose)."""
    if not raw_text:
        return None, None, None

    cleaned = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        candidate = fence_match.group(1)
    else:
        brace_match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        candidate = brace_match.group(0) if brace_match else cleaned

    try:
        parsed = json.loads(candidate)
    except Exception:
        return None, None, None

    if not isinstance(parsed, dict):
        return None, None, None

    score: Optional[float] = None
    if "score" in parsed:
        try:
            score = max(0.0, min(1.0, float(parsed["score"])))
        except (TypeError, ValueError):
            score = None

    title_raw = str(parsed.get("title", "")).strip()
    title = title_raw[:70] if title_raw else None

    clean_tags: Optional[list[str]] = None
    tags = parsed.get("hashtags")
    if isinstance(tags, list):
        formatted = []
        for t in tags[:5]:
            s = str(t).strip()
            if not s:
                continue
            formatted.append(s if s.startswith("#") else f"#{s.lstrip('#')}")
        if formatted:
            clean_tags = formatted

    return score, title, clean_tags


def score_clip_with_gemma(
    transcript: str,
    model_id: str = DEFAULT_LLM_MODEL,
) -> tuple[Optional[float], Optional[str], Optional[list[str]]]:
    """Run local Gemma via Apple MLX to score clip virality and generate title + hashtags."""
    if not transcript.strip() or not is_llm_available():
        return None, None, None

    chosen_model = model_id if model_id in AVAILABLE_LLM_MODELS else DEFAULT_LLM_MODEL
    prompt = (
        "You rate gaming livestream clip transcripts for YouTube Shorts and TikTok virality.\n"
        "Respond ONLY with valid JSON and nothing else:\n"
        '{"score": <float 0.0 to 1.0>, "title": "<punchy max 60 char title>", "hashtags": ["#Shorts", "#Gaming", "#Clips"]}\n\n'
        f"Transcript:\n{transcript[:800]}"
    )

    try:
        from mlx_lm import generate

        model, tokenizer = _get_model(chosen_model)
        if getattr(tokenizer, "chat_template", None):
            formatted_prompt = tokenizer.apply_chat_template(
                [{"role": "user", "content": prompt}],
                tokenize=False,
                add_generation_prompt=True,
            )
        else:
            formatted_prompt = prompt

        raw_output = generate(
            model,
            tokenizer,
            prompt=formatted_prompt,
            max_tokens=160,
            verbose=False,
        )
        return parse_llm_json(raw_output)
    except Exception:
        return None, None, None
