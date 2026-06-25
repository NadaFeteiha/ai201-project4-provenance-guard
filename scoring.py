"""Confidence scoring — combine the two signals into one calibrated result.

Implements planning.md §2 exactly:
  combined   = 0.60*llm + 0.40*stylo            (LLM weighted higher)
  agreement  = 1 - |llm - stylo|                (signal disagreement -> uncertainty)
  asymmetric thresholds (false-positive averse): AI needs >=0.70, human <=0.35
  reported confidence = certainty in the chosen label, dampened by disagreement
"""

# --- thresholds (asymmetric: harder to accuse of AI than to clear) ---
AI_THRESHOLD = 0.70
HUMAN_THRESHOLD = 0.35

LLM_WEIGHT = 0.60
STYLO_WEIGHT = 0.40


def score(llm_score: float, stylo_score: float) -> dict:
    combined = LLM_WEIGHT * llm_score + STYLO_WEIGHT * stylo_score
    agreement = 1 - abs(llm_score - stylo_score)

    if combined >= AI_THRESHOLD:
        attribution = "likely_ai"
        raw_certainty = combined
    elif combined <= HUMAN_THRESHOLD:
        attribution = "likely_human"
        raw_certainty = 1 - combined
    else:
        attribution = "uncertain"
        # we are by definition NOT sure: certainty bottoms out (~0) in the dead
        # center and only rises toward the band edges, staying low throughout so
        # an uncertain verdict always reads as low-confidence to the user.
        raw_certainty = 2 * abs(combined - 0.5)

    # disagreement drags confidence toward 0.5 even if `combined` looks decisive
    confidence = 0.5 + (raw_certainty - 0.5) * agreement
    confidence = round(max(0.0, min(1.0, confidence)), 2)

    return {
        "combined": round(combined, 4),
        "attribution": attribution,
        "confidence": confidence,
        "agreement": round(agreement, 3),
    }
