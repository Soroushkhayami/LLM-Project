"""Small synthetic cases for the Subtask 4 tool-path metric."""
import unittest

from score import compare_calls, norm


def call(name, **kwargs):
    return {"name": name, "arguments": kwargs}


class ToolPathTests(unittest.TestCase):
    def setUp(self):
        self.ref = call("retriever_clapnq_world", query="find city")
        self.live = call("query_world", question="city name?", n_results=3)
        self.api = call("get_population", city="Shanghai", year=2010)

    def test_document_alias_and_paraphrase(self):
        self.assertEqual(compare_calls([self.ref], [self.live], True), (True, True))

    def test_wrong_document_domain(self):
        other = call("query_hockey", question="city name?")
        self.assertEqual(compare_calls([self.ref], [other], True), (False, False))

    def test_order_and_repetitions_matter(self):
        for seq in ([self.api, self.live], [self.live, self.live, self.api]):
            self.assertEqual(compare_calls([self.ref, self.api], seq, True), (False, False))

    def test_mixed_path_keeps_api_values(self):
        for year, exact in (("2010", True), ("2011", False)):
            test = call("get_population", city="Shanghai", year=year)
            self.assertEqual(compare_calls([self.ref, self.api], [self.live, test], True),
                             (True, exact))

    def test_only_prefix_is_rewritten(self):
        self.assertEqual(norm("get_retriever_clapnq_world"), "get_retriever_clapnq_world")

    def test_incomplete_is_never_a_match(self):
        self.assertEqual(compare_calls([], [], False), (False, False))
        self.assertEqual(compare_calls([], [], True), (True, True))


if __name__ == "__main__":
    unittest.main()
