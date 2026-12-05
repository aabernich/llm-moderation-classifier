"""LLM classifier: Claude + the written moderation policy in policy.md.

For each comment in a split, asks Claude for a structured verdict
{label, confidence, reason} and writes results/predictions_<name>_<split>.csv
in the shared output contract. Claude's reasons go to a side file
(results/predictions_<name>_<split>_reasons.csv) for the failure analysis.

Every response is cached on disk under cache/, keyed by (model, policy hash,
effort, max_tokens, text), so reruns are free. Refusals, truncated answers and
unparseable answers get a blank pred_label, which eval.py counts as "sent to
human review".

Usage:
    python src/llm_classifier.py --split dev --limit 5     # smoke test, 5 calls
    python src/llm_classifier.py --split dev               # 200 calls
    python src/llm_classifier.py --split dev --effort medium
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path
from typing import Literal

import anthropic
import pandas as pd
from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError

ROOT = Path(__file__).resolve().parent.parent
SPLITS_DIR = ROOT / "data" / "splits"
RESULTS_DIR = ROOT / "results"
CACHE_DIR = ROOT / "cache"
POLICY_PATH = ROOT / "policy.md"

MODEL = "claude-haiku-5-5"
# USD per 1M tokens for claude-haiku-5-5 (prompts <= 100K tokens). Re-check
# https://platform.claude.com/docs/en/about-claude/pricing before quoting costs.
PRICE_INPUT = 0.10
PRICE_OUTPUT = 0.50
CACHE_WRITE_MULT = 1.25  # 5-minute prompt-cache write
CACHE_READ_MULT = 0.10   # prompt-cache read


class Verdict(BaseModel):
    """The structured answer Claude must return (enforced by structured outputs)."""

    label: Literal["toxic", "not_toxic"]
    confidence: float
    reason: str


# JSON schema sent as output_config.format, so the API constrains Claude's answer
# to exactly these fields. Verdict (above) re-validates it on our side.
VERDICT_SCHEMA = {
    "type": "object",
    "properties": {
        "label": {"type": "string", "enum": ["toxic", "not_toxic"]},
        "confidence": {"type": "number"},
        "reason": {"type": "string"},
    },
    "required": ["label", "confidence", "reason"],
    "additionalProperties": False,
}


def cost_usd(usage: dict) -> float:
    """Dollar cost of one call. Thinking tokens are billed as output and are already in output_tokens."""
    input_cost = (
        usage["input_tokens"]
        + CACHE_WRITE_MULT * usage["cache_creation_input_tokens"]
        + CACHE_READ_MULT * usage["cache_read_input_tokens"]
    ) * PRICE_INPUT
    return (input_cost + usage["output_tokens"] * PRICE_OUTPUT) / 1_000_000


def cache_key(policy_hash: str, effort: str, max_tokens: int, text: str) -> str:
    raw = json.dumps([MODEL, policy_hash, effort, max_tokens, text])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def classify(
    client: anthropic.Anthropic, policy: str, text: str, effort: str, max_tokens: int
) -> dict:
    """One API call -> a JSON-serialisable record (what we cache)."""
    start = time.perf_counter()
    # messages.create() + our own validation rather than messages.parse(): parse()
    # validates inside the SDK and raises on a truncated answer before we can look
    # at stop_reason (and we'd lose that call's usage/cost).
    response = client.messages.create(
        model=MODEL,
        max_tokens=max_tokens,
        # The policy is identical for every call, so mark it for prompt caching.
        # Later calls read it from cache at ~10% of the input price.
        system=[{"type": "text", "text": policy, "cache_control": {"type": "ephemeral"}}],
        messages=[{
            "role": "user",
            "content": f"Classify this comment under the policy.\n\n<comment>\n{text}\n</comment>",
        }],
        output_config={"effort": effort, "format": {"type": "json_schema", "schema": VERDICT_SCHEMA}},
    )
    latency_ms = (time.perf_counter() - start) * 1000

    u = response.usage
    usage = {
        "input_tokens": u.input_tokens,
        "output_tokens": u.output_tokens,
        "cache_creation_input_tokens": u.cache_creation_input_tokens or 0,
        "cache_read_input_tokens": u.cache_read_input_tokens or 0,
    }
    record = {
        "stop_reason": response.stop_reason,
        "label": None, "confidence": None, "reason": None,
        "latency_ms": latency_ms, "usage": usage, "cost_usd": cost_usd(usage),
    }
    # Check stop_reason before trusting the parsed output: a refusal or a
    # truncated answer goes to human review instead of being guessed at.
    if response.stop_reason == "refusal":
        details = response.stop_details
        record["reason"] = f"refusal ({details.category})" if details and details.category else "refusal"
    elif response.stop_reason == "max_tokens":
        record["reason"] = "truncated at max_tokens"
    else:
        text_out = "".join(b.text for b in response.content if b.type == "text")
        try:
            v = Verdict.model_validate_json(text_out)
        except ValidationError:
            record["reason"] = "no parseable verdict"
        else:
            record.update(label=v.label, confidence=min(max(v.confidence, 0.0), 1.0), reason=v.reason)
    return record


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--split", choices=["dev", "test"], default="dev")
    parser.add_argument("--effort", choices=["low", "medium", "high"], default="low",
                        help="Haiku 5.5 defaults to medium; low is cheaper. Compare on dev.")
    parser.add_argument("--max-tokens", type=int, default=1024,
                        help="Covers Haiku's thinking + the JSON answer; 256 truncated answers in testing.")
    parser.add_argument("--limit", type=int, help="Only classify the first N rows (smoke test).")
    parser.add_argument("--name", help="Model name in the output file (default: llm, or llm_<effort>).")
    parser.add_argument("--max-new-calls", type=int, default=250,
                        help="Refuse to run if more than this many uncached calls are needed.")
    args = parser.parse_args()

    policy = POLICY_PATH.read_text(encoding="utf-8")
    policy_hash = hashlib.sha256(policy.encode("utf-8")).hexdigest()[:12]
    name = args.name or ("llm" if args.effort == "low" else f"llm_{args.effort}")

    df = pd.read_csv(SPLITS_DIR / f"{args.split}.csv")
    if args.limit:
        df = df.head(args.limit)
    texts = df["text"].astype(str).tolist()

    cache_dir = CACHE_DIR / MODEL
    cache_dir.mkdir(parents=True, exist_ok=True)
    keys = [cache_key(policy_hash, args.effort, args.max_tokens, t) for t in texts]
    n_new = sum(not (cache_dir / f"{k}.json").exists() for k in keys)
    print(f"{len(texts)} comments, {len(texts) - n_new} cached, {n_new} new API calls "
          f"(model {MODEL}, effort {args.effort}, policy {policy_hash}).")
    if n_new > args.max_new_calls:
        raise SystemExit(f"Refusing to make {n_new} new calls (> --max-new-calls {args.max_new_calls}). "
                         "Re-run with a higher --max-new-calls if you mean it.")

    load_dotenv()  # ANTHROPIC_API_KEY from .env, if present; otherwise `ant auth login` credentials
    # The SDK already retries 429 / 5xx / connection errors with backoff; just allow more tries.
    client = anthropic.Anthropic(max_retries=5)

    records, spent, errors = [], 0.0, 0
    for i, (key, text) in enumerate(zip(keys, texts), 1):
        path = cache_dir / f"{key}.json"
        if path.exists():
            records.append(json.loads(path.read_text(encoding="utf-8")))
            continue
        try:
            record = classify(client, policy, text, args.effort, args.max_tokens)
        except anthropic.AuthenticationError:
            raise SystemExit("Authentication failed: run `ant auth login` or set ANTHROPIC_API_KEY in .env.")
        except (anthropic.RateLimitError, anthropic.APIStatusError, anthropic.APIConnectionError) as e:
            # Not cached, so the next run retries this item.
            errors += 1
            print(f"  [{i}] API error, sent to review: {type(e).__name__}: {e}")
            records.append({"stop_reason": "error", "label": None, "confidence": None,
                            "reason": f"API error: {type(e).__name__}", "latency_ms": None,
                            "usage": None, "cost_usd": 0.0})
            continue
        path.write_text(json.dumps(record), encoding="utf-8")
        records.append(record)
        spent += record["cost_usd"]
        if i % 25 == 0 or i == len(texts):
            print(f"  {i}/{len(texts)}  spent so far ${spent:.4f}")

    # latency_ms and cost_usd are those of the original API call, even when read from
    # the disk cache, so results describe the model, not how many times we reran it.
    label_to_int = {"toxic": 1, "not_toxic": 0}
    out = pd.DataFrame({
        "id": df["id"],
        "text": df["text"],
        "true_label": df["label"],
        "pred_label": pd.array([label_to_int.get(r["label"]) for r in records], dtype="Int64"),
        "confidence": [r["confidence"] for r in records],
        "latency_ms": [None if r["latency_ms"] is None else round(r["latency_ms"], 1) for r in records],
        "cost_usd": [r["cost_usd"] for r in records],
    })
    RESULTS_DIR.mkdir(exist_ok=True)
    pred_path = RESULTS_DIR / f"predictions_{name}_{args.split}.csv"
    out.to_csv(pred_path, index=False)
    pd.DataFrame({
        "id": df["id"],
        "stop_reason": [r["stop_reason"] for r in records],
        "reason": [r["reason"] for r in records],
    }).to_csv(RESULTS_DIR / f"predictions_{name}_{args.split}_reasons.csv", index=False)

    stops = pd.Series([r["stop_reason"] for r in records]).value_counts().to_dict()
    usages = [r["usage"] for r in records if r["usage"]]
    cache_read = sum(u["cache_read_input_tokens"] for u in usages)
    cache_write = sum(u["cache_creation_input_tokens"] for u in usages)
    print(f"\nWrote {pred_path.relative_to(ROOT)}")
    print(f"Stop reasons: {stops}")
    print(f"Sent to review (refusal / truncated / unparseable / error): {out['pred_label'].isna().sum()}")
    print(f"Prompt cache: {cache_write:,} tokens written, {cache_read:,} read"
          + ("  (0 reads: policy may be below the minimum cacheable size)" if usages and not cache_read else ""))
    print(f"This run: {n_new - errors} new calls, ${spent:.4f}.  "
          f"Total (incl. cached): ${out['cost_usd'].sum():.4f}")


if __name__ == "__main__":
    main()
