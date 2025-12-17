import json
import re
import requests
import ast
from datetime import datetime
from flask import Flask, render_template, request, jsonify

from pymongo import MongoClient
from bson.objectid import ObjectId

# =========================
# APP CONFIG
# =========================
app = Flask(__name__)
app.secret_key = "replace-this-with-a-better-secret"

# =========================
# OLLAMA CONFIG
# =========================
OLLAMA_API_URL = "http://localhost:11434/api/generate"
OLLAMA_MODEL = "gemma3:1b"

# =========================
# MONGODB ATLAS CONFIG
# =========================
MONGO_URI = (
    "mongodb+srv://ahmadmagedshaker2005_db_user:"
    "c2y0dEb8X0K9CbQH@vendorproject.i5lqnxs.mongodb.net/"
    "?retryWrites=true&w=majority&appName=VendorProject"
)

# Initialize MongoDB variables
mongo_db = None
questions_col = None
mongodb_connected = False

try:
    client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
    # Test connection
    client.admin.command('ping')
    print("✅ MongoDB connection successful!")
    
    mongo_db = client["Vendors"]
    questions_col = mongo_db["sandbox"]
    mongodb_connected = True
    
    # Initialize with sample questions if empty
    if questions_col.count_documents({}) == 0:
        sample_questions = [
            {
                "prompt": "What is the output of:\nprint(3 * 'Hi')",
                "options": ["HiHiHi", "3Hi", "Hi3", "Error"],
                "answer_index": 0,
                "source": "manual",
                "created_at": datetime.utcnow()
            },
            {
                "prompt": "Which keyword starts a function in Python?",
                "options": ["func", "define", "def", "function"],
                "answer_index": 2,
                "source": "manual",
                "created_at": datetime.utcnow()
            },
            {
                "prompt": "What does 'len([1,2,3])' return?",
                "options": ["2", "3", "0", "None"],
                "answer_index": 1,
                "source": "manual",
                "created_at": datetime.utcnow()
            }
        ]
        questions_col.insert_many(sample_questions)
        print(f"✅ Initialized with {len(sample_questions)} sample questions")
        
except Exception as e:
    print("=" * 60)
    print("❌ MongoDB Connection Failed!")
    print("=" * 60)
    print(f"Error: {e}")
    print("\n🔧 Troubleshooting Steps:")
    print("1. Check your MongoDB Atlas username and password")
    print("2. Verify Network Access settings in MongoDB Atlas")
    print("   - Add your IP address (0.0.0.0/0 for allow all)")
    print("3. Check Database Access settings")
    print("   - Make sure your user has read/write permissions")
    print("4. Verify the cluster is running")
    print("=" * 60)
    mongodb_connected = False

# =========================
# OLLAMA QUESTION GENERATOR
# =========================
def generate_question_with_ollama(topic="programming"):
    """Generate a question using Ollama with robust error handling"""
    prompt = f"""Generate a multiple-choice quiz question about {topic}. 
Return ONLY valid JSON in this exact format with no extra text:

{{"prompt": "Question text here", "options": ["Option 1", "Option 2", "Option 3", "Option 4"], "answer_index": 0}}

Rules:
- Return ONLY the JSON object, nothing else
- Use exactly 4 options
- answer_index must be 0, 1, 2, or 3
- No markdown, no code blocks, no explanations"""

    try:
        response = requests.post(
            OLLAMA_API_URL,
            json={
                "model": OLLAMA_MODEL,
                "prompt": prompt,
                "stream": False,
                "temperature": 0.7
            },
            timeout=60
        )
        
        if response.status_code != 200:
            print(f"Ollama API error: {response.status_code}")
            return None

        raw = response.json().get("response", "").strip()
        print(f"Raw Ollama response: {raw[:200]}...")
        
        # Remove markdown code blocks if present
        raw = re.sub(r'```json\s*', '', raw)
        raw = re.sub(r'```\s*', '', raw)
        raw = raw.strip()
        
        # Extract JSON from the response
        start = raw.find('{')
        end = raw.rfind('}') + 1
        
        if start == -1 or end <= start:
            print("No valid JSON structure found in response")
            return None

        json_str = raw[start:end]
        
        # Clean up the JSON string
        # Remove escaped quotes
        json_str = json_str.replace('\\"', '"')
        # Remove newlines and normalize whitespace
        json_str = ' '.join(json_str.split())
        # Remove trailing commas
        json_str = re.sub(r',\s*}', '}', json_str)
        json_str = re.sub(r',\s*]', ']', json_str)
        
        print(f"Cleaned JSON: {json_str[:300]}...")
        
        # Try parsing as JSON first
        data = None
        try:
            data = json.loads(json_str)
        except json.JSONDecodeError as e:
            print(f"JSON parse error: {e}")
            print(f"Trying alternative parsing method...")
            
            # Try using ast.literal_eval as fallback (more forgiving)
            try:
                # Replace true/false with True/False for Python
                json_str_py = json_str.replace('true', 'True').replace('false', 'False').replace('null', 'None')
                data = ast.literal_eval(json_str_py)
            except Exception as e2:
                print(f"Alternative parsing also failed: {e2}")
                return None
        
        if not data:
            return None
        
        # Validate the structure
        if not all(k in data for k in ["prompt", "options", "answer_index"]):
            print("Missing required keys in generated question")
            return None
            
        if not isinstance(data["options"], list) or len(data["options"]) < 2:
            print("Invalid options format")
            return None
        
        # Ensure exactly 4 options
        if len(data["options"]) > 4:
            data["options"] = data["options"][:4]
        elif len(data["options"]) < 4:
            # Pad with generic options if needed
            while len(data["options"]) < 4:
                data["options"].append(f"Option {len(data['options']) + 1}")
        
        # Ensure answer_index is valid
        try:
            answer_idx = int(data["answer_index"])
            if not (0 <= answer_idx < len(data["options"])):
                print(f"Invalid answer_index: {answer_idx}, defaulting to 0")
                answer_idx = 0
            data["answer_index"] = answer_idx
        except (ValueError, TypeError):
            print("Invalid answer_index value, defaulting to 0")
            data["answer_index"] = 0
        
        return data

    except requests.exceptions.RequestException as e:
        print(f"Request error: {e}")
        return None
    except Exception as e:
        print(f"Unexpected error in generate_question_with_ollama: {e}")
        import traceback
        traceback.print_exc()
        return None

# =========================
# ROUTES
# =========================
@app.route("/")
def index():
    """Serve the main HTML page"""
    return render_template("index.html")

# -------------------------
# GET QUESTIONS
# -------------------------
@app.route("/api/questions", methods=["GET"])
def api_get_questions():
    """Get all questions from MongoDB"""
    if not mongodb_connected:
        return jsonify({"error": "Database not connected"}), 503
    
    try:
        docs = questions_col.find().sort("created_at", 1)
        
        out = []
        for q in docs:
            out.append({
                "id": str(q["_id"]),
                "prompt": q["prompt"],
                "options": q["options"],
                "answer_index": q["answer_index"],
                "source": q.get("source", "manual")
            })
        
        return jsonify(out)
    except Exception as e:
        print(f"Error fetching questions: {e}")
        return jsonify({"error": str(e)}), 500

# -------------------------
# SUBMIT ANSWERS
# -------------------------
@app.route("/api/submit", methods=["POST"])
def api_submit():
    """Submit quiz answers and get results"""
    if not mongodb_connected:
        return jsonify({"error": "Database not connected"}), 503
    
    try:
        data = request.json or {}
        answers = data.get("answers", {})
        
        docs = list(questions_col.find().sort("created_at", 1))
        total = len(docs)
        correct = 0
        details = []

        for q in docs:
            qid = str(q["_id"])
            selected = answers.get(f"q_{qid}")
            
            try:
                user_idx = int(selected) if selected is not None else None
            except (ValueError, TypeError):
                user_idx = None

            correct_index = q["answer_index"]
            is_correct = (user_idx == correct_index)
            
            if is_correct:
                correct += 1

            details.append({
                "id": str(q["_id"]),
                "prompt": q["prompt"],
                "options": q["options"],
                "selected": user_idx,
                "correct_index": correct_index,
                "is_correct": is_correct
            })

        return jsonify({
            "score": {"correct": correct, "total": total},
            "details": details
        })
    except Exception as e:
        print(f"Error submitting answers: {e}")
        return jsonify({"error": str(e)}), 500

# -------------------------
# GENERATE QUESTIONS (AI)
# -------------------------
@app.route("/api/admin/generate", methods=["POST"])
def api_admin_generate():
    """Generate questions using Ollama AI"""
    if not mongodb_connected:
        return jsonify({"error": "Database not connected"}), 503
    
    try:
        data = request.json or {}
        topic = data.get("topic", "programming")
        count = min(int(data.get("count", 1)), 10)

        generated = []
        failed = 0

        for i in range(count):
            print(f"\n{'='*60}")
            print(f"Generating question {i+1}/{count} about '{topic}'...")
            print('='*60)
            
            question_data = generate_question_with_ollama(topic)
            
            if question_data:
                try:
                    doc = {
                        "prompt": question_data["prompt"],
                        "options": question_data["options"],
                        "answer_index": int(question_data["answer_index"]),
                        "source": "ai-generated",
                        "created_at": datetime.utcnow()
                    }
                    
                    result = questions_col.insert_one(doc)
                    print(f"✅ Question {i+1} saved with ID: {result.inserted_id}")
                    
                    # Return clean data without ObjectId
                    generated.append({
                        "prompt": doc["prompt"],
                        "options": doc["options"],
                        "answer_index": doc["answer_index"],
                        "source": doc["source"]
                    })
                except Exception as e:
                    print(f"MongoDB insert error: {e}")
                    failed += 1
            else:
                print(f"❌ Failed to generate question {i+1}")
                failed += 1

        return jsonify({
            "success": len(generated),
            "failed": failed,
            "questions": generated
        })
    except Exception as e:
        print(f"Generate error: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500

# -------------------------
# ADD QUESTION (MANUAL)
# -------------------------
@app.route("/api/admin/add", methods=["POST"])
def api_admin_add():
    """Manually add a question to MongoDB"""
    if not mongodb_connected:
        return jsonify({"error": "Database not connected"}), 503
    
    try:
        data = request.json or {}

        prompt = (data.get("prompt") or "").strip()
        options = data.get("options") or []
        answer_index = data.get("answer_index")

        if not prompt or not isinstance(options, list) or len(options) < 2:
            return jsonify({"error": "Invalid input: provide prompt + at least 2 options"}), 400

        try:
            answer_index = int(answer_index)
        except (ValueError, TypeError):
            return jsonify({"error": "answer_index must be an integer"}), 400

        if not (0 <= answer_index < len(options)):
            return jsonify({"error": "answer_index out of range"}), 400

        # Clean options
        options = [opt.strip() for opt in options if opt and str(opt).strip()]
        
        if len(options) < 2:
            return jsonify({"error": "At least 2 non-empty options required"}), 400

        doc = {
            "prompt": prompt,
            "options": options,
            "answer_index": answer_index,
            "source": "manual",
            "created_at": datetime.utcnow()
        }

        questions_col.insert_one(doc)
        return jsonify({"ok": True})
    except Exception as e:
        print(f"Add question error: {e}")
        return jsonify({"error": str(e)}), 500

# -------------------------
# DELETE QUESTION
# -------------------------
@app.route("/api/admin/delete/<qid>", methods=["DELETE"])
def api_admin_delete(qid):
    """Delete a question from MongoDB"""
    if not mongodb_connected:
        return jsonify({"error": "Database not connected"}), 503
    
    try:
        result = questions_col.delete_one({"_id": ObjectId(qid)})
        
        if result.deleted_count > 0:
            return jsonify({"ok": True})
        else:
            return jsonify({"error": "Question not found"}), 404
    except Exception as e:
        print(f"Delete error: {e}")
        return jsonify({"error": str(e)}), 500

# -------------------------
# OLLAMA STATUS
# -------------------------
@app.route("/api/ollama/status", methods=["GET"])
def api_ollama_status():
    """Check if Ollama is running and available"""
    try:
        response = requests.get("http://localhost:11434/api/tags", timeout=3)
        if response.status_code == 200:
            models = response.json().get("models", [])
            return jsonify({
                "available": True,
                "model": OLLAMA_MODEL,
                "models": [m.get("name") for m in models]
            })
    except Exception as e:
        print(f"Ollama status error: {e}")

    return jsonify({
        "available": False,
        "model": OLLAMA_MODEL,
        "error": "Ollama not running or not accessible"
    })

# =========================
# RUN
# =========================
if __name__ == "__main__":
    print("=" * 60)
    print("🚀 Starting Flask Quiz App")
    print("=" * 60)
    
    if mongodb_connected:
        print(f"✅ Database: {mongo_db.name}")
        print(f"✅ Collection: {questions_col.name}")
        print(f"✅ Questions count: {questions_col.count_documents({})}")
    else:
        print("❌ MongoDB: Not connected")
        print("⚠️  App will run but database features won't work")
    
    print(f"🤖 Ollama Model: {OLLAMA_MODEL}")
    print(f"🌐 Server: http://localhost:5000")
    print("=" * 60)
    
    app.run(debug=True, host="0.0.0.0", port=5000)