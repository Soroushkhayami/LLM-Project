"""Offline checks with a simulated worker. Run python -m unittest -v test_vakra_tools."""
import json
import unittest
from fastapi import HTTPException, Header
from fastapi.testclient import TestClient
from vakra_tools import (MODEL, MESSAGES, TOOL, PREFIX, parse_reply, execute_test_tool,
                         build_gateway, check_final)

RAW = '<tool_call>\n{"name":"multiply_numbers","arguments":{"a":17,"b":23}}\n</tool_call>'


class TestToolCalling(unittest.TestCase):
    def setUp(self):
        self.payloads = []
        self.body = {"model": MODEL, "messages": MESSAGES, "tools": [TOOL], "temperature":0}
        self.url = "/v1/chat/completions"
        self.headers = {"Authorization": "Bearer test-only"}

        def auth(authorization: str = Header("")):
            if authorization != "Bearer test-only":
                raise HTTPException(401)

        async def submit(prompt):
            self.assertTrue(prompt.startswith(PREFIX))
            self.payloads.append(json.loads(prompt[len(PREFIX):]))
            return {"id":len(self.payloads)}

        async def read(index):
            text = RAW if index == 1 else "391"
            return {"status":"completed","result":json.dumps({"text": text, "truncated": False})}
        self.client = TestClient(build_gateway(submit, read, auth))

    def test_roundtrip(self):
        first = self.client.post(self.url, json=self.body, headers=self.headers).json()["choices"][0]
        self.assertEqual(first["finish_reason"], "tool_calls")
        call = first["message"]
        result = execute_test_tool(call)
        self.assertEqual(result["content"], "391")
        history = MESSAGES + [call, result]
        r = self.client.post(self.url, json=dict(self.body, messages=history), headers=self.headers)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.payloads[1]["messages"], history)
        self.assertEqual(self.payloads[1]["tools"], [TOOL])
        final = r.json()["choices"][0]
        check_final(final["message"], final["finish_reason"])

    def test_auth_required(self):
        r = self.client.post(self.url, json=self.body)
        self.assertEqual(r.status_code, 401)
        self.assertFalse(self.payloads)

    def test_bad_id(self):
        call, _ = parse_reply(RAW)
        history = MESSAGES + [call, {"role":"tool","content":"391","tool_call_id":"bad-id"}]
        r = self.client.post(self.url, json=dict(self.body, messages=history), headers=self.headers)
        self.assertEqual(r.status_code, 422)
        self.assertFalse(self.payloads)

    def test_wrong_or_invalid_call(self):
        for raw in [RAW.replace("multiply_numbers","unknown"), RAW.replace("17","true"),
                    RAW+RAW, RAW[:-3], "<tool_call>bad</tool_call>"]:
            with self.assertRaises(ValueError):
                parse_reply(raw)

    def test_repeated_call(self):
        with self.assertRaises(ValueError):
            check_final(*parse_reply(RAW))

    def test_truncation(self):
        self.assertEqual(parse_reply("unfinished", True)[1], "length")
        with self.assertRaises(ValueError):
            parse_reply(RAW, True)

    def test_stream_rejected(self):
        r = self.client.post(self.url, json=dict(self.body, stream=True), headers=self.headers)
        self.assertEqual(r.status_code, 422)
        self.assertFalse(self.payloads)


if __name__ == "__main__":
    unittest.main()
