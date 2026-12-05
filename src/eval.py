"""Score prediction files that follow the shared output contract.

Each file is results/predictions_<model>_<split>.csv with columns
    id, text, true_label, pred_label, confidence, latency_ms, cost_usd

A row whose pred_label is blank (e.g. an LLM refusal) counts as "sent to human
review". With --review-threshold T, rows with confidence < T are also sent to
review. Quality metrics are computed on the auto-decided rows only.

Usage (globs are expanded here, since PowerShell doesn't expand them):
    python src/eval.py results/predictions_*_dev.csv
    python src/eval.py results/predictions_llm_dev.csv --sweep 0.6 0.7 0.8 0.9
"""

from __future__ import annotations

import argparse
import glob
import re
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import confusion_matrix, precision_recall_fscore_support

ROOT = Path(__file__).resolve().parent.parent
REQUIRED = ["id", "text", "true_label", "pred_label", "confidence", "latency_ms", "cost_usd"]
NAME_RE = re.compile(r"predictions_(?P<model>.+)_(?P<split>[^_]+)\.csv$")


def load(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise SystemExit(f"{path} is missing columns {missing}")
    df["pred_label"] = pd.to_numeric(df["pred_label"], errors="coerce")
    return df


def score(df: pd.DataFrame, threshold: float | None = None) -> dict:
    """Metrics for one predictions file. Toxic (label 1) is the headline class."""
    auto = df["pred_label"].isin([0, 1])
    if threshold is not None:
        auto &= df["confidence"] >= threshold
    decided = df[auto]
    y_true = decided["true_label"].astype(int)
    y_pred = decided["pred_label"].astype(int)

    if decided.empty:  # e.g. a threshold so high that everything goes to review
        p = r = f = np.full(2, np.nan)
        tn = fp = fn = tp = 0
    else:
        p, r, f, _ = precision_recall_fscore_support(
            y_true, y_pred, labels=[0, 1], zero_division=0
        )
        tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    return {
        "n": len(df),
        "auto_pct": 100 * auto.mean(),
        "precision": p[1], "recall": r[1], "f1": f[1],
        "precision_not": p[0], "recall_not": r[0], "f1_not": f[0],
        "macro_f1": f.mean(),
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "p50_ms": float(np.nanpercentile(df["latency_ms"], 50)),
        "p95_ms": float(np.nanpercentile(df["latency_ms"], 95)),
        "cost_per_1k": 1000 * df["cost_usd"].sum() / len(df),
    }


def model_name(path: Path) -> tuple[str, str]:
    m = NAME_RE.search(path.name)
    return (m["model"], m["split"]) if m else (path.stem, "?")


def results_table(rows: list[tuple[str, str, dict]]) -> str:
    lines = [
        "| Model | Split | N | Toxic P | Toxic R | Toxic F1 | Macro F1 | p50 ms | p95 ms | $ / 1k | Auto-decided |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for model, split, s in rows:
        lines.append(
            f"| {model} | {split} | {s['n']:,} | {s['precision']:.3f} | {s['recall']:.3f} | "
            f"{s['f1']:.3f} | {s['macro_f1']:.3f} | {s['p50_ms']:.1f} | {s['p95_ms']:.1f} | "
            f"{s['cost_per_1k']:.4f} | {s['auto_pct']:.1f}% |"
        )
    return "\n".join(lines)


def detail(model: str, split: str, s: dict) -> str:
    return "\n".join(
        [
            f"### {model} ({split})",
            "",
            "| Class | Precision | Recall | F1 |",
            "|---|---:|---:|---:|",
            f"| toxic (1) | {s['precision']:.3f} | {s['recall']:.3f} | {s['f1']:.3f} |",
            f"| not toxic (0) | {s['precision_not']:.3f} | {s['recall_not']:.3f} | {s['f1_not']:.3f} |",
            "",
            "Confusion matrix (auto-decided rows; rows = true, cols = predicted):",
            "",
            "| | pred 0 | pred 1 |",
            "|---|---:|---:|",
            f"| true 0 | {s['tn']} | {s['fp']} |",
            f"| true 1 | {s['fn']} | {s['tp']} |",
        ]
    )


def sweep_table(df: pd.DataFrame, thresholds: list[float]) -> str:
    lines = [
        "| Threshold | Auto-decided | Toxic P | Toxic R | Toxic F1 |",
        "|---:|---:|---:|---:|---:|",
    ]
    for t in thresholds:
        s = score(df, t)
        lines.append(
            f"| {t:.2f} | {s['auto_pct']:.1f}% | {s['precision']:.3f} | {s['recall']:.3f} | {s['f1']:.3f} |"
        )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("files", nargs="+", help="Prediction CSVs (globs allowed).")
    parser.add_argument("--review-threshold", type=float, default=None,
                        help="Send rows with confidence below this to human review.")
    parser.add_argument("--sweep", type=float, nargs="*", default=None,
                        help="Also report metrics at each of these confidence thresholds.")
    parser.add_argument("--out", type=Path, default=ROOT / "results" / "results.md")
    args = parser.parse_args()

    paths = sorted({Path(p) for pattern in args.files for p in (glob.glob(pattern) or [pattern])})
    rows, details, sweeps = [], [], []
    for path in paths:
        if not path.exists():
            raise SystemExit(f"No such file: {path}")
        df = load(path)
        model, split = model_name(path)
        s = score(df, args.review_threshold)
        rows.append((model, split, s))
        details.append(detail(model, split, s))
        if args.sweep:
            sweeps.append(f"### {model} ({split}): confidence threshold sweep\n\n{sweep_table(df, args.sweep)}")

    table = results_table(rows)
    print(table)
    for sw in sweeps:
        print("\n" + sw)

    note = "" if args.review_threshold is None else f" Review threshold: confidence < {args.review_threshold}."
    report = "\n\n".join(
        [
            "# Results",
            "Generated by `src/eval.py`. Quality metrics are on auto-decided rows; "
            "latency and cost are over all rows." + note,
            table,
            "## Per-model detail",
            *details,
            *(["## Threshold sweeps", *sweeps] if sweeps else []),
        ]
    )
    args.out.parent.mkdir(exist_ok=True)
    args.out.write_text(report + "\n", encoding="utf-8")
    print(f"\nWrote {args.out.relative_to(ROOT) if args.out.is_relative_to(ROOT) else args.out}")


if __name__ == "__main__":
    main()
