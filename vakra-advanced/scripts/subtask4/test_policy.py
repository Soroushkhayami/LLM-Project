import unittest
from types import SimpleNamespace
from policy import allowed, source_rule, verify, guarded_factory

class MockModel:
    def __init__(self,label):
        self.label=label
    def bind(self,**kwargs):
        return self
    async def ainvoke(self,messages):
        return SimpleNamespace(content=self.label)

class PolicyTests(unittest.IsolatedAsyncioTestCase):
    async def test_unconditional(self):
        self.assertEqual(await source_rule(None,"question","Do not use document retrievers."),"API")
        self.assertEqual(await source_rule(None,"question","Use document retrievers to answer questions. Do not use any other type of tool."),"DOCS")
        self.assertEqual(await source_rule(None,"question",""),"BOTH")

    async def test_scope(self):
        for ans,expected in [("YES","DOCS"),("NO","BOTH"),("bad","UNKNOWN")]:
            rule=await source_rule(MockModel(ans),"question","If about cities, try only using document retrievers.")
            self.assertEqual(rule,expected)

    def test_filter(self):
        for name in ["get_x","compare_x","check_x","count_x","determine_x"]:
            self.assertTrue(allowed(name,"API"))
            self.assertFalse(allowed(name,"DOCS"))
        self.assertFalse(allowed("query_city","API"))
        self.assertTrue(allowed("query_city","DOCS"))
        self.assertFalse(allowed("query_city","UNKNOWN"))

    async def test_check(self):
        reply=SimpleNamespace(content="4",tool_calls=[])
        self.assertEqual(await verify(None,"q",reply,set()),"no_evidence")
        reply.tool_calls=[dict(tool_name="get_count",result="4")]
        for label in ["INSUFFICIENT","SUPPORTED"]:
            self.assertEqual(await verify(MockModel(label),"q",reply,{"get_count"}),label.lower())

    async def test_guard_filters_before_binding_and_delivers_policy(self):
        import sys
        from unittest.mock import patch
        from types import ModuleType

        module = ModuleType("agents.agent_interface")
        module.AgentResponse = module.Message = SimpleNamespace
        trace = {"rule": "DOCS"}
        tools = [SimpleNamespace(name=name) for name in ("get_count", "query_city")]

        async def original_run(input, additional_instructions):
            self.assertEqual(input[0].role, "user")
            self.assertEqual(input[0].content, "How many?")
            self.assertEqual(additional_instructions, "Only documents")
            return SimpleNamespace(
                content="4", shortlisted_tools=["query_city"],
                tool_calls=[{"tool_name": "query_city", "result": "4"}])

        def factory(capability, llm, candidates, k, limit):
            self.assertEqual([t.name for t in candidates], ["query_city"])
            return SimpleNamespace(run=original_run)

        model = MockModel("INSUFFICIENT")
        make = guarded_factory(factory, model, SimpleNamespace(query="How many?"), trace)
        with patch.dict(sys.modules, {"agents.agent_interface": module}):
            agent = make(4, model, tools, 40)
            reply = await agent.run(input="How many?", additional_instructions="Only documents")
        self.assertEqual(reply.content, "I can not answer.")
        self.assertEqual(trace["check"], "insufficient")
        self.assertEqual(len(reply.tool_calls), 1)

    async def test_unknown_policy_cannot_fall_back_to_full_catalog(self):
        import sys
        from unittest.mock import patch
        from types import ModuleType

        module = ModuleType("agents.agent_interface")
        module.AgentResponse = module.Message = SimpleNamespace
        trace = {"rule": "UNKNOWN"}
        make = guarded_factory(self.fail, None, SimpleNamespace(query="q"), trace)
        with patch.dict(sys.modules, {"agents.agent_interface": module}):
            agent = make(4, None, [SimpleNamespace(name="get_count")], 40)
            reply = await agent.run(input="q")
        self.assertEqual(reply.content, "I can not answer.")
        self.assertEqual(trace["check"], "no_allowed_tools")

if __name__=="__main__":
    unittest.main()
