"""Provenance Guard — Flask API.

Milestone 3: POST /submit (LLM signal only), GET /log, SQLite audit log.
Confidence scoring (M4), the second signal (M4), labels + appeals + rate
limiting (M5) are layered in next.
"""
import uuid
from flask import Flask, request, jsonify

import audit
from signals import llm_signal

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

    # --- Signal 1: LLM ---
    llm = llm_signal(text)
    llm_score = llm["ai_probability"]

    # --- Placeholders until M4/M5 ---
    confidence = round(llm_score, 2)          # provisional; real scoring in M4
    attribution = "pending"                   # real bucketing in M4
    label = "Classification in progress (scoring added in Milestone 4)."

    audit.log_classification({
        "content_id": content_id,
        "creator_id": creator_id,
        "text": text,
        "attribution": attribution,
        "confidence": confidence,
        "llm_score": llm_score,
        "stylo_score": None,
        "signals_used": ["llm"],
    })

    return jsonify({
        "content_id": content_id,
        "attribution": attribution,
        "confidence": confidence,
        "signals": {"llm": llm_score, "llm_reasoning": llm["reasoning"]},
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
