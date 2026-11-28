"""Thin wrapper around the Gemini API (google-genai SDK).

Free tier facts (Nov 2026): Flash-Lite models give ~15 requests/min and ~500/day, full Flash only
~20/day, and Google Search grounding on Gemini 3+ is not included. So this client:
- never uses Gemini's search tool (our own code searches the web),
- prefers Flash-Lite models, falls back to Gemma / Flash,
- drops a model for the rest of the run when its daily quota is used up.
"""
import json
import logging
import os
import re
import time

from google import genai
from google.genai import types

log = logging.getLogger(__name__)

DEFAULT_MODELS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemma-4-31b-it", "gemini-3.5-flash"]


class Gemini:
    def __init__(self, api_key=None, models=None, delay=None):
        self.client = genai.Client(api_key=api_key or os.environ["GEMINI_API_KEY"])
        env_model = os.environ.get("GEMINI_MODEL", "").strip()
        found = discover_models(self.client)
        ordered = ([env_model] if env_model else []) + found + list(models or DEFAULT_MODELS)
        self.models = list(dict.fromkeys(m for m in ordered if m))
        log.info("Gemini models to try: %s", ", ".join(self.models[:5]))
        # Flash-Lite free tier ~15 requests/minute.
        self.delay = float(delay if delay is not None else os.environ.get("GEMINI_DELAY", 4.5))
        self.calls = 0
        self._last = 0.0

    def _wait(self):
        gap = time.time() - self._last
        if gap < self.delay:
            time.sleep(self.delay - gap)
        self._last = time.time()

    def _drop(self, model, why):
        if model in self.models and len(self.models) > 1:
            self.models.remove(model)
            log.warning("Skipping model %s for this run (%s)", model, why)

    def ask(self, prompt, temperature=0.4):
        cfg = types.GenerateContentConfig(temperature=temperature)
        last_err = None
        for model in list(self.models):
            for attempt in range(3):
                self._wait()
                try:
                    self.calls += 1
                    resp = self.client.models.generate_content(model=model, contents=prompt, config=cfg)
                    text = resp.text or ""
                    if text.strip():
                        return text
                    last_err = RuntimeError("empty response")
                except Exception as e:  # noqa: BLE001 - SDK raises several types
                    last_err = e
                    msg = str(e)
                    low = msg.lower()
                    if "404" in msg or "not_found" in low or "not supported" in low or "no longer available" in low:
                        self._drop(model, "not available")
                        break
                    if "429" in msg or "resource_exhausted" in low:
                        if "perday" in low.replace(" ", "") or "per day" in low or "limit: 0" in low:
                            self._drop(model, "daily quota used")
                            break
                        wait = 30 * (attempt + 1)
                    else:
                        wait = 5 * (attempt + 1)
                    log.warning("Gemini %s error (%s), retry in %ss", model, msg[:160], wait)
                    time.sleep(wait)
        raise RuntimeError(f"Gemini failed: {str(last_err)[:300]}")

    def ask_json(self, prompt, expect=list, temperature=0.4):
        text = self.ask(prompt, temperature=temperature)
        data = parse_json(text, expect)
        if data is None:
            fix = self.ask("Convert the following into valid JSON only, no prose, no code fences:\n\n" + text,
                           temperature=0)
            data = parse_json(fix, expect)
        if data is None:
            raise ValueError("Could not parse JSON from Gemini")
        return data


def _version(name):
    m = re.search(r"(?:gemini|gemma)-(\d+(?:\.\d+)?)", name)
    return float(m.group(1)) if m else 0.0


def discover_models(client):
    """Models this key can use for text, best free-tier choice first:
    stable Flash-Lite (newest first), then Gemma, then full Flash."""
    skip = ("image", "tts", "audio", "live", "embedding", "thinking", "exp", "robotics",
            "computer", "native", "transcribe", "latest", "nano", "e2b", "e4b")
    names = []
    try:
        for m in client.models.list():
            name = (m.name or "").replace("models/", "")
            actions = getattr(m, "supported_actions", None) or []
            if not (("gemini" in name and "flash" in name) or name.startswith("gemma-")):
                continue
            if any(s in name for s in skip) or (actions and "generateContent" not in actions):
                continue
            names.append(name)
    except Exception as e:  # noqa: BLE001
        log.warning("Could not list models: %s", str(e)[:120])
        return []

    def rank(n):
        tier = 0 if "lite" in n else (1 if n.startswith("gemma") else 2)
        return ("preview" in n, tier, -_version(n), len(n))

    return sorted(names, key=rank)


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
