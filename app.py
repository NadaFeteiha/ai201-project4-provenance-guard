"""Provenance Guard — Flask API.

Milestone 3: POST /submit (LLM signal only), GET /log, SQLite audit log.
Confidence scoring (M4), the second signal (M4), labels + appeals + rate
limiting (M5) are layered in next.
"""
import uuid
from flask import Flask, request, jsonify

import audit
from signals import llm_signal, stylo_signal
from scoring import score

app = Flask(__name__)
audit.init_db()


@app.route("/submit", methods=["POST"])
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

    label = "Classification complete (label text added in Milestone 5)."  # M5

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
        "label": label,
    }), 200


@app.route("/log", methods=["GET"])
def get_log():
    return jsonify({"entries": audit.recent_entries(limit=20)})


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"})


if __name__ == "__main__":
    app.run(debug=True, port=5000)
