"""Baseline classifier: TF-IDF features + logistic regression.

Trains on data/splits/train.csv, predicts one split, and writes
results/predictions_baseline_<split>.csv in the shared output contract.

Usage:
    python src/baseline.py --split dev
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, Pipeline

ROOT = Path(__file__).resolve().parent.parent
SPLITS_DIR = ROOT / "data" / "splits"
RESULTS_DIR = ROOT / "results"
SEED = 42


def build_model() -> Pipeline:
    """TF-IDF on words and on character n-grams, fed to a logistic regression.

    Why character n-grams: toxic comments often obfuscate words ("f*ck", "idi0t",
    "stupiiid"). Word features miss those; char 3-5 grams still catch most of them.

    Why sublinear_tf: a word repeated 50 times in a rant shouldn't count 50x more
    than once; log-scaling the term frequency keeps long spammy comments in check.

    Why class_weight="balanced": only ~10% of comments are toxic. Without
    reweighting, the model leans toward "not toxic" and toxic recall suffers.
    """
    features = FeatureUnion(
        [
            ("word", TfidfVectorizer(
                analyzer="word", ngram_range=(1, 2), min_df=2,
                max_features=200_000, sublinear_tf=True, strip_accents="unicode",
            )),
            ("char", TfidfVectorizer(
                analyzer="char_wb", ngram_range=(3, 5), min_df=3,
                max_features=200_000, sublinear_tf=True, strip_accents="unicode",
            )),
        ]
    )
    clf = LogisticRegression(
        C=4.0, class_weight="balanced", max_iter=1000, solver="liblinear", random_state=SEED,
    )
    return Pipeline([("tfidf", features), ("clf", clf)])


def predict_with_latency(model: Pipeline, texts: list[str]) -> tuple[np.ndarray, list[float]]:
    """Predict one item at a time so latency_ms is per-item, comparable to the LLM's per-call latency."""
    probs, latencies = [], []
    for text in texts:
        start = time.perf_counter()
        p = model.predict_proba([text])[0, 1]
        latencies.append((time.perf_counter() - start) * 1000)
        probs.append(p)
    return np.array(probs), latencies


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--split", choices=["dev", "test"], default="dev")
    args = parser.parse_args()

    train = pd.read_csv(SPLITS_DIR / "train.csv")
    eval_df = pd.read_csv(SPLITS_DIR / f"{args.split}.csv")

    print(f"Training on {len(train):,} rows...")
    start = time.perf_counter()
    model = build_model()
    model.fit(train["text"].astype(str), train["label"])
    print(f"  trained in {time.perf_counter() - start:.0f} s")

    p_toxic, latencies = predict_with_latency(model, eval_df["text"].astype(str).tolist())
    # Default 0.5 cut-off: class weighting already rebalances the probabilities,
    # so we don't tune a threshold here (and never on test).
    pred = (p_toxic >= 0.5).astype(int)

    out = pd.DataFrame(
        {
            "id": eval_df["id"],
            "text": eval_df["text"],
            "true_label": eval_df["label"],
            "pred_label": pred,
            "confidence": np.where(pred == 1, p_toxic, 1 - p_toxic).round(4),
            "latency_ms": np.round(latencies, 3),
            "cost_usd": 0.0,  # runs locally; no per-call cost
        }
    )
    RESULTS_DIR.mkdir(exist_ok=True)
    path = RESULTS_DIR / f"predictions_baseline_{args.split}.csv"
    out.to_csv(path, index=False)
    print(f"Wrote {len(out):,} predictions -> {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
