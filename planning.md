# Provenance Guard — Planning & Spec

A backend service that classifies submitted text as human- or AI-written, scores its
confidence honestly, surfaces a plain-language transparency label, and gives creators a
path to appeal. Written **before** implementation; this document is the source of truth
for code generation in Milestones 3–5.

---

## 1. Detection signals

Two **independent** signals — one semantic, one structural — combined into a single score.

### Signal 1 — LLM classifier (Groq, `llama-3.3-70b-versatile`)
- **Measures:** holistic semantic + stylistic coherence — does the text *read* like AI?
- **Why it differs:** AI prose tends to be fluent, evenly hedged, structurally "balanced,"
  and generically safe. The model is asked to judge this directly.
- **Output:** `llm_score` — float in `[0,1]` = P(AI-generated). We prompt for a strict JSON
  response `{"ai_probability": <0-1>, "reasoning": "<short>"}` and parse it.
- **Blind spot:** lightly-edited AI can pass; **non-native or highly formal human writing
  reads "AI-like" → false positive.** Also non-deterministic and rate-limited.

### Signal 2 — Stylometric heuristics (pure Python, no external libs)
- **Measures:** statistical *structure* of the text via three sub-metrics:
  1. **Sentence-length variance (burstiness)** — humans vary sentence length wildly; AI is uniform.
  2. **Type-token ratio (TTR)** — vocabulary diversity; AI reuses safe vocabulary.
  3. **Punctuation density** — humans use irregular punctuation (dashes, ellipses, "?!"); AI is even.
- **Why it differs:** AI text is *low-variance and predictable*; human text is bursty and irregular.
- **Output:** `stylo_score` — float in `[0,1]` = P(AI), from normalizing + averaging the sub-metrics
  (low variance / low TTR / low punctuation-irregularity → higher AI score).
- **Blind spot:** **unreliable on short text** (< ~40 words the stats are unstable); a repetitive,
  simple-vocabulary human **poem can look "uniform" → false positive.**

### Combining them
```
combined   = 0.60 * llm_score + 0.40 * stylo_score     # LLM weighted higher (more reliable)
agreement  = 1 - abs(llm_score - stylo_score)          # 1 = signals agree, 0 = total disagreement
```
LLM gets the heavier weight because it captures meaning the stylometry can't; stylometry is the
independent structural check that catches confident-but-wrong LLM calls. **Disagreement between
the signals pulls the result toward "uncertain"** (see §2).

---

## 2. Uncertainty representation

**Design decision first:** a reported `confidence` of ~0.5 must mean *"the system genuinely does
not know"* — never a coin-flip dressed up as an answer. We communicate uncertainty, we don't hide it.

### Mapping raw signals → calibrated confidence
1. `combined` (P(AI)) drives the **attribution bucket** with **asymmetric thresholds** —
   it is deliberately *harder* to accuse someone of AI than to clear them, because on a writing
   platform a false positive (calling a human's work AI) is the worst outcome:

   | combined (P(AI)) | attribution    |
   |------------------|----------------|
   | `>= 0.70`        | `likely_ai`    |
   | `0.35 – 0.70`    | `uncertain`    |
   | `<= 0.35`        | `likely_human` |

   The AI threshold (0.70) sits far above 0.5; the human threshold (0.35) is closer, so borderline
   cases fall into **uncertain**, not **AI**.

2. **Reported confidence** = certainty in the *chosen label*, dampened by signal disagreement:
   ```
   raw_certainty = combined              if likely_ai
                 = 1 - combined          if likely_human
                 = 2*abs(combined-0.5)   if uncertain   # ~0 in the dead center, rises toward edges; stays low
   confidence    = round(0.5 + (raw_certainty - 0.5) * agreement, 2)   # disagreement pulls toward 0.5
   ```
   So when the two signals disagree, confidence is dragged toward 0.5 even if `combined` looks
   decisive. **A 0.51 and a 0.95 therefore produce different labels** (uncertain vs. high-confidence).

### How we'll test it's meaningful
Four canonical inputs (clear-AI, clear-human, formal-human borderline, edited-AI borderline) must
produce **monotonic, well-separated** scores and land in **at least 3 distinct buckets**. Logged in README.

---

## 3. Transparency label design

Three variants. None *accuses*; all are readable by a non-technical person and every one names the
appeal path. (Exact strings — copied verbatim into README and returned by the API.)

**High-confidence AI** (`likely_ai`, confidence ≥ 0.75):
> 🤖 **Likely AI-generated.** Our analysis found strong signals that this text was produced by an
> AI system (confidence: {confidence}). This is an automated estimate, not a certainty. If you
> wrote this yourself, you can appeal this assessment.

**High-confidence human** (`likely_human`, confidence ≥ 0.75):
> ✍️ **Likely human-written.** Our analysis found signals consistent with human authorship
> (confidence: {confidence}). This is an automated estimate and is provided for context only.

**Uncertain** (`uncertain`, OR any result with confidence < 0.75):
> ❓ **Uncertain attribution.** Our signals disagree or are inconclusive for this text
> (confidence: {confidence}), so we are **not** labeling it as AI or human. AI-detection is
> imperfect — treat this as low-confidence context, not a verdict. Creators can request a review.

> Note: confidence < 0.75 always renders the **uncertain** label even if the bucket is ai/human —
> we refuse to show a high-confidence claim we don't have.

---

## 4. Appeals workflow

- **Who:** the creator of a submission (referenced by `content_id` from their `/submit` response).
- **They provide:** `content_id` + `creator_reasoning` (free text, e.g. "I'm a non-native speaker,
  my style is formal but this is mine").
- **System does, on `POST /appeal`:**
  1. Look up `content_id` in storage (404 if unknown).
  2. Update that content's `status` → `"under_review"`.
  3. Write an **appeal audit-log row** beside the original decision (same content_id, original
     scores preserved, `event="appeal"`, `appeal_reasoning` populated, timestamp).
  4. Return confirmation `{content_id, status:"under_review", message}`.
- **No automated re-classification** (out of scope).
- **A human reviewer opening the queue** would see, per appealed item: original text, original
  attribution + confidence + both signal scores, the creator's reasoning, and timestamps — all
  available via `GET /log` filtered to `status="under_review"`.

---

## 5. Anticipated edge cases (where we score poorly)

1. **Short, sparse poems with heavy repetition & simple vocab** — stylometry reads low variance +
   low TTR as "uniform → AI", and < 40 words makes the stats unstable. A human haiku could be
   mislabeled. *Mitigation:* disagreement-damping + a short-text caveat; never a high-confidence AI call.
2. **Non-native / formal human writing** (the false-positive trace) — both signals can drift AI-ward
   on evenly-structured formal prose. *Mitigation:* asymmetric thresholds (0.70 to accuse) + the
   appeal path surfaced directly in the label.
3. *(Secondary)* **Lightly-edited AI** — a human pass adds burstiness that fools stylometry and
   softens the LLM read; correctly lands mid-range as **uncertain** (a feature, not a bug).

---

## Architecture

```
SUBMISSION FLOW
  client --(text, creator_id)--> [POST /submit]
                                      |
                            [Rate Limiter] --over limit--> 429
                                      | text
                          +-----------+-----------+
                          | LLM signal | Stylometry |   (independent)
                          +-----------+-----------+
                       llm_score(0-1)   stylo_score(0-1)
                                      |
                          [Confidence Scorer] --combined + attribution + confidence-->
                                      |
                          [Label Generator] --label text-->
                                      |
                          [Audit Log (SQLite)]  <-- writes row
                                      |
                          JSON response --> client

APPEAL FLOW
  client --(content_id, reasoning)--> [POST /appeal]
                                      |
                          [lookup content_id] --not found--> 404
                                      | set status="under_review"
                          [Audit Log] <-- appeal row beside original decision
                                      |
                          JSON confirmation --> client
```

**Narrative:** On submission, raw text passes the rate limiter, then runs through two independent
signals (semantic LLM + structural stylometry); the scorer combines them with asymmetric,
false-positive-averse thresholds into an attribution + confidence, the label generator turns that
into plain-language text, and the whole decision is persisted to the SQLite audit log before being
returned. On appeal, the creator's `content_id` + reasoning flip the stored status to
`under_review` and append an appeal row beside the original decision in the same log.

---

## AI Tool Plan

**M3 — submission endpoint + first signal**
- *Provide:* §1 (signals) + Architecture diagram + §4's API contract.
- *Ask for:* Flask app skeleton with `POST /submit` stub, the Groq `llm_signal()` function
  returning `{ai_probability, reasoning}`, SQLite audit-log helper, `GET /log`.
- *Verify:* call `llm_signal()` directly on 3 inputs and inspect raw output before wiring it in;
  confirm route returns `content_id` + a structured log row exists.

**M4 — second signal + confidence scoring**
- *Provide:* §1 + §2 (uncertainty) + diagram.
- *Ask for:* `stylo_signal()` (variance + TTR + punctuation) and `score()` combining both per §2's
  formulas/thresholds.
- *Verify:* the 4 canonical test inputs hit ≥3 buckets and are monotonic; check generated thresholds
  match §2 exactly (AI tools drift); log records both individual scores.

**M5 — production layer**
- *Provide:* §3 (label variants) + §4 (appeals) + diagram.
- *Ask for:* `make_label()` mapping confidence→exact text, `POST /appeal` endpoint, Flask-Limiter config.
- *Verify:* all 3 label variants reachable; appeal flips status to `under_review` and logs reasoning;
  rate limit returns 429 after the cap.

---

*Stretch features: update this section before starting any. None started yet.*
