import json
from types import SimpleNamespace as Obj
from unittest import IsolatedAsyncioTestCase, main
from run_deref import Checker,validate,make_factory
from unittest.mock import patch
import sys
import run_retry_v1 as old

class Fake:
    def __init__(self):
        self.payloads=[]
    def bind(self,**kwargs):
        return self
    async def ainvoke(self,messages):
        self.payloads.append(json.loads(messages[-1][1]))
        if "tools" in self.payloads[-1]:
            return Obj(content='[{"tool":"get_count","parameter":"limit","value":20,"basis":"below 20"}]')
        return Obj(content='SUPPORTED')


class TestDeref(IsolatedAsyncioTestCase):
    async def test_history_and_isolation(self):
        item=Obj(query='count below 20',additional_instructions='',context=[
            Obj(role='user',content='earlier question'),Obj(role='user',content='count below 20')])
        tool=Obj(name='get_count',args={'limit':{'type':'integer'}},description='Count records')
        model=Fake()
        trace={'rule':'API'}
        def make(*args):
            async def invoke(**kwargs):
                return Obj(content="draft_secret",shortlisted_tools=['get_count'],
                    tool_calls=[dict(tool_name='get_count',arguments={'limit':9876},result='result_secret')])
            return Obj(run=invoke)
        mock=Obj(AgentResponse=Obj,Message=Obj)
        with patch.dict(sys.modules,{"agents":Obj(agent_interface=mock),"agents.agent_interface":mock}):
            agent=make_factory(old)(make,model,item,trace)(4,model,[tool],40)
            await agent.run(input=item.context)
        pre,post=model.payloads
        self.assertIn('earlier question',str(pre))
        for word in ('draft_secret','9876','result_secret'):
            self.assertNotIn(word,str(pre))
            self.assertIn(word,str(post))
        self.assertEqual(post['independent_estimates'][0]['value'],20)
        self.assertEqual(trace['reference_calls'],1)

    def test_strict_schema(self):
        schemas=[{'name':'tool','parameters':{'x':{}}}]
        for bad in ['bad','[]','{}','[{"tool":"tool","parameter":"wrong","value":5,"basis":"test"}]']:
            self.assertEqual(validate(bad,schemas),[])

    async def test_no_schema(self):
        trace=dict(schema_skips=0)
        model=Fake()
        c=Checker(model,None,trace,{})
        await c.bind().ainvoke([("system","test"),("human",'{"evidence":[{"source":"missing"}]}')])
        self.assertEqual(trace['schema_skips'],1)
        self.assertEqual(len(model.payloads),1)
        self.assertNotIn('independent_estimates',model.payloads[0])

if __name__=="__main__":
    main()
