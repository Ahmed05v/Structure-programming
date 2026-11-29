# Language Learning Sandbox

This academic Flask project presents programming quiz questions, scores answers, and drafts additional questions with a local Ollama model. MongoDB stores manual and generated questions. The original presentation and commit history capture the academic work and its collaboration context.

## Run locally

Open PowerShell in the repository root.

```powershell
Set-Location 'Structural programming project'
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item .env.example .env
ollama pull gemma3:1b
```

Set `MONGO_URI` to a MongoDB instance and `FLASK_SECRET_KEY` to a randomly generated value in `.env`. Set the optional database and collection names if you are reconnecting a previously populated database. Start Ollama separately and run:

```powershell
.\.venv\Scripts\python app.py
.\.venv\Scripts\python -m unittest discover -s tests -v
```

Open `http://127.0.0.1:5000`, then add or generate questions to fill a new collection. The tests use service mocks and synthetic data.

Ollama output is parsed as JSON and checked for required fields, nonempty choices, and an in-range integer answer index. Generated questions require four choices. Schema validation cannot check whether the marked answer is factually correct. Review generated questions before using them for teaching.

The application is a local academic demo. Its write routes have no authentication or authorization layer. Keep it bound to localhost. The historical SQLite asset is separate from the MongoDB-backed application.
