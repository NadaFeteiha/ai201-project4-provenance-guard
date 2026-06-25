"""Provenance Guard — Flask API.

Milestone 3: POST /submit (LLM signal only), GET /log, SQLite audit log.
Confidence scoring (M4), the second signal (M4), labels + appeals + rate
limiting (M5) are layered in next.
"""
import uuid
from flask import Flask, request, jsonify
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

import audit
from signals import llm_signal, stylo_signal
from scoring import score
from labels import make_label

app = Flask(__name__)
audit.init_db()

# Rate limiting — see README for chosen limits and reasoning.
limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=[],
    storage_uri="memory://",
)


@app.route("/submit", methods=["POST"])
@limiter.limit("10 per minute;100 per day")
def submit():
    body = request.get_json(silent=True) or {}
    text = (body.get("text") or "").strip()
    creator_id = body.get("creator_id")

    if not text:
        return jsonify({"error": "Missing required field: text"}), 400
    if not creator_id:
        return jsonify({"error": "Missing required field: creator_id"}), 400

    content_id = str(uuid.uuid4())

    # --- Signal 1: LLM (semantic) ---
    llm = llm_signal(text)
    llm_score = llm["ai_probability"]

    # --- Signal 2: stylometry (structural) ---
    stylo = stylo_signal(text)
    stylo_score = stylo["ai_probability"]

    # --- combine into calibrated confidence + attribution ---
    result = score(llm_score, stylo_score)

    # --- transparency label ---
    label = make_label(result["attribution"], result["confidence"])

    audit.log_classification({
        "content_id": content_id,
        "creator_id": creator_id,
        "text": text,
        "attribution": result["attribution"],
        "confidence": result["confidence"],
        "llm_score": llm_score,
        "stylo_score": stylo_score,
        "signals_used": ["llm", "stylometry"],
    })

    return jsonify({
        "content_id": content_id,
        "attribution": result["attribution"],
        "confidence": result["confidence"],
        "combined_score": result["combined"],
        "signals": {
            "llm": {"ai_probability": llm_score, "reasoning": llm["reasoning"], "available": llm["available"]},
            "stylometry": {"ai_probability": stylo_score, "metrics": stylo["metrics"]},
            "agreement": result["agreement"],
        },
        "label": label["text"],
        "label_variant": label["variant"],
    }), 200


@app.route("/appeal", methods=["POST"])
def appeal():
    body = request.get_json(silent=True) or {}
    content_id = body.get("content_id")
    reasoning = (body.get("creator_reasoning") or "").strip()

    if not content_id:
        return jsonify({"error": "Missing required field: content_id"}), 400
    if not reasoning:
        return jsonify({"error": "Missing required field: creator_reasoning"}), 400

    original = audit.log_appeal(content_id, reasoning)
    if original is None:
        return jsonify({"error": f"No classification found for content_id {content_id}"}), 404

    return jsonify({
        "content_id": content_id,
        "status": "under_review",
        "message": "Your appeal has been received and the content is now under review.",
        "original_attribution": original["attribution"],
        "original_confidence": original["confidence"],
    }), 200


@app.route("/log", methods=["GET"])
def get_log():
    return jsonify({"entries": audit.recent_entries(limit=20)})


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"})


if __name__ == "__main__":
    app.run(debug=True, port=5000)
