"""Thin wrapper around the Gemini API (google-genai SDK) with retries,
model fallback and tolerant JSON parsing."""
import json
import logging
import os
import re
import time

from google import genai
from google.genai import types

log = logging.getLogger(__name__)

DEFAULT_MODELS = ["gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-flash-latest"]


class Gemini:
    def __init__(self, api_key=None, models=None, delay=None):
        self.client = genai.Client(api_key=api_key or os.environ["GEMINI_API_KEY"])
        env_model = os.environ.get("GEMINI_MODEL", "").strip()
        found = discover_models(self.client)
        log.info("Gemini models to try: %s", ", ".join(found[:4]) or "defaults")
        ordered = ([env_model] if env_model else []) + found + list(models or DEFAULT_MODELS)
        self.models = list(dict.fromkeys(m for m in ordered if m))
        # Free tier is ~10 requests/minute, so wait between calls.
        self.delay = float(delay if delay is not None else os.environ.get("GEMINI_DELAY", 7))
        self.calls = 0
        self._last = 0.0

    def _wait(self):
        gap = time.time() - self._last
        if gap < self.delay:
            time.sleep(self.delay - gap)
        self._last = time.time()

    def ask(self, prompt, search=False, temperature=0.4):
        """Return the model's text answer. search=True turns on Google Search grounding."""
        tools = [types.Tool(google_search=types.GoogleSearch())] if search else None
        cfg = types.GenerateContentConfig(tools=tools, temperature=temperature)
        last_err = None
        for model in list(self.models):
            for attempt in range(4):
                self._wait()
                try:
                    self.calls += 1
                    resp = self.client.models.generate_content(model=model, contents=prompt, config=cfg)
                    text = resp.text or ""
                    if text.strip():
                        if self.models[0] != model:  # remember the model that works
                            self.models.remove(model)
                            self.models.insert(0, model)
                        return text
                    last_err = RuntimeError("empty response")
                except Exception as e:  # noqa: BLE001 - SDK raises several types
                    last_err = e
                    msg = str(e)
                    if "404" in msg or "not found" in msg.lower() or "not supported" in msg.lower():
                        log.warning("Model %s unavailable, trying next", model)
                        if model in self.models and len(self.models) > 1:
                            self.models.remove(model)  # don't waste calls on it again
                        break
                    wait = 20 * (attempt + 1) if ("429" in msg or "RESOURCE_EXHAUSTED" in msg) else 5 * (attempt + 1)
                    log.warning("Gemini error (%s), retry in %ss", msg[:120], wait)
                    time.sleep(wait)
        raise RuntimeError(f"Gemini failed: {last_err}")

    def ask_json(self, prompt, search=False, expect=list, temperature=0.4):
        text = self.ask(prompt, search=search, temperature=temperature)
        data = parse_json(text, expect)
        if data is None:
            # one repair attempt without search
            fix = self.ask(
                "Convert the following into valid JSON only, no prose, no code fences:\n\n" + text,
                search=False, temperature=0,
            )
            data = parse_json(fix, expect)
        if data is None:
            raise ValueError("Could not parse JSON from Gemini")
        return data


def _version(name):
    m = re.search(r"gemini-(\d+(?:\.\d+)?)", name)
    return float(m.group(1)) if m else 0.0


def discover_models(client):
    """Ask the API which Flash text models this key can use, newest first.
    Stable models before previews, full Flash before Flash-Lite."""
    skip = ("image", "tts", "audio", "live", "embedding", "thinking", "exp", "robotics", "computer", "native")
    names = []
    try:
        for m in client.models.list():
            name = (m.name or "").replace("models/", "")
            actions = getattr(m, "supported_actions", None) or []
            if "flash" not in name or any(s in name for s in skip):
                continue
            if actions and "generateContent" not in actions:
                continue
            names.append(name)
    except Exception as e:  # noqa: BLE001
        log.warning("Could not list models: %s", str(e)[:120])
        return []
    names = [n for n in names if "latest" not in n]
    names.sort(key=lambda n: ("preview" in n, "lite" in n, -_version(n), len(n)))
    return names


def parse_json(text, expect=list):
    if not text:
        return None
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    candidates = [fence.group(1)] if fence else []
    opener, closer = ("[", "]") if expect is list else ("{", "}")
    start, end = text.find(opener), text.rfind(closer)
    if start != -1 and end > start:
        candidates.append(text[start:end + 1])
    candidates.append(text)
    for c in candidates:
        try:
            data = json.loads(c)
        except (json.JSONDecodeError, TypeError):
            continue
        if expect is list and isinstance(data, dict):
            for v in data.values():
                if isinstance(v, list):
                    return v
            return [data]
        if isinstance(data, expect):
            return data
    return None
