"""Model-free checks for S4-5. Uses fake tools and a scripted judge."""
import json
import sys
import unittest
from types import SimpleNamespace as Obj
from unittest.mock import patch

from policy import REFUSAL
from run_retry_v1 import retry_factory, verdict, evidence


class Judge:
    def __init__(self, labels):
        self.labels = iter(labels)
        self.seen = []

    def bind(self, **kw):
        return self

    async def ainvoke(self, parts):
        self.seen.append(json.loads(parts[-1][1]))
        return Obj(content=next(self.labels))


class RetryTest(unittest.IsolatedAsyncioTestCase):
    async def execute(self, labels):
        judge=Judge(labels)
        trace={"rule":"API"}
        inputs=[]
        tools=[Obj(name=n) for n in ("get_pct","get_extra","query_docs")]
        question=Obj(query="What percentage is below 20?",additional_instructions="Do not use document retrievers.")

        def original(cap, model, tools, k, iterations):
            self.assertEqual([x.name for x in tools],["get_pct","get_extra"] if k else ["get_pct"])
            async def invoke(input,additional_instructions):
                self.assertEqual(additional_instructions,question.additional_instructions)
                inputs.append(input)
                self.assertLessEqual(len(inputs),2)
                call=dict(tool_name="get_pct",arguments={"county_fips":10 if k else 20},result="0")
                return Obj(content="0%",trajectory=[call],tool_calls=[call],
                           all_tools=[x.name for x in tools],shortlisted_tools=["get_pct"])
            return Obj(run=invoke)
        mock=Obj(AgentResponse=Obj,Message=Obj)
        with patch.dict(sys.modules,{"agents":Obj(agent_interface=mock),"agents.agent_interface":mock}):
            agent=retry_factory(original,judge,question,trace)(4,judge,tools,40)
            result=await agent.run(input=question.query,additional_instructions=question.additional_instructions)
        return result,trace,judge,inputs

    async def test_correction(self):
        r,t,j,h=await self.execute(["INSUFFICIENT: Wrong threshold, use 20.","SUPPORTED"])
        self.assertIn("Wrong threshold",h[1][-1].content)
        self.assertEqual([x["arguments"]["county_fips"] for x in j.seen[1]["evidence"]],[10,20])
        self.assertEqual(len(r.tool_calls),2)
        self.assertEqual(r.content,"0%")
        self.assertTrue(t["retry_finished"])

    async def test_no_retry(self):
        r,t,j,h=await self.execute(["SUPPORTED"])
        self.assertFalse(t["retry_started"])
        self.assertEqual(len(r.tool_calls),1)

    async def test_second_failure(self):
        r,t,j,h=await self.execute(["INSUFFICIENT: Threshold","INSUFFICIENT: Wrong entity"])
        self.assertEqual(len(h),2)
        self.assertEqual(r.content,REFUSAL)

    async def test_bad_labels(self):
        r,t,j,h=await self.execute(["not SUPPORTED","MAYBE"])
        self.assertEqual(t["check"],"unparsed")
        self.assertEqual(r.content,REFUSAL)

    def test_evidence(self):
        rows=[dict(tool_name=n,result=b,arguments={}) for n,b in
              [("query_docs","text"),("get_pct","Error: bad input"),("get_pct","x"*1201)]]
        good=evidence(rows,{"get_pct"})
        self.assertEqual(len(good),1)
        self.assertTrue(good[0]["truncated"])
        self.assertEqual(len(good[0]["result"]),1200)


if __name__=="__main__":
    unittest.main()
