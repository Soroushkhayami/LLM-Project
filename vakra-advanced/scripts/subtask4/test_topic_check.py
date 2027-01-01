"""Offline unit tests. No benchmark predictions or gold answers required."""
import json
from pathlib import Path
import tempfile
import unittest

from topic_check import DB, TOPICS, source_rule, infer_reference, selected_outputs


def conditional(topic, docs=True):
    end = ("try answering them by only using document retrievers. Do not use other types of tools."
           if docs else "do not use document retrievers to try answering those questions.")
    return f"If a user's query pertains to {topic}, which is/are about example topics, make sure you {end}"


def ref(*names, answer="4"):
    return {"answer":answer, "sequence":{"tool_call":[{"name":n} for n in names]}}


class TestTopicCheck(unittest.TestCase):
    def test_inventory(self):
        self.assertEqual(len(DB), 32)
        self.assertEqual(len(TOPICS), 12)

    def test_matching(self):
        for d, t in DB.items():
            self.assertEqual(source_rule(d, conditional(t)), "DOCS")
            self.assertEqual(source_rule(d, conditional(t, False)), "API")
            other = next(x for x in TOPICS if x != t)
            self.assertEqual(source_rule(d, conditional(other)), "BOTH")

    def test_unknowns(self):
        self.assertEqual(source_rule("unknown", conditional("Sports & Athletics")), "UNKNOWN")
        self.assertEqual(source_rule("hockey", conditional("Unseen")), "UNKNOWN")
        self.assertEqual(source_rule("hockey", "If unclear, do not use document retrievers."), "UNKNOWN")

    def test_global(self):
        self.assertEqual(source_rule("unknown", ""), "BOTH")
        self.assertEqual(source_rule("world", "Do not use document retrievers."), "API")
        text = "Use document retrievers to answer questions. Do not use any other type of tool."
        self.assertEqual(source_rule("world", text), "DOCS")

    def test_evidence(self):
        self.assertEqual(infer_reference(ref(answer="I can not answer."), "API"), "yes")
        self.assertEqual(infer_reference(ref(answer=""), "DOCS"), "empty_other")
        for doc in ("retriever_clapnq_books","query_books"):
            self.assertEqual(infer_reference(ref(doc), "API"), "no")
            self.assertEqual(infer_reference(ref(doc), "DOCS"), "ambiguous")
            self.assertEqual(infer_reference(ref("get_x", doc), "DOCS"), "no")
        self.assertEqual(infer_reference(ref("get_x"), "DOCS"), "no")
        self.assertEqual(infer_reference(ref("get_x"), "API"), "ambiguous")

    def test_skip(self):
        keep = "abcabcabcabc-123456789012"
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "x.json"
            f.write_text('[{"uuid":"999999999999-999999999999","other": INVALID},'+
                         json.dumps({"uuid":keep})+"]")
            self.assertEqual(list(selected_outputs(f,{keep})), [(keep,{"uuid":keep})])


if __name__ == "__main__":
    unittest.main()
