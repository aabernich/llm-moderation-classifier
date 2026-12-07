# LLM content moderation vs. a classic baseline

Classifying online comments as **toxic / not toxic** two ways, and comparing accuracy,
latency and cost on the same held-out test set:

1. **Baseline:** TF-IDF (word + character n-grams) + logistic regression, trained on
   158k labeled comments.
2. **LLM:** Claude Haiku 5.5 with a written moderation policy ([policy.md](policy.md))
   as its system prompt. No training data. It returns `{label, confidence, reason}`,
   and low-confidence answers go to a human-review queue.

A fine-tuned DistilBERT is planned as a third model.

## Results (test set, 1,000 comments, 102 toxic)

Every number comes from a single run on the test set after all tuning was finished on
the dev set. Full tables: [results/results_test.md](results/results_test.md).

**All comments decided automatically:**

| Model | Toxic precision | Toxic recall | Toxic F1 | Macro F1 | p50 latency | p95 latency | Cost per 1,000 |
|---|---:|---:|---:|---:|---:|---:|---:|
| TF-IDF + LogReg | 0.748 | 0.755 | **0.751** | 0.861 | 1.3 ms | 2.8 ms | $0 (local CPU) |
| Claude Haiku 5.5 + policy | 0.591 | **0.863** | 0.701 | 0.829 | 1,293 ms | 1,675 ms | $0.080 |

**With human review** (answers below 0.9 confidence go to a person; threshold chosen on dev):

| Model | Decided automatically | Toxic precision | Toxic recall | Toxic F1 |
|---|---:|---:|---:|---:|
| TF-IDF + LogReg | 86.2% | 0.943 | 0.904 | **0.923** |
| Claude Haiku 5.5 + policy | 82.0% | 0.784 | **0.920** | 0.847 |

Claude cost is per the Haiku 5.5 price list on 2026-12-05 ($0.10 / $0.50 per million
input / output tokens, cache reads $0.01). The policy was read from the prompt cache
on all but the first call. The baseline's latency is one comment at a time on a
laptop CPU; training took about 6.5 minutes.

## What I found

- **The baseline beats the LLM when the yardstick is Jigsaw's labels.** A model
  trained on 158k of those labels learns what Jigsaw's raters call toxic. Claude
  follows a written policy instead, which is stricter about name-calling and
  contempt and looser about rude words aimed at content ("this article sucks").
  Measured against the labels, that difference counts as error.
- **Claude catches more toxic comments but raises many more false alarms** (61 vs 26).
  I read all 61: about 17 are clear violations the labels missed, about 33 are mild
  criticism of a person that my policy calls an insult, and about 10 are
  misreadings. These counts are my own judgment. The test set even contains two
  near-identical comments with opposite labels.
- **Tuning on a small dev set overfit.** Policy v2 added "contempt aimed at
  people" to fix two misses among dev's 20 toxic comments. On test, that rule drives
  most of the false alarms. Both models dropped from dev to test, Claude more
  (0.833 → 0.701; baseline 0.844 → 0.751).
- **More thinking didn't help.** Effort `medium` scored lower on dev than `low`
  (F1 0.769 vs 0.833) and cost 17% more: Haiku reasoned itself into flagging mild
  sarcasm.
- **The two models fail differently.** The baseline misfires on keywords ("I hope you
  are not trying to *insult* me") but most of its errors have low confidence, so
  review catches them. Claude reads context correctly in those cases, but a third of its
  errors are made with 0.9+ confidence.
- **Cost and speed:** Claude is about 1,000× slower per comment and costs $0.08 per
  1,000 comments, which is cheap in absolute terms. Its real advantages are that it
  needs no labeled data, explains every decision, and changes behavior when you edit
  a policy document instead of retraining.

Details, with examples: [failures.md](failures.md).

## How it works

```
data/make_splits.py   Jigsaw train.csv ──► train (158,371) / dev (200) / test (1,000)
                                             stratified, seed 42, exact duplicates removed
src/baseline.py       train ──► TF-IDF + LogReg ──► predictions_baseline_<split>.csv
src/llm_classifier.py policy.md + comment ──► Claude ──► predictions_<name>_<split>.csv
                                                          (disk cache: reruns are free)
src/eval.py           any predictions_*.csv ──► results/results*.md
```

Every classifier writes the same columns (`id, text, true_label, pred_label,
confidence, latency_ms, cost_usd`), so `eval.py` scores any of them without
model-specific code. A blank `pred_label` means "sent to human review".

**Design choices:**

- **Labels:** Jigsaw's six labels collapsed to toxic = any label set (about 10% of
  comments).
- **Stratified splits:** dev keeps the real 10% toxic rate.
- **Test set touched once:** policy wording, effort level and review threshold were
  all chosen on dev, then frozen.
- **Baseline:** character n-grams catch obfuscated words ("f*ck", "idi0t"), and
  class weighting stops the model from just predicting the majority class.
- **Claude classifier:**
  - Structured output (a JSON schema) guarantees the answer shape.
  - It checks `stop_reason` before reading the answer: a refusal, truncated or
    unparseable answer goes to review rather than being guessed. There were none in
    the final runs.
  - Every response is cached on disk, keyed by model, policy text, settings and
    comment, so a changed policy never reuses old answers.
  - It refuses to start a run of more than 250 uncached calls unless told to.
- **Policy versions:** v1 → v2 on dev. Diff it in git history.

## Run it yourself

Requires Python 3.13 and a Claude API key (or `ant auth login`).

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env          # then add ANTHROPIC_API_KEY (or use ant auth login)
```

Get the data: see [data/download.md](data/download.md) (Kaggle login needed; the
dataset isn't redistributed here). Then:

```powershell
python data/make_splits.py
python src/check_api.py                                   # one cheap test call
python src/baseline.py --split dev                        # 6–9 min to train
python src/llm_classifier.py --split dev --limit 5        # smoke test
python src/llm_classifier.py --split dev --name llm_v2    # 200 calls, ~$0.02
python src/eval.py results/predictions_*_dev.csv --sweep 0.6 0.7 0.8 0.9
```

In [results/results.md](results/results.md), `llm` is policy v1 (see git history),
`llm_v2` is the final policy, and `llm_v2_medium` is the final policy at effort `medium`.

The final test run (1,000 Claude calls, about $0.08) was run once, with:

```powershell
python src/baseline.py --split test
python src/llm_classifier.py --split test --name llm_v2 --max-new-calls 1000
python src/eval.py results/predictions_baseline_test.csv results/predictions_llm_v2_test.csv --sweep 0.7 0.8 0.9 --out results/results_test.md
```

## Limitations

- **Labels:** one dataset (Wikipedia talk-page comments), scored against
  crowd-sourced labels with known noise. No second rater has relabeled the
  disagreements, so the label-noise estimates above are mine.
- **Small dev set:** only 20 toxic comments, which was too few to tune the policy
  reliably.
- **One LLM configuration tested on test:** Claude Haiku 5.5, effort `low`, policy v2.
  Larger models and the Batch API (half price) are untested.
- **Possible duplicate leakage:** `make_splits.py` removes exact duplicates only, so
  near-duplicates can sit in both train and test. That may flatter the baseline. Not
  measured.

## How this was built

I built this with Claude Code as a coding assistant. I made the design decisions: the
dataset and the dev/test protocol, the policy changes from v1 to v2 (based on the dev
errors), and the 0.9 review threshold. The baseline is a logistic regression built with
scikit-learn on the public Jigsaw dataset, which I chose and reviewed.

## Data and license

Comments are from the [Jigsaw Toxic Comment Classification Challenge](https://www.kaggle.com/c/jigsaw-toxic-comment-classification-challenge)
(Wikipedia talk pages, CC BY-SA 3.0). The repo contains no dataset files.
Prediction CSVs are git-ignored because they contain comment text; `failures.md`
quotes short excerpts, some of them offensive.
