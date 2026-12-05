# CLAUDE.md: LLM Content-Moderation Classifier

Comparing a classic text classifier, a prompted LLM and a fine-tuned transformer on the same toxic-comment task.

## What we're building

Classify comments as **toxic / not toxic** three ways and compare accuracy, latency and cost:

1. **Baseline:** TF-IDF + logistic regression (scikit-learn)
2. **LLM:** Claude API + a written moderation policy → `{label, confidence, reason}`; low-confidence items go to a "human review" queue
3. **Transformer:** fine-tuned `distilbert-base-uncased` (PyTorch + Hugging Face, trained on Colab)

The goal is a public GitHub repo with a results table and a failure analysis. Code should be clean, readable and easy to run, not over-engineered.

## Ground rules

- **Honesty:** never invent or estimate results. Every number in README/results comes from a real run. If a run hasn't happened, leave the cell blank.
- **Test set is sacred:** tune prompts, thresholds and hyperparameters on the **dev** split only. Run each final model on **test** once.
- **Secrets:** API key lives in `.env` (or `ant auth login` credentials), never in code, notebooks, or commits. `.env` is in `.gitignore`. Claude must never read, print or edit `.env` (denied in `.claude/settings.json`); the user runs scripts that need the key in their own terminal.
- **No raw data in git:** `data/raw/` is ignored. Commit the download + split scripts, not the dataset (check the license; link to the source).
- **Cost discipline:** cache every LLM response on disk keyed by (model, prompt version, text) so reruns are free. Ask before any run that will make more than ~250 new API calls.

## Shared output contract

Every classifier writes `results/predictions_<model>_<split>.csv` with exactly these columns:

```
id, text, true_label, pred_label, confidence, latency_ms, cost_usd
```

Labels are integers: `1` = toxic, `0` = not toxic. `confidence` is the probability of the predicted label, 0–1. `eval.py` scores any file that follows this contract, so don't add model-specific logic to it.

## Data

- **Dataset:** Jigsaw Toxic Comment Classification (Kaggle). Collapse the six labels to `toxic = any label is 1`. (SMS Spam Collection is the fallback if Jigsaw is a hassle.)
- **Splits** (`data/make_splits.py`, fixed seed `42`, stratified):
  - `test`: 1,000 examples
  - `dev`: 200 examples
  - `train`: the rest (baseline + DistilBERT only; the LLM never sees it)
- Output: `data/splits/{train,dev,test}.csv` with columns `id, text, label` (gitignored if derived from licensed data).

## Repo layout

```
.
├── CLAUDE.md
├── README.md
├── policy.md               # the moderation policy (also the LLM system prompt)
├── failures.md             # failure analysis
├── requirements.txt
├── .env.example            # ANTHROPIC_API_KEY=   (no real value)
├── .gitignore              # .env, data/raw/, data/splits/, cache/, .venv/
├── data/
│   ├── download.md         # how to get the dataset
│   └── make_splits.py
├── src/
│   ├── check_api.py        # one-call credentials smoke test
│   ├── baseline.py
│   ├── llm_classifier.py
│   ├── eval.py
│   └── bert_finetune.ipynb
├── cache/                  # LLM response cache (gitignored)
└── results/                # predictions CSVs + results.md
```

## Tech stack and commands

- Python 3.13, virtual env in `.venv/`. Windows / PowerShell.
- Libraries: `anthropic`, `python-dotenv`, `pandas`, `scikit-learn`, `numpy`; Phase 3 adds `torch`, `transformers`, `datasets` (on Colab).

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python data/make_splits.py
python src/baseline.py --split dev
python src/llm_classifier.py --split dev
python src/eval.py results/predictions_*_dev.csv
```

## Claude API notes (llm_classifier.py)

- Use the official `anthropic` Python SDK. No raw HTTP, no OpenAI-compatible shims.
- **Model:** `claude-haiku-5-5` (cheap: $0.10 / $0.50 per 1M input / output tokens as of 2026-11). Use the exact ID, with no date suffix. Re-check pricing before quoting cost in the README.
- **Auth:** `ant auth login` (the zero-arg `Anthropic()` client picks it up), or `ANTHROPIC_API_KEY` in `.env`, loaded with `python-dotenv`.
- **Structured output:** use structured outputs (`client.messages.parse()` with a Pydantic model, or `output_config={"format": ...}`), with fields `label` (`"toxic"`/`"not_toxic"`), `confidence` (float 0–1), `reason` (short string). Don't use assistant prefill (rejected on current models) or the deprecated `output_format` param.
- **Settings:** `max_tokens` 1024 (256 truncated answers: thinking counts toward it). Set `output_config={"effort": "low"}` explicitly (Haiku 5.5 defaults to `medium`); measure whether `medium` improves dev F1 enough to justify the cost. Don't send `temperature`/`top_p`/`budget_tokens` (rejected).
- **Prompt caching:** put `policy.md` in the `system` prompt with `cache_control`. Verify with `response.usage.cache_read_input_tokens` (a short policy may be under the minimum cacheable size; that's fine, just note it).
- **Retries:** the SDK already retries 429/5xx (`max_retries`, default 2). Raise it via `Anthropic(max_retries=5)`; don't write a custom retry loop. Catch specific errors (`anthropic.RateLimitError`, `anthropic.APIStatusError`, `anthropic.APIConnectionError`).
- **Per call, record:** wall-clock `latency_ms`, `usage.input_tokens`, `usage.output_tokens`, cache tokens, and computed `cost_usd`. Check `stop_reason` (`refusal`, `max_tokens`) before parsing; count refusals and treat them as "send to human review".
- **Threshold sweep:** 0.6 / 0.7 / 0.8 / 0.9 on dev. Report auto-decision rate + precision/recall on auto-decided items at each threshold.
- Optional later: the Message Batches API (50% cheaper) for the final test run.

## eval.py requirements

Per model: precision / recall / F1 (per class + toxic-class headline), confusion matrix, p50/p95 latency, cost per 1,000 items, auto-decided %. Write a markdown table to `results/results.md`.

## Phases and status

Update the checkboxes as work completes.

**Phase 0: Setup**
- [x] git init, `.gitignore`, `.env.example`, `requirements.txt`, venv
- [x] `make_splits.py` (tested on synthetic data)
- [x] Download Jigsaw to `data/raw/jigsaw_train.csv` and produce the real splits (159,571 rows → train 158,371 / dev 200 / test 1,000, ~10% toxic)
- [x] API credentials working (`python src/check_api.py` → "API OK", key in `.env`)

**Next up:** push public to GitHub. Test (final, run once): baseline F1 0.751 (0.923 @0.9), Claude v2 0.701 (0.847 @0.9). Then Phase 3 (DistilBERT).

**Phase 1: Claude classifier**
- [x] `policy.md` (v1 untuned; v2 tuned on dev: insults incl. contempt/mockery, narrower identity-hate, label must match reason)
- [x] `llm_classifier.py` (structured output, caching, cost/latency logging). Policy v1, effort low, dev: toxic F1 0.783, $0.073 / 1k, 0 refusals
- [x] Tune the prompt on dev → freeze → one run on test. Frozen: policy v2, effort low (dev F1 0.833; medium 0.769). **Test: F1 0.701, 0.847 at review threshold 0.9, $0.080 / 1k**
- [x] Threshold sweep. **Review threshold frozen at 0.9** (chosen on dev: 85% auto-decided, toxic F1 0.919, recall 1.0)

**Phase 2: Baseline + eval + README**
- [x] `baseline.py` (dev: toxic F1 0.844)
- [x] `eval.py`
- [x] `failures.md` (dev: 18 comments in 6 groups; test: hand-sorted FPs, FNs, confidence)
- [x] README with real results table, architecture, run instructions, limitations
- [ ] Push public to GitHub

**Phase 3: DistilBERT**
- [ ] `bert_finetune.ipynb` on Colab, 2–3 epochs, same output contract
- [ ] Three-way comparison in README

**Phase 4 (optional):** FastAPI `POST /moderate`; tool-using agent step for low-confidence items.

## Style

- Small, plain scripts with `argparse` and a `main()`. Type hints, short docstrings. No frameworks or class hierarchies the project doesn't need.
- Explain ML choices in comments where a reader might ask "why?" (e.g., stratified split, class weighting, threshold choice).
- Seeds fixed everywhere (`42`).
