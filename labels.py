"""Transparency label generation (planning.md §3).

Maps an (attribution, confidence) pair to the exact plain-language text a reader
sees. Rule: confidence < HIGH_CONFIDENCE always renders the *uncertain* label,
even for an ai/human bucket — we refuse to display a high-confidence claim we do
not have. This is the false-positive safeguard surfaced at the UX layer.
"""

HIGH_CONFIDENCE = 0.75

_AI = (
    "🤖 Likely AI-generated. Our analysis found strong signals that this text was "
    "produced by an AI system (confidence: {confidence}). This is an automated "
    "estimate, not a certainty. If you wrote this yourself, you can appeal this assessment."
)

_HUMAN = (
    "✍️ Likely human-written. Our analysis found signals consistent with human "
    "authorship (confidence: {confidence}). This is an automated estimate and is "
    "provided for context only."
)

_UNCERTAIN = (
    "❓ Uncertain attribution. Our signals disagree or are inconclusive for this text "
    "(confidence: {confidence}), so we are not labeling it as AI or human. AI-detection "
    "is imperfect — treat this as low-confidence context, not a verdict. Creators can "
    "request a review."
)


def make_label(attribution: str, confidence: float) -> dict:
    """Return {'variant': str, 'text': str}. variant is one of
    'high_confidence_ai' | 'high_confidence_human' | 'uncertain'."""
    if confidence < HIGH_CONFIDENCE:
        return {"variant": "uncertain", "text": _UNCERTAIN.format(confidence=confidence)}

    if attribution == "likely_ai":
        return {"variant": "high_confidence_ai", "text": _AI.format(confidence=confidence)}
    if attribution == "likely_human":
        return {"variant": "high_confidence_human", "text": _HUMAN.format(confidence=confidence)}

    # attribution == "uncertain" but confidence somehow high -> still uncertain text
    return {"variant": "uncertain", "text": _UNCERTAIN.format(confidence=confidence)}
