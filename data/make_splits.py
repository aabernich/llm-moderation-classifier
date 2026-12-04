"""Build fixed, stratified train/dev/test splits from the raw dataset.

Output: data/splits/{train,dev,test}.csv with columns `id, text, label`
(label 1 = toxic/spam, 0 = not).

Why stratified: toxic comments are only ~10% of Jigsaw. A random 200-row dev set
could end up with too few positives to measure recall reliably, so we keep the
real class mix in every split.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

import pandas as pd
from sklearn.model_selection import train_test_split

DATA_DIR = Path(__file__).resolve().parent
RAW_DIR = DATA_DIR / "raw"
SPLITS_DIR = DATA_DIR / "splits"

JIGSAW_LABELS = ["toxic", "severe_toxic", "obscene", "threat", "insult", "identity_hate"]


def load_jigsaw(path: Path) -> pd.DataFrame:
    """Jigsaw train.csv -> id, text, label (1 if any of the six labels is set)."""
    df = pd.read_csv(path)
    missing = [c for c in ["id", "comment_text", *JIGSAW_LABELS] if c not in df.columns]
    if missing:
        raise ValueError(f"{path} is missing columns {missing}; is this the Jigsaw train.csv?")
    return pd.DataFrame(
        {
            "id": df["id"].astype(str),
            "text": df["comment_text"],
            "label": (df[JIGSAW_LABELS].max(axis=1) > 0).astype(int),
        }
    )


def load_sms(path: Path) -> pd.DataFrame:
    """UCI SMSSpamCollection (tab-separated, no header) -> id, text, label (1 = spam)."""
    df = pd.read_csv(
        path, sep="\t", header=None, names=["raw_label", "text"],
        quoting=csv.QUOTE_NONE, encoding="utf-8",
    )
    bad = set(df["raw_label"]) - {"ham", "spam"}
    if bad:
        raise ValueError(f"Unexpected labels in {path}: {bad}")
    return pd.DataFrame(
        {
            "id": [f"sms_{i:05d}" for i in range(len(df))],
            "text": df["text"],
            "label": (df["raw_label"] == "spam").astype(int),
        }
    )


LOADERS = {
    "jigsaw": (load_jigsaw, RAW_DIR / "jigsaw_train.csv"),
    "sms": (load_sms, RAW_DIR / "SMSSpamCollection"),
}


def clean(df: pd.DataFrame) -> pd.DataFrame:
    """Drop empty texts and exact duplicate texts (duplicates across splits would leak)."""
    df = df.dropna(subset=["text"])
    df = df[df["text"].str.strip() != ""]
    return df.drop_duplicates(subset="text").reset_index(drop=True)


def make_splits(
    df: pd.DataFrame, test_size: int, dev_size: int, seed: int
) -> dict[str, pd.DataFrame]:
    rest, test = train_test_split(df, test_size=test_size, stratify=df["label"], random_state=seed)
    train, dev = train_test_split(rest, test_size=dev_size, stratify=rest["label"], random_state=seed)
    return {"train": train, "dev": dev, "test": test}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dataset", choices=LOADERS, default="jigsaw")
    parser.add_argument("--input", type=Path, help="Override the raw file path.")
    parser.add_argument("--out-dir", type=Path, default=SPLITS_DIR)
    parser.add_argument("--test-size", type=int, default=1000)
    parser.add_argument("--dev-size", type=int, default=200)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    loader, default_path = LOADERS[args.dataset]
    path = args.input or default_path
    if not path.exists():
        raise SystemExit(f"Raw file not found: {path}\nSee data/download.md for how to get it.")

    raw = loader(path)
    df = clean(raw)
    print(f"Loaded {len(raw):,} rows from {path.name}; {len(df):,} after dropping empty/duplicate texts.")

    splits = make_splits(df, args.test_size, args.dev_size, args.seed)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    for name, part in splits.items():
        out = args.out_dir / f"{name}.csv"
        part.to_csv(out, index=False)
        print(f"  {name:<5} {len(part):>7,} rows  positive rate {part['label'].mean():.1%}  -> {out}")


if __name__ == "__main__":
    main()
