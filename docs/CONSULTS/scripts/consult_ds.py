#!/usr/bin/env python3
"""DeepSeek consult runner. HARD RULE: non-thinking mode, deepseek-v4-flash for long output.
Keys read ONLY from env or keys.json — never hardcoded.
Usage: consult_ds.py <prompt_file> <output_md>
"""
import json, os, sys, time, urllib.request, urllib.error, pathlib

KEYS_JSON = os.path.expanduser("~/Documents/projects/shrutam-website/safety/keys.json")
BASE = "https://api.deepseek.com/v1/chat/completions"
MODELS = ["deepseek-v4-flash", "deepseek-v4-pro"]   # flash first: pro times out on long gens
MAX_TOKENS = 16384
RUNAWAY_CHARS = 250_000


def load_key():
    k = os.environ.get("DEEPSEEK_API_KEY")
    if k:
        return k
    try:
        with open(KEYS_JSON) as f:
            d = json.load(f)
        if d.get("DEEPSEEK_API_KEY"):
            return d["DEEPSEEK_API_KEY"]
    except Exception as e:
        print(f"[warn] keys.json unreadable: {e}", file=sys.stderr)
    raise SystemExit("no DEEPSEEK_API_KEY in env or keys.json")


def main():
    if len(sys.argv) < 3:
        raise SystemExit("usage: consult_ds.py <prompt_file> <output_md>")
    prompt = pathlib.Path(sys.argv[1]).read_text()
    out_path = pathlib.Path(sys.argv[2])
    key = load_key()
    print(f"[info] prompt chars = {len(prompt)}", file=sys.stderr)

    for model in MODELS:
        body = json.dumps({
            "model": model,
            "thinking": {"type": "disabled"},   # STRUCT not bool — thinking is the default
            "max_tokens": MAX_TOKENS,
            "temperature": 0.4,
            "messages": [{"role": "user", "content": prompt}],
        }).encode()
        req = urllib.request.Request(BASE, data=body, headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {key}",
        })
        try:
            t0 = time.time()
            with urllib.request.urlopen(req, timeout=900) as r:
                data = json.load(r)
        except urllib.error.HTTPError as e:
            print(f"[warn] {model} HTTP {e.code}: {e.read().decode()[:300]}", file=sys.stderr)
            continue
        except Exception as e:
            print(f"[warn] {model} error: {e}", file=sys.stderr)
            continue

        ch = (data.get("choices") or [{}])[0]
        txt = (ch.get("message") or {}).get("content", "") or ""
        fr = ch.get("finish_reason")
        usage = data.get("usage", {})
        print(f"[info] model={model} finish_reason={fr} chars={len(txt)} "
              f"usage={usage} elapsed={time.time()-t0:.1f}s", file=sys.stderr)

        if not txt or len(txt) > RUNAWAY_CHARS:
            print(f"[warn] empty/runaway ({len(txt)}) -> next model", file=sys.stderr)
            continue
        if fr == "length":
            print("[warn] TRUNCATED at max_tokens — flag to user", file=sys.stderr)

        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            f"# DeepSeek consult\n\n- Date: 2026-08-11\n- Model: {model} (non-thinking)\n"
            f"- finish_reason: {fr}\n- Output chars: {len(txt)}\n- Usage: {usage}\n\n---\n\n{txt}\n"
        )
        print(f"[ok] saved -> {out_path}", file=sys.stderr)
        print(txt)
        return 0
    print("[fail] all models exhausted", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
