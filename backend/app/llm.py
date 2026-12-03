"""Thin Gemini client (REST, no SDK). Every call is optional: callers fall back to rules on any failure."""
import base64, json, os, time
import httpx

API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


def enabled() -> bool:
    return bool(os.getenv("GEMINI_API_KEY"))


def _models():
    """Model preference order.

    The full-size flash models return 503 under load and the 2.5 family is now
    404 for new API keys, so the chain is lite models that stay responsive.
    _call() walks this list on any failure, so a busy model costs one retry.
    """
    primary = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    out = []
    for m in [primary, "gemini-flash-lite-latest", "gemini-3.1-flash-lite"]:
        if m and m not in out:
            out.append(m)
    return out


def _call(parts, json_mode: bool, timeout=40):
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY not set")
    body = {"contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"temperature": 0.1}}
    if json_mode:
        body["generationConfig"]["responseMimeType"] = "application/json"
    last_err = None
    for model in _models():
        try:
            t0 = time.time()
            r = httpx.post(API.format(model=model), params={"key": key}, json=body, timeout=timeout)
            if r.status_code == 404:
                last_err = f"model {model} not found"; continue
            r.raise_for_status()
            data = r.json()
            text = "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
            return text, model, int((time.time() - t0) * 1000)
        except Exception as e:  # network, quota, schema
            last_err = str(e)[:200]
    raise RuntimeError(last_err or "Gemini call failed")


def gemini_json(prompt: str, image_png: bytes | None = None):
    parts = [{"text": prompt}]
    if image_png:
        parts.append({"inline_data": {"mime_type": "image/png", "data": base64.b64encode(image_png).decode()}})
    text, model, ms = _call(parts, json_mode=True)
    text = text.strip().removeprefix("```json").removesuffix("```").strip()
    return json.loads(text), model, ms


def gemini_text(prompt: str):
    return _call([{"text": prompt}], json_mode=False)
