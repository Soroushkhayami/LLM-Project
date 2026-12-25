"""API regression checks with a simulated worker; optional real SQLite backend."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from app.main import create_app
from app.core.config import PREFIX, MODEL
from app.services.inference import chat_completion
from app.services.tool_parser import parse_reply, registry_for
import unified_worker

CLIENT = {"Authorization": "Bearer client-only-test"}
WORKER = {"Authorization": "Bearer worker-only-test"}
TOOL = {"type":"function", "function":{"name":"multiply_numbers",
        "description":"Multiply two integers.", "parameters":{"type":"object",
        "properties":{"a":{"type":"integer"},"b":{"type":"integer"}},
        "required":["a","b"],"additionalProperties":False}}}
MESSAGES = [{"role":"system","content":"Call the tool once."},
            {"role":"user","content":"Multiply 17 by 23."}]
RAW = '<tool_call>\n{"name":"multiply_numbers","arguments":{"a":17,"b":23}}\n</tool_call>'


class FakeQueue:
    def __init__(self):
        self.rows = {}

    async def init_db(self):
        pass

    async def add_job(self, prompt):
        job_id = str(uuid4())
        self.rows[job_id] = {"id":job_id,"prompt":prompt,"status":"pending","result":None}
        return {"id":job_id,"status":"pending"}

    async def get_job(self, job_id):
        return self.rows.get(job_id)

    async def claim_job(self):
        for row in self.rows.values():
            if row["status"] == "pending":
                row.update(status="processing", claim_token=str(uuid4()))
                return dict(row)
        return None

    async def heartbeat_job(self, job_id, token):
        row = self.rows.get(job_id)
        if row and row["status"] == "processing" and row.get("claim_token") == token:
            return dict(row)
        return None

    async def complete_job(self, job_id, result, token):
        row = await self.heartbeat_job(job_id, token)
        if row is not None:
            self.rows[job_id].update(status="completed",result=result,claim_token=None)
            return dict(self.rows[job_id])
        return None


class GatewayTests(unittest.TestCase):
    def make_queue(self):
        return FakeQueue()

    def setUp(self):
        env = patch.dict(os.environ, {"CLIENT_API_KEY":"client-only-test",
                                      "WORKER_API_KEY":"worker-only-test"})
        env.start()
        self.addCleanup(env.stop)
        self.queue = self.make_queue()
        self.client = TestClient(create_app(self.queue))
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def test_authentication(self):
        self.assertEqual(self.client.get("/health").status_code, 200)
        for headers in ({}, WORKER):
            self.assertEqual(self.client.get("/v1/models",headers=headers).status_code,401)
            self.assertEqual(self.client.post("/jobs",json={"prompt":"x"},headers=headers).status_code,401)
            self.assertEqual(self.client.post("/v1/chat/completions",json={
                "model":MODEL, "messages":MESSAGES},headers=headers).status_code,401)
        for headers in ({}, CLIENT):
            self.assertEqual(self.client.post("/worker/claim",headers=headers).status_code,401)
        self.assertIsNone(self.client.post("/worker/claim",headers=WORKER).json()["job"])

    def test_model_list(self):
        r = self.client.get("/v1/models",headers=CLIENT)
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()["data"][0]["id"],MODEL)

    def test_legacy_job(self):
        r = self.client.post("/jobs",headers=CLIENT,json={"prompt":"hello"})
        self.assertEqual(r.status_code,201)
        job_id = r.json()["id"]
        self.assertEqual(self.client.get("/jobs/"+job_id,headers=CLIENT).json()["status"],"pending")
        job = self.claim()
        self.assertEqual(job["prompt"],"hello")
        self.assertEqual(self.client.post(f"/worker/jobs/{job_id}/heartbeat",headers=WORKER,
                         json={"claim_token":"wrong"}).status_code,409)
        self.assertEqual(self.client.post(f"/worker/jobs/{job_id}/heartbeat",headers=WORKER,
                         json={"claim_token":job["claim_token"]}).status_code,200)
        self.assertEqual(self.client.post(f"/worker/jobs/{job_id}/complete",headers=WORKER,
                         json={"claim_token":"wrong","result":"hi"}).status_code,409)
        self.complete(job,"hi")
        self.assertEqual(self.client.get("/jobs/"+job_id,headers=CLIENT).json()["result"],"hi")
        self.assertEqual(self.client.post(f"/worker/jobs/{job_id}/complete",headers=WORKER,
                         json={"claim_token":job["claim_token"],"result":"again"}).status_code,409)

    def test_reserved_prefix(self):
        r = self.client.post("/jobs",headers=CLIENT,json={"prompt":PREFIX+"{}"})
        self.assertEqual(r.status_code,422)

    def claim(self):
        deadline = time.monotonic()+3
        while time.monotonic()<deadline:
            r = self.client.post("/worker/claim",headers=WORKER)
            self.assertEqual(r.status_code,200)
            if r.json()["job"] is not None:
                return r.json()["job"]
            time.sleep(.02)
        raise AssertionError("Expected queued job")

    def complete(self, job, result):
        r = self.client.post("/worker/jobs/"+job["id"]+"/complete",headers=WORKER,
                             json={"claim_token":job["claim_token"],"result":result})
        self.assertEqual(r.status_code,200)

    def turn(self, body, raw, truncated=False):
        with ThreadPoolExecutor(max_workers=1) as pool:
            request = pool.submit(self.client.post,"/v1/chat/completions",json=body,headers=CLIENT)
            job = self.claim()
            self.assertTrue(job["prompt"].startswith(PREFIX))
            messages, tools, structured = unified_worker.decode_job(job["prompt"])
            self.assertTrue(structured)
            self.assertEqual(messages,body["messages"])
            self.assertEqual(tools,body.get("tools") or [])
            self.complete(job,json.dumps({"text":raw,"truncated":truncated}))
            return request.result(timeout=5)

    def test_text_chat(self):
        r = self.turn({"model":MODEL,"messages":MESSAGES},"Answer")
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()["choices"][0]["message"]["content"],"Answer")
        self.assertEqual(r.json()["choices"][0]["finish_reason"],"stop")

    def test_text_json_is_not_tool_call(self):
        raw = '{"name":"multiply_numbers","arguments":{"a":17,"b":23}}'
        r = self.turn({"model":MODEL,"messages":MESSAGES},raw)
        self.assertEqual(r.json()["choices"][0]["message"]["content"],raw)

    def test_text_truncation(self):
        r = self.turn({"model":MODEL,"messages":MESSAGES},"partial",True)
        self.assertEqual(r.json()["choices"][0]["finish_reason"],"length")

    def test_tool_roundtrip(self):
        body = {"model":MODEL,"messages":MESSAGES,"tools":[TOOL],"temperature":0}
        r = self.turn(body,RAW)
        self.assertEqual(r.status_code,200)
        first = r.json()["choices"][0]
        self.assertEqual(first["finish_reason"],"tool_calls")
        call = first["message"]["tool_calls"][0]
        self.assertEqual(json.loads(call["function"]["arguments"]),{"a":17,"b":23})
        history = MESSAGES + [first["message"],{"role":"tool","content":"391","tool_call_id":call["id"]}]
        r = self.turn(dict(body,messages=history),"391")
        self.assertEqual(r.json()["choices"][0]["message"]["content"],"391")

    def test_bare_tool_json(self):
        raw = '{"name":"multiply_numbers","arguments":{"a":17,"b":23}}'
        r = self.turn({"model":MODEL,"messages":MESSAGES,"tools":[TOOL]},raw)
        self.assertEqual(r.json()["choices"][0]["finish_reason"],"tool_calls")

    def test_invalid_worker_reply(self):
        r = self.turn({"model":MODEL,"messages":MESSAGES,"tools":[TOOL]},RAW.replace("multiply_numbers","bad"))
        self.assertEqual(r.status_code,502)

    def test_reject_unsupported_requests(self):
        body = {"model":MODEL,"messages":MESSAGES}
        for change in ({"stream":True},{"model":"other"},{"temperature":0.5},
                       {"tools":[{"type":"function","function":{"name":"unknown"}}]},
                       {"messages":[{"role":"tool","content":"391"}]},
                       {"n":2},{"parallel_tool_calls":True}):
            self.assertEqual(self.client.post("/v1/chat/completions",headers=CLIENT,
                             json=dict(body,**change)).status_code,422)
        self.assertIsNone(self.client.post("/worker/claim",headers=WORKER).json()["job"])

    def test_mismatched_tool_id(self):
        message,_ = parse_reply(RAW,False,registry_for([TOOL]))
        history = MESSAGES + [message,{"role":"tool","content":"391","tool_call_id":"bad-id"}]
        r = self.client.post("/v1/chat/completions",headers=CLIENT,
                             json={"model":MODEL,"tools":[TOOL],"messages":history})
        self.assertEqual(r.status_code,422)

    def test_dynamic_three_turn_roundtrip(self):
        add = {"type":"function","function":{
            "name":"add_numbers","parameters":{"type":"object","properties":{
                "a":{"type":"integer"},"b":{"type":"integer"}},
                "required":["a","b"],"additionalProperties":False}}}
        tools = [add,TOOL]
        body = {"model":MODEL,"messages":MESSAGES,"tools":tools}
        r = self.turn(body,'<tool_call>{"name":"add_numbers","arguments":{"a":2,"b":3}}</tool_call>')
        self.assertEqual(r.status_code,200)
        message = r.json()["choices"][0]["message"]
        call = message["tool_calls"][0]
        self.assertEqual(call["function"]["name"],"add_numbers")
        history = MESSAGES + [message,{"role":"tool","content":"5","tool_call_id":call["id"]}]
        r = self.turn(dict(body,messages=history),
                      '{"name":"multiply_numbers","arguments":{"a":5,"b":7}}')
        self.assertEqual(r.status_code,200)
        message = r.json()["choices"][0]["message"]
        call = message["tool_calls"][0]
        self.assertEqual(call["function"]["name"],"multiply_numbers")
        history += [message,{"role":"tool","content":"35","tool_call_id":call["id"]}]
        r = self.turn(dict(body,messages=history),"35")
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()["choices"][0]["message"]["content"],"35")

    def test_schema_validation_nested(self):
        tool = {"type":"function","function":{"name":"lookup","parameters":{
            "type":"object","required":["filter"],"additionalProperties":False,
            "$defs":{"filter":{"type":"object","required":["city","limit"],
                "properties":{"city":{"enum":["Turin","Milan"]},
                              "limit":{"type":"integer","minimum":1,"maximum":10}},
                "additionalProperties":False}},
            "properties":{"filter":{"$ref":"#/$defs/filter"}}}}}
        body = {"model":MODEL,"messages":MESSAGES,"tools":[tool]}
        r = self.turn(body,'{"name":"lookup","arguments":{"filter":{"city":"Turin","limit":2}}}')
        self.assertEqual(r.status_code,200)
        for args in ('{"city":"Rome","limit":2}', '{"city":"Turin","limit":20}',
                     '{"city":"Turin","limit":true}', '{"city":"Turin"}'):
            raw = '{"name":"lookup","arguments":{"filter":'+args+'}}'
            self.assertEqual(self.turn(body,raw).status_code,502)

    def test_schema_remote_reference_and_duplicate_name_rejected(self):
        body = {"model":MODEL,"messages":MESSAGES}
        remote = {"type":"function","function":{"name":"remote","parameters":{
            "type":"object","properties":{"x":{"$ref":"https://example.invalid/schema"}}}}}
        for tools in ([remote],[TOOL,TOOL]):
            self.assertEqual(self.client.post("/v1/chat/completions",headers=CLIENT,
                json=dict(body,tools=tools)).status_code,422)
        self.assertIsNone(self.client.post("/worker/claim",headers=WORKER).json()["job"])

    def test_outstanding_and_duplicate_call_ids_rejected(self):
        message,_ = parse_reply(RAW,False,registry_for([TOOL]))
        result = {"role":"tool","content":"391","tool_call_id":message["tool_calls"][0]["id"]}
        for history in (MESSAGES+[message],MESSAGES+[message,result,message,result]):
            r = self.client.post("/v1/chat/completions",headers=CLIENT,
                json={"model":MODEL,"messages":history,"tools":[TOOL]})
            self.assertEqual(r.status_code,422)

    def test_historical_tool_no_longer_registered(self):
        message,_ = parse_reply(RAW,False,registry_for([TOOL]))
        result = {"role":"tool","content":"391","tool_call_id":message["tool_calls"][0]["id"]}
        r = self.turn({"model":MODEL,"messages":MESSAGES+[message,result],"tools":[]},"391")
        self.assertEqual(r.status_code,200)

    def test_no_argument_tool(self):
        tool = {"type":"function","function":{"name":"get_constant","parameters":{
            "type":"object","properties":{},"additionalProperties":False}}}
        r = self.turn({"model":MODEL,"messages":MESSAGES,"tools":[tool]},
                      '{"name":"get_constant","arguments":{}}')
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()["choices"][0]["finish_reason"],"tool_calls")

    def test_no_key_fails_closed(self):
        with patch.dict(os.environ,{"CLIENT_API_KEY":""}):
            self.assertEqual(self.client.get("/v1/models",headers=CLIENT).status_code,503)


@unittest.skipUnless(importlib.util.find_spec("aiosqlite"),"aiosqlite unavailable in local environment")
class SQLiteGatewayTests(GatewayTests):
    """Same API suite against a real temporary SQLite database, never data/jobs.db."""
    def make_queue(self):
        from app.db import queue
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        db_path = patch.object(queue,"DB_PATH",Path(temp.name)/"jobs.db")
        db_path.start()
        self.addCleanup(db_path.stop)
        return queue


class WorkerTests(unittest.TestCase):
    def test_legacy_and_structured_result_formats(self):
        with patch.object(unified_worker,"generate",return_value={"text":"hi","truncated":False}):
            self.assertEqual(unified_worker.result_for_job(None,None,"hello"),"hi")
            payload = PREFIX+json.dumps({"messages":MESSAGES,"tools":[TOOL]})
            self.assertEqual(json.loads(unified_worker.result_for_job(None,None,payload)),
                             {"text":"hi","truncated":False})

    def test_bad_envelope(self):
        with self.assertRaises(ValueError):
            unified_worker.decode_job(PREFIX+"{}")

    def test_parser_rejects_malformed(self):
        for raw in (RAW+RAW,RAW.replace("17","true"),"<tool_call>bad</tool_call>"):
            with self.assertRaises(ValueError):
                parse_reply(raw,False,registry_for([TOOL]))
        with self.assertRaises(ValueError):
            parse_reply(RAW,True,registry_for([TOOL]))
        with self.assertRaises(ValueError):
            parse_reply('{"name":"multiply_numbers","arguments":',True,registry_for([TOOL]))

    def test_queue_timeout(self):
        from fastapi import HTTPException
        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(chat_completion(FakeQueue(),"unused",False,timeout=.01,poll=.001))
        self.assertEqual(ctx.exception.status_code,504)


if __name__ == "__main__":
    unittest.main()
