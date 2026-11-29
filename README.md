# AI Programming Quiz System

This academic Flask project presents programming quiz questions, scores answers, and drafts additional questions with a local Ollama model. MongoDB stores manual and generated questions. The original presentation and commit history capture the academic work and its collaboration context.

## Run locally

Open PowerShell in the repository root. To run the application, you also need a MongoDB instance and a running Ollama service. The unit tests need only the Python dependencies.

```powershell
Set-Location 'Structural programming project'
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
```

Copy `.env.example` to `.env` on first setup. Set `FLASK_SECRET_KEY` to a randomly generated value and `MONGO_URI` to the instance for this demo. For an unauthenticated MongoDB instance bound to your own loopback interface, use `mongodb://127.0.0.1:27017`. You can set the optional database and collection names to use a separate demo database.

Start Ollama, then pull the model and start Flask:

```powershell
ollama pull gemma3:1b
.\.venv\Scripts\python app.py
```

Open `http://127.0.0.1:5000`, then add or generate questions to fill a new collection.

## Run the tests

```powershell
.\.venv\Scripts\python -m unittest discover -s tests -v
```

The tests use mocks and synthetic data. They can run without a `.env` file or either service.

Ollama output is parsed as JSON and checked for required fields, nonempty choices, and an in-range integer answer index. Generated questions require four choices. Schema validation cannot check whether the marked answer is factually correct. Review generated questions before using them for teaching.

The application is a local academic demo. Its write routes have no authentication or authorization layer. Keep it bound to localhost. The historical SQLite asset is separate from the MongoDB-backed application.
