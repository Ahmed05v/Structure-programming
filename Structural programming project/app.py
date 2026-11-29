import json
import os
from datetime import datetime, timezone

import requests
from bson.objectid import ObjectId
from dotenv import load_dotenv
from flask import Flask, current_app, jsonify, render_template, request
from pymongo import MongoClient
from pymongo.errors import PyMongoError


def validate_question(data, *, generated=False):
    if not isinstance(data, dict):
        raise ValueError("Expected a question object")
    prompt = data.get("prompt")
    options = data.get("options")
    index = data.get("answer_index")
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 4000:
        raise ValueError("Provide a question between 1 and 4000 characters")
    if not isinstance(options, list) or not 2 <= len(options) <= 10:
        raise ValueError("Provide between two and ten choices")
    if generated and len(options) != 4:
        raise ValueError("Generated questions require four choices")
    if any(not isinstance(choice, str) or not choice.strip() or len(choice) > 1000 for choice in options):
        raise ValueError("Each choice must be nonempty and at most 1000 characters")
    if type(index) is not int or not 0 <= index < len(options):
        raise ValueError("answer_index must identify an existing choice")
    return {"prompt": prompt.strip(), "options": [choice.strip() for choice in options], "answer_index": index}


def parse_model_question(raw):
    if not isinstance(raw, str):
        raise ValueError("Expected JSON text")
    return validate_question(json.loads(raw), generated=True)


def generate_question(topic):
    config = current_app.config
    response = requests.post(
        f"{config['OLLAMA_URL']}/api/generate",
        json={
            "model": config["OLLAMA_MODEL"],
            "prompt": (
                f"Write a multiple-choice quiz question about {topic}. "
                'Return one JSON object with "prompt", "options" (exactly four strings), '
                'and "answer_index" (a zero-based integer).'
            ),
            "format": "json",
            "stream": False,
        },
        timeout=(3, 60),
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("Expected an Ollama response object")
    return parse_model_question(payload.get("response"))


def create_app(config=None):
    load_dotenv()
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=os.getenv("FLASK_SECRET_KEY"),
        MONGO_URI=os.getenv("MONGO_URI"),
        MONGO_DATABASE=os.getenv("MONGO_DATABASE", "language_learning"),
        MONGO_COLLECTION=os.getenv("MONGO_COLLECTION", "questions"),
        OLLAMA_URL=os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/"),
        OLLAMA_MODEL=os.getenv("OLLAMA_MODEL", "gemma3:1b"),
        TRUSTED_HOSTS=['127.0.0.1', 'localhost'],
        MAX_CONTENT_LENGTH=64 * 1024,
    )
    if config:
        app.config.update(config)
    if not app.config["SECRET_KEY"] or not app.config["MONGO_URI"]:
        raise RuntimeError("Set FLASK_SECRET_KEY and MONGO_URI before starting the quiz app.")
    try:
        mongo = MongoClient(app.config["MONGO_URI"], connect=False, serverSelectionTimeoutMS=5000)
        questions = mongo[app.config["MONGO_DATABASE"]][app.config["MONGO_COLLECTION"]]
    except (PyMongoError, ValueError):
        raise RuntimeError("MongoDB configuration is invalid.") from None

    @app.errorhandler(PyMongoError)
    def database_unavailable(_error):
        app.logger.warning("Quiz database operation failed")
        return jsonify(error="Quiz database is unavailable"), 503

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/api/questions")
    def list_questions():
        return jsonify([
            {"id": str(row["_id"]), "prompt": row["prompt"], "options": row["options"],
             "answer_index": row["answer_index"], "source": row.get("source", "manual")}
            for row in questions.find().sort("created_at", 1)
        ])

    @app.post("/api/submit")
    def submit():
        data = request.get_json(silent=True)
        answers = data.get("answers") if isinstance(data, dict) else None
        if not isinstance(answers, dict):
            return jsonify(error="Provide an answers object"), 400
        details = []
        for row in questions.find().sort("created_at", 1):
            question_id = str(row["_id"])
            selected = answers.get(f"q_{question_id}")
            if isinstance(selected, str) and selected.isascii() and selected.isdecimal() and len(selected) < 3:
                selected = int(selected)
            if type(selected) is not int or not 0 <= selected < len(row["options"]):
                selected = None
            details.append({
                "id": question_id, "prompt": row["prompt"], "options": row["options"],
                "selected": selected, "correct_index": row["answer_index"],
                "is_correct": selected == row["answer_index"],
            })
        return jsonify(score={"correct": sum(row["is_correct"] for row in details), "total": len(details)}, details=details)

    @app.post("/api/admin/generate")
    def generate():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error="Provide a JSON object"), 400
        topic = data.get("topic", "programming")
        count = data.get("count", 1)
        if not isinstance(topic, str) or not 1 <= len(topic.strip()) <= 200 or type(count) is not int or not 1 <= count <= 10:
            return jsonify(error="Provide a topic and a question count from 1 to 10"), 400
        generated = []
        for _ in range(count):
            try:
                generated.append(generate_question(topic.strip()))
            except (ValueError, requests.RequestException):
                app.logger.warning("Ollama generated an unusable question or was unavailable")
        for quiz in generated:
            quiz["source"] = "ai-generated"
        if generated:
            questions.insert_many([{**quiz, "created_at": datetime.now(timezone.utc)} for quiz in generated])
        return jsonify(success=len(generated), failed=count - len(generated), questions=generated)

    @app.post("/api/admin/add")
    def add():
        try:
            quiz = validate_question(request.get_json(silent=True))
        except ValueError as error:
            return jsonify(error=str(error)), 400
        questions.insert_one({**quiz, "source": "manual", "created_at": datetime.now(timezone.utc)})
        return jsonify(ok=True)

    @app.delete("/api/admin/delete/<qid>")
    def delete(qid):
        if not ObjectId.is_valid(qid):
            return jsonify(error="Invalid question ID"), 400
        if not questions.delete_one({"_id": ObjectId(qid)}).deleted_count:
            return jsonify(error="Question not found"), 404
        return jsonify(ok=True)

    @app.get("/api/ollama/status")
    def ollama_status():
        model = app.config["OLLAMA_MODEL"]
        try:
            response = requests.get(f"{app.config['OLLAMA_URL']}/api/tags", timeout=3)
            response.raise_for_status()
            payload = response.json()
            models = payload.get("models") if isinstance(payload, dict) else None
            if not isinstance(models, list):
                raise ValueError("Expected an Ollama model list")
            return jsonify(available=True, model=model, models=[
                item["name"] for item in models if isinstance(item, dict) and isinstance(item.get("name"), str)
            ])
        except (ValueError, requests.RequestException):
            return jsonify(available=False, model=model, error="Ollama is unavailable")

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5000)
