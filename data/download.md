# Getting the data

The raw data is **not** in this repo (licensing). Download it yourself and put it in `data/raw/`.

## Option A: Jigsaw Toxic Comment Classification (main dataset)

1. Sign in to Kaggle and open https://www.kaggle.com/c/jigsaw-toxic-comment-classification-challenge/data
2. Accept the competition rules (required before you can download).
3. Download `train.csv` (inside `jigsaw-toxic-comment-classification-challenge.zip` → `train.csv.zip`).
4. Unzip it to `data/raw/jigsaw_train.csv`.

Columns: `id, comment_text, toxic, severe_toxic, obscene, threat, insult, identity_hate`.
We collapse these to one binary label: **toxic = 1 if any of the six labels is 1**.

License: the comments come from Wikipedia talk pages (CC BY-SA 3.0); check the competition page before redistributing anything.

## Option B: SMS Spam Collection (fallback, no login)

1. Download from https://archive.ics.uci.edu/dataset/228/sms+spam+collection
2. Unzip and copy the file `SMSSpamCollection` to `data/raw/SMSSpamCollection`.

Format: tab-separated, no header, `ham|spam<TAB>text`. Label: **spam = 1**.

## Make the splits

```powershell
python data/make_splits.py --dataset jigsaw     # or: --dataset sms
```

This writes `data/splits/{train,dev,test}.csv` with columns `id, text, label`:
- `test`: 1,000 examples, stratified, seed 42. Never tune on it.
- `dev`: 200 examples, stratified. Tune prompts and thresholds here.
- `train`: everything else (baseline + DistilBERT only).
