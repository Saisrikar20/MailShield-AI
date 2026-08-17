import unittest
import tempfile
import os
import mail_rag

class TestRAG(unittest.TestCase):
    def test_tokenize(self):
        tokens = mail_rag._tokenize("Hello World! This is a TEST 123.")
        self.assertIn("hello", tokens)
        self.assertIn("world", tokens)
        self.assertIn("test", tokens)

    def test_cosine_similarity(self):
        vec1 = {"exam": 2, "timetable": 1, "cat": 1}
        vec2 = {"exam": 1, "timetable": 2, "cat": 1}
        sim = mail_rag._cosine_similarity(vec1, vec2)
        self.assertGreaterEqual(sim, 0.8)
        self.assertLessEqual(sim, 1.0)

        vec3 = {"sports": 3, "cricket": 2}
        sim_zero = mail_rag._cosine_similarity(vec1, vec3)
        self.assertEqual(sim_zero, 0.0)

    def test_rag_engine_index_and_search(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            store_file = os.path.join(tmp_dir, "test_vector_store.json")
            engine = mail_rag.MailRAGEngine(store_path=store_file)

            engine.index_email(
                email_id="101",
                subject="CAT-1 AI-DS Exam Timetable",
                sender="coe@rajalakshmi.edu.in",
                body="Timetable attached for first year",
                label="IMPORTANT",
                is_golden=True,
            )

            results = engine.search_inbox("exam timetable", k=5)
            self.assertGreaterEqual(len(results), 1)
            self.assertEqual(results[0]["id"], "101")
            self.assertEqual(results[0]["label"], "IMPORTANT")

if __name__ == "__main__":
    unittest.main()
