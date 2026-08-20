#!/usr/bin/env python3
"""Shared Gemini consult runner.

Extracted from consult_capability_design.py, which carried the runner and a
500-line prompt in one file. The behavioural work needs FIVE consults -- one
whole-picture and one per blocked feature -- and copying the runner five times
is how the model list drifts and one consult quietly runs on a worse model.

Convention (memory: gemini-consult-convention), all enforced here so a caller
cannot forget one:
  * maxOutputTokens = 65536. A small budget truncated a scaling consult
    mid-answer and wasted it.
  * finishReason is LOGGED and written into the saved file. MAX_TOKENS means
    the answer was cut off and the consult is not trustworthy as a whole.
  * runaway guard: 2.5-flash is repetition-loop-prone on long prompts and once
    produced 1.68MB of garbage. Anything over RUNAWAY_CHARS falls to the next
    model rather than being saved.
  * model chain: 3.7-flash first. 3.6-flash is DELIBERATELY absent -- it
    returns API_KEY_INVALID on this key.

Usage:
    from consult_gemini import consult
    consult(topic="behavioural-whole", prompt=PROMPT)
"""
import json
import os
import pathlib
import sys
import urllib.error
import urllib.request

KEYS_JSON = os.path.expanduser("~/Documents/projects/shrutam-website/safety/keys.json")
MODELS = ["gemini-3.7-flash", "gemini-3.5-flash", "gemini-flash-latest", "gemini-2.5-flash"]
MAX_OUTPUT_TOKENS = 65536
RUNAWAY_CHARS = 250_000
CONSULTS = pathlib.Path(__file__).resolve().parents[1] / "docs" / "CONSULTS"


def load_keys() -> list[str]:
    """Keys come ONLY from keys.json or the environment. Never hardcode secrets."""
    keys = []
    env = os.environ.get("GOOGLE_AI_API_KEY")
    if env:
        keys.append(env)
    try:
        with open(KEYS_JSON) as f:
            d = json.load(f)
        for k in ("GOOGLE_AI_API_KEY", "GOOGLE_AI_API_KEY_2", "GEMINI_API_KEY"):
            v = d.get(k)
            if isinstance(v, str) and v:
                keys.append(v)
        pool = d.get("GOOGLE_AI_API_KEYS")
        if isinstance(pool, str):
            pool = [p.strip() for p in pool.split(",")]
        if isinstance(pool, list):
            keys.extend([p for p in pool if isinstance(p, str) and p])
    except Exception as e:
        print(f"[warn] keys.json unreadable: {e}", file=sys.stderr)
    seen, out = set(), []
    for k in keys:
        if k not in seen:
            seen.add(k)
            out.append(k)
    if not out:
        raise SystemExit("no API key found in env or keys.json")
    print(f"[info] loaded {len(out)} key(s)", file=sys.stderr)
    return out


def _ask(model: str, key: str, prompt: str) -> tuple[str, str]:
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent?key={key}"
    )
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "maxOutputTokens": MAX_OUTPUT_TOKENS,
            "temperature": 0.6,
        },
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=900) as r:
        payload = json.loads(r.read().decode())
    cand = (payload.get("candidates") or [{}])[0]
    finish = cand.get("finishReason", "?")
    parts = cand.get("content", {}).get("parts") or []
    return "".join(p.get("text", "") for p in parts), finish


def consult(topic: str, prompt: str, date: str = "2026-08-20") -> int:
    """Run one consult across the model/key matrix and save the first good answer."""
    keys = load_keys()
    out_path = CONSULTS / f"{date}_{topic}.md"
    print(f"[info] prompt is {len(prompt):,} chars", file=sys.stderr)

    for model in MODELS:
        for i, key in enumerate(keys, 1):
            try:
                txt, finish = _ask(model, key, prompt)
            except urllib.error.HTTPError as e:
                detail = e.read().decode()[:200]
                print(f"[warn] {model} key#{i}: HTTP {e.code} {detail}", file=sys.stderr)
                continue
            except Exception as e:
                print(f"[warn] {model} key#{i}: {e!r}", file=sys.stderr)
                continue

            if not txt or len(txt) > RUNAWAY_CHARS:
                print(
                    f"[warn] {model}: len={len(txt)} finish={finish} -> next model",
                    file=sys.stderr,
                )
                break

            print(
                f"[ok] {model} key#{i}: {len(txt):,} chars, finishReason={finish}",
                file=sys.stderr,
            )
            if finish == "MAX_TOKENS":
                print(
                    "[warn] TRUNCATED -- the tail of this answer is missing",
                    file=sys.stderr,
                )
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(
                f"# Gemini consult — {topic}\n\n"
                f"**Model:** `{model}` · **finishReason:** `{finish}` · "
                f"**{len(txt):,} chars** · {date}\n\n"
                f"> ⚠️ An LLM consult is an OPINION, not evidence. The last one got "
                f"three of four claims about this codebase wrong — including one whose "
                f"proposed fix would have emptied every catalogue. Verify every claim "
                f"against the code before acting on it.\n\n---\n\n{txt}\n"
            )
            print(f"[saved] {out_path}", file=sys.stderr)
            return 0

    print("[fail] no model/key combination produced a usable answer", file=sys.stderr)
    return 1
