import json
import unittest
from unittest.mock import MagicMock, patch

import requests
from pymongo.errors import ServerSelectionTimeoutError

from app import create_app, parse_model_question


QUESTION = {"prompt": "Which keyword defines a Python function?", "options": ["def", "fn", "func", "function"], "answer_index": 0}


class ModelResponseTests(unittest.TestCase):
    def test_valid_json(self):
        self.assertEqual(parse_model_question(json.dumps(QUESTION)), QUESTION)

    def test_invalid_json(self):
        with self.assertRaises(ValueError):
            parse_model_question("{malformed")

    def test_missing_keys(self):
        with self.assertRaises(ValueError):
            parse_model_question('{"prompt":"Sample"}')

    def test_invalid_answer_indexes(self):
        for index in (-1, 4, "0", True):
            with self.subTest(index=index), self.assertRaises(ValueError):
                parse_model_question(json.dumps({**QUESTION, "answer_index": index}))

    def test_incorrect_number_of_choices(self):
        for options in (["a", "b"], ["a", "b", "c", "d", "e"]):
            with self.subTest(options=options), self.assertRaises(ValueError):
                parse_model_question(json.dumps({**QUESTION, "options": options}))


class RouteTests(unittest.TestCase):
    def setUp(self):
        with patch("app.MongoClient") as mongo:
            app = create_app({"TESTING": True, "SECRET_KEY": "synthetic-test-key", "MONGO_URI": "mongodb://localhost"})
            self.questions = mongo.return_value.__getitem__.return_value.__getitem__.return_value
        self.client = app.test_client()

    @patch("app.requests.post", side_effect=requests.ConnectionError("internal detail"))
    def test_ollama_connection_failure(self, _post):
        response = self.client.post("/api/admin/generate", json={"count": 2})
        self.assertEqual(response.get_json(), {"failed": 2, "questions": [], "success": 0})
        self.questions.insert_many.assert_not_called()

    @patch("app.requests.post")
    def test_model_question_persisted(self, post):
        post.return_value = MagicMock(**{"json.return_value": {"response": json.dumps(QUESTION)}})
        response = self.client.post("/api/admin/generate", json={"count": 1})
        self.assertEqual(response.get_json()["success"], 1)
        self.questions.insert_many.assert_called_once()

    def test_database_failure_is_redacted(self):
        self.questions.find.side_effect = ServerSelectionTimeoutError("internal connection detail")
        response = self.client.get("/api/questions")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.get_json(), {"error": "Quiz database is unavailable"})

    def test_manual_choices_are_not_reindexed(self):
        response = self.client.post("/api/admin/add", json={**QUESTION, "options": ["", "b", "c", "d"]})
        self.assertEqual(response.status_code, 400)
        self.questions.insert_one.assert_not_called()
