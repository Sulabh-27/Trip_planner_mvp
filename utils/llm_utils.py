"""
Async OpenAI helper for openai>=1.0.0

Usage:
    from utils.llm_utils import call_llm
    result = await call_llm(prompt)  # result is a dict (parsed JSON) or {'result': '<text>'}

Requirements:
    pip install openai python-dotenv
    Set OPENAI_API_KEY in your environment or in a .env file at project root.

Notes:
- model default is taken from OPENAI_MODEL env var or 'gpt-4o' by default; change as needed.
- This helper expects the new OpenAI 1.x interface; if you have the old 0.28 client, either upgrade or pin to 0.28.
"""

from __future__ import annotations
import os
import json
import re
from typing import Any, Dict, Optional
from dotenv import load_dotenv

# Load .env (if present)
load_dotenv()

# Lazy import of new OpenAI async client for clearer error messages when missing
_async_client_singleton = None

def _ensure_async_client():
    global _async_client_singleton
    if _async_client_singleton is None:
        try:
            from openai import AsyncOpenAI
        except Exception as exc:
            raise RuntimeError(
                "The 'openai' package with AsyncOpenAI is required (openai>=1.0.0). "
                "Install it with: pip install --upgrade openai\n"
                f"Original import error: {exc}"
            )
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            # don't raise here; allow calling code to decide, but provide helpful guidance
            raise RuntimeError(
                "OPENAI_API_KEY not set in environment. Set it as an environment variable "
                "or place it in a .env file (OPENAI_API_KEY=sk-...)."
            )
        # create client with provided key
        _async_client_singleton = AsyncOpenAI(api_key=api_key)

    return _async_client_singleton

# Default model (override by setting OPENAI_MODEL env var)
DEFAULT_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o")

async def _acreate_chat_completion(messages: list, model: str = DEFAULT_MODEL, temperature: float = 0.0, max_tokens: int = 1200) -> str:
    """
    Use the new AsyncOpenAI client to create a chat completion and return the text content.
    """
    client = _ensure_async_client()

    # call new-style API: client.chat.completions.create(...)
    try:
        response = await client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens
        )
    except Exception as e:
        # bubble up with clear message
        raise RuntimeError(f"OpenAI API call failed: {e}")

    # response.choices[0].message.content is expected shape
    try:
        # support both dict-like and attribute-like responses
        choices = getattr(response, "choices", None) or response.get("choices", [])
        if not choices:
            return ""
        first = choices[0]
        # first may be dict or object
        message = first.get("message") if isinstance(first, dict) else getattr(first, "message", None)
        if not message:
            # fallback to older 'text' field
            text_val = first.get("text") if isinstance(first, dict) else str(first)
            return text_val or ""
        # message may be dict-like
        content = message.get("content") if isinstance(message, dict) else getattr(message, "content", None)
        return content or ""
    except Exception:
        # Fallback: stringify whole response
        try:
            return json.dumps(response, default=str)
        except Exception:
            return str(response)

async def call_llm(prompt: str, interactive: bool = False, model: Optional[str] = None, temperature: float = 0.0) -> Dict[str, Any]:
    """
    Call the LLM with the given prompt.

    Args:
        prompt: User prompt text (string).
        interactive: If True, will ask user input() and append it to the prompt (useful for dev).
        model: Optional model override (string).
        temperature: Sampling temperature.

    Returns:
        dict: If the model returned JSON, returns the parsed dict.
              Else returns {"result": "<raw-text>"}.
    Raises:
        RuntimeError: for missing API key, missing client, or API errors.
    """
    if interactive:
        # synchronous input is fine for local dev; keep simple
        user_input = input("User: ")
        prompt = prompt + "\n\nUser response: " + user_input

    model_name = model or DEFAULT_MODEL

    # Provide a system instruction to encourage JSON-only responses when requested
    messages = [
        {"role": "system", "content": "You are a helpful assistant. When asked to return JSON, return JSON only and nothing else."},
        {"role": "user", "content": prompt}
    ]

    # Call API
    text = await _acreate_chat_completion(messages, model=model_name, temperature=temperature)

    # Try strict JSON parse
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
        # If it's a list or scalar, return under 'result'
        return {"result": parsed}
    except Exception:
        pass

    # If not strict JSON, try to find the first JSON object/array embedded in the text
    m = re.search(r"(\{[\s\S]*?\}|\[[\s\S]*?\])", text)
    if m:
        candidate = m.group(1)
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
            return {"result": parsed}
        except Exception:
            # fall through to raw text
            pass

    # Last resort: return raw text
    return {"result": text}