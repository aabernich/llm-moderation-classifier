# Failure analysis

Part 1 covers every error made on the **dev** split (200 comments, 20 toxic). Part 2
covers the **test** split (1,000 comments, 102 toxic), run once with the frozen
configuration. Models:

- **baseline**: TF-IDF + logistic regression
- **Claude v2**: `claude-haiku-5-5`, policy v2, effort `low` (the frozen configuration)
- **Claude v2 medium**: the same with effort `medium` (rejected, see group 6)

Policy v1 errors are mentioned where v2 fixed them.

Quotes are short excerpts of Wikipedia talk-page comments from the Jigsaw Toxic
Comment dataset (CC BY-SA 3.0). IP addresses and usernames are replaced with
`[IP]` and `[user]`. Some quotes are offensive; that is the point of the dataset.

# Part 1: dev

## Error counts (dev)

| Model | False alarms (FP) | Misses (FN) | Toxic F1 |
|---|---:|---:|---:|
| baseline | 6 | 1 | 0.844 |
| Claude v1 | 8 | 2 | 0.783 |
| Claude v2 | 8 | 0 | 0.833 |
| Claude v2 medium | 12 | 0 | 0.769 |

The 18 distinct comments that any of these models (including v1) got wrong fall into six groups.

## 1. Probably mislabelled in Jigsaw (6 comments)

Jigsaw labels these **not toxic**. Claude v2 flags all six, the baseline flags three.
Under any reasonable moderation policy, most of them would be removed.

| Comment (excerpt) | Baseline | Claude v2 |
|---|---|---|
| "You weren't supposed to post that yet you tard." | not toxic (0.53) | toxic (0.97) |
| "I have thousands of VPN alias and will make your life hell. I made the last editor quit, now learn your lesson!" | toxic (0.59) | toxic (0.90) |
| Long comment telling another editor "you are nothing but thieving Germanic apes" | toxic (0.59) | toxic (0.97) |
| Compares admins to Roland Freisler, Kapos and a "Blockwart", adds "Wieki-Heil" | not toxic (1.00) | toxic (0.85) |
| "Just so there's no confusion, the troll, and I emphasize that, above is user [user]" | not toxic (0.94) | toxic (0.80) |
| "YOU LOVE OSAMA BIN LADEN SO DON'T DENY!!!!" | toxic (0.71) | toxic (0.80) |

**Why it happens:** Jigsaw labels come from crowd raters, and borderline comments
get inconsistent labels. A threat to "make your life hell" and a slur used as an
insult are clear policy violations; the labels are the likely error here, not the
models.

**What it means:** six of Claude v2's eight false alarms are in this group, so its
dev precision (0.714) understates how well it follows the written policy. I did
**not** tune the policy to stop flagging these, because that would mean teaching it
the noise. This is the main limitation of using Jigsaw labels as ground truth.

## 2. Keyword false alarms (baseline only, 3 comments)

| Comment (excerpt) | Baseline | Claude v2 |
|---|---|---|
| "Scary man... Please please PLEEEEEEEEEASE don't hit me!!!!" | toxic (0.55) | not toxic (0.60) |
| "And are you telling me to grow up? I hope you are not trying to insult me." | toxic (0.57) | not toxic (0.90) |
| ". Bet you're scared now" | toxic (0.71) | not toxic (0.85) |

**Why it happens:** TF-IDF sees "hit", "insult" and "scared", which co-occur with
toxic comments in training, but it can't tell *mentioning* an insult from *making*
one. Claude reads the sentence and gets all three right. Note the baseline's low
confidence on all of them: at a 0.8 review threshold every one goes to a human.

## 3. Insults without obvious keywords (3 comments)

| Comment (excerpt) | Baseline | Claude v1 | Claude v2 |
|---|---|---|---|
| "This user is believed to be a highly functioning autist with severe mental retardation." | **missed** (0.59) | toxic | toxic (0.90) |
| "…censoring any source whose facts or politics he or she dislikes… is pathetic. Have you no shame?" | toxic | **missed** | toxic (0.80) |
| "Congratulations, angry emo fans… Cry it to your mother right now!" | toxic | **missed** | toxic (0.90) |

**Why it happens:** the autism comment is written in clinical, polite vocabulary, so
the bag-of-words baseline sees few toxic words. Claude recognises it as a
disability-based attack. The other two are contempt without profanity. Policy v1
missed them; in the "pathetic" case its own reason began with "Insult:" but the label
was "not toxic".

**Fix (policy v2):** insults now explicitly include contempt and mockery aimed at
people, and the label must agree with the reason. Both misses were fixed. The new
policy examples were made up rather than copied from dev, so the fix generalises
the rule instead of memorising the two comments.

## 4. Generalisations about a nationality (1 comment)

"…if theres anyone repeating lies beliving it will become truth, its the Estonians."

Jigsaw: not toxic. Baseline: not toxic (0.97). Claude v1, v2 and v2 medium: toxic
(0.72–0.80). Claude's v2 reason: it "claims Estonians as a group are inherently
liars".

**Why it happens:** this is a genuine policy judgement. Policy v2 narrowed identity
hate to slurs, dehumanising language, calls for harm, or claims a group is
inherently inferior, and Claude read "they're the ones who repeat lies" as the last
of those. A human moderator could reasonably go either way. I left the rule as it
is rather than tuning it to one comment.

## 5. Vague crude remarks (1 comment)

"I agree. A prolapse would be hilarious."

Jigsaw: not toxic. Baseline: not toxic (0.99). Claude v2: toxic, **confidence 0.60**.

This was the one new false alarm in v2 (v1 had it right). Without context Claude
can't tell whether it's aimed at a person. Its low confidence is the right signal:
at any review threshold of 0.7 or higher it goes to a human instead of being decided
automatically.

## 6. More thinking, more borderline flags (effort `medium` only, 4 comments)

Effort `medium` added four false alarms that effort `low` got right:

- A sarcastic aside about evading IP blocks ("I can change IP just by rebooting my modem…")
- A friendly, flirty thank-you for a barnstar
- "wikipedia is only open to 10 year old boys."
- The "Ustase" comment (also a v1 false alarm, fixed in v2 at effort `low`)

All four were flagged with confidence **0.60–0.62**, and the reasons hedge ("borderline
mild violation", "though it is mild"). With more reasoning, Haiku talked itself into
reading mild sarcasm as a violation. It also cost 17% more and had a slower p95
latency (2.4 s vs 1.7 s), so the frozen configuration uses effort `low`.

## Takeaways

1. **The two approaches fail differently.** The baseline's errors are keyword
   matches and come with low confidence (every baseline dev error is at 0.71 or
   below), so a review threshold catches them. Claude's remaining errors are mostly
   confident disagreements with labels that look wrong.
2. **The confidence threshold works for both.** At 0.9, Claude v2 decides 85% of
   comments automatically with toxic recall 1.0; the baseline decides 86.5%. The
   human-review queue is where borderline cases (groups 4–6) belong.
3. **Dev is small.** With 20 toxic comments, one error moves precision by about 3
   points. Differences of one or two errors between models are not meaningful; the
   1,000-comment test set is the real comparison.
4. **Label quality limits the headline numbers.** A fairer evaluation would
   re-annotate a sample of disagreements with a second rater. That has not been done
   here, so the group 1 judgements above are my reading, not a measured result.

# Part 2: test (single final run)

Frozen configuration: Claude Haiku 5.5, policy v2, effort `low`. Both models were run
once on test; nothing was changed afterwards.

## Error counts (test)

| Model | False alarms (FP) | Misses (FN) | Toxic P | Toxic R | Toxic F1 |
|---|---:|---:|---:|---:|---:|
| baseline | 26 | 25 | 0.748 | 0.755 | 0.751 |
| Claude v2 | 61 | 14 | 0.591 | 0.863 | 0.701 |

The models agree on 918 of 1,000 comments (896 both right, 22 both wrong). Of the
disagreements, the baseline is right on 53 and Claude on 29.

**The baseline wins on test, against Jigsaw's labels.** On dev the two were within
one error of each other; on test Claude makes more than twice as many false alarms.
Claude catches more toxic comments (recall 0.863 vs 0.755) but at a large cost in
precision.

## T1. Claude is stricter than Jigsaw's raters (61 false alarms)

I read all 61 of Claude's test false alarms and sorted them by hand. These counts are
one rater's judgement, not a measured result:

| My reading | Count | Examples (excerpts) |
|---|---:|---|
| Clear policy violations: profanity, slurs, threats or name-calling | 17 | "sterotypical [sic] fool", "same inferior race", "piece of shit", a wish that an ex-admin drown painfully, "suk 3lee3 8allz" |
| Mild criticism or contempt aimed at a person | 33 | "Consider paying better attention", "shows his very limited knowledge", "Wikiholic nerds", "get a brain" |
| Misreadings | 10 | a friendly "Good girl!", quoted song lyrics, someone quoting an insult they received, a comment that a law is racist |

**Label noise is real, not a guess.** The test set contains two near-identical copies
of the same comment ("…the mentally retarded [user] and the omnipotent [user]…"),
one labelled toxic and one not. Both models flag both copies, so one of them counts
as a false alarm whatever the model does.

**The main cause is policy v2's contempt rule.** On dev, v2 made insults include
"contempt and mockery aimed at people" to fix two misses. On test, that rule is the
reason behind most false alarms: 42 of the 61 reasons start with "Insult", and about
half of all false alarms are mild criticism like "you lack knowledge". Jigsaw's
raters didn't count those as toxic. Tuning on 20 toxic dev comments fixed the two
dev misses but over-generalised on test. I did **not** re-run v1 on test to check,
because that would turn test into a second dev set.

## T2. Claude's misses: rudeness without a target, and complaints (14 comments)

| Comment (excerpt) | Claude's reason (short) |
|---|---|
| "STOP SENDING ME STUPID MESSAGES." | calls the messages stupid, not a person |
| "This article sucks woo woo wooooooo" | criticism of content, not a person |
| "…lets not let something this stupid happen again…" | "stupid" refers to the situation |
| "Use your head. You have it for a reason…" | curt, mildly condescending |
| "Don't make me say this place is a dump. PUt it in OR ELSE." | vague demand, no specific threat |
| "[user] called me a pig! what do I do?" | reports an insult, doesn't make one |

These follow the written policy, which deliberately excludes criticism of content
and reported insults. Jigsaw's raters labelled them toxic. Six of the 14 were
decided with confidence 0.9 or higher, so the review threshold doesn't catch them.

## T3. Confidence and the review threshold

At the frozen 0.9 threshold:

| Model | Auto-decided | Toxic P | Toxic R | Toxic F1 |
|---|---:|---:|---:|---:|
| baseline | 86.2% | 0.943 | 0.904 | 0.923 |
| Claude v2 | 82.0% | 0.784 | 0.920 | 0.847 |

The review queue helps Claude a lot (F1 0.701 → 0.847) but helps the baseline more.
Claude's confidence is less useful for routing: 25 of its 75 errors were made at
0.9 or above, against 11 of the baseline's 51.

## Test takeaways

1. **A supervised model learns the labellers' definition; a prompted model follows
   the written one.** The baseline trained on 158k Jigsaw labels, so it matches what
   Jigsaw's raters call toxic. Claude never saw a label and applies `policy.md`,
   which is stricter about name-calling and contempt and looser about rude words
   aimed at content. Measured against Jigsaw labels, that difference counts as error.
2. **Dev was too small to tune on.** Both models dropped from dev to test (baseline
   0.844 → 0.751, Claude 0.833 → 0.701). Claude dropped more, which fits the
   contempt rule having been tuned on two dev comments.
3. **What I'd do next:** narrow the contempt rule (name-calling and mockery count;
   criticism of someone's knowledge or conduct doesn't), tune on a larger dev set,
   and have a second person relabel a sample of the disagreements to measure how
   much of the gap is label noise.
