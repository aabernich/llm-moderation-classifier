# Getting the data

The raw data is **not** in this repo (licensing). Download it yourself and put it in `data/raw/`.

## Jigsaw Toxic Comment Classification

1. Sign in to Kaggle and open https://www.kaggle.com/c/jigsaw-toxic-comment-classification-challenge/data
2. Accept the competition rules (required before you can download).
3. Download `train.csv` (inside `jigsaw-toxic-comment-classification-challenge.zip` → `train.csv.zip`).
4. Unzip it to `data/raw/jigsaw_train.csv`.

Columns: `id, comment_text, toxic, severe_toxic, obscene, threat, insult, identity_hate`.
We collapse these to one binary label: **toxic = 1 if any of the six labels is 1**.

License: the comments come from Wikipedia talk pages (CC BY-SA 3.0); check the competition page before redistributing anything.

## Make the splits

```powershell
python data/make_splits.py
```

This writes `data/splits/{train,dev,test}.csv` with columns `id, text, label`:
- `test`: 1,000 examples, stratified, seed 42. Never tune on it.
- `dev`: 200 examples, stratified. Tune prompts and thresholds here.
- `train`: everything else (baseline + DistilBERT only).
