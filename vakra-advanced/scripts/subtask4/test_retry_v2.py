"""Model-free tests of the v2 format recheck. Uses the pinned v1 verifier."""
import unittest
from types import SimpleNamespace as Obj

from policy import is_refusal
from run_retry_v1 import verify
from run_retry_v2 import instrument, parse_label


class Fake:
    def __init__(self, replies):
        self.replies=iter(replies)
        self.seen=[]

    def bind(self, **kw):
        return self

    async def ainvoke(self, parts):
        self.seen.append(parts[-1][1])
        return Obj(content=next(self.replies))


class RecheckTests(unittest.IsolatedAsyncioTestCase):
    async def run_case(self, replies, stage2=False, tool='get_value'):
        trace=dict(retry_started=stage2)
        model=Fake(replies)
        result=await instrument(verify,trace)(model,Obj(query='Find the fraction below 20.',
            additional_instructions=''), '20%', [dict(tool_name=tool,arguments={'limit':20},result='20%')],
            {'get_value'},'API',is_refusal)
        return model.seen,trace['judge_v2'][0],result

    async def test_old_unchanged(self):
        for text,expected in [('SUPPORTED','supported'),('INSUFFICIENT: Missing city','insufficient')]:
            seen,entry,result=await self.run_case([text])
            self.assertEqual(len(seen),1)
            self.assertEqual(result[0],expected)
            self.assertEqual(entry['raw'],text)

    async def test_blind_recheck(self):
        seen,entry,result=await self.run_case(['SUPPORTED: the lookup is relevant','SUPPORTED'])
        self.assertEqual(entry['original'],'unparsed')
        self.assertEqual(entry['effective'],'supported')
        self.assertEqual(len(seen),2)
        self.assertEqual(seen[0],seen[1])
        self.assertNotIn('the lookup is relevant',seen[1])

    async def test_negative_recheck(self):
        seen,entry,result=await self.run_case(['?','INSUFFICIENT','Check the threshold'])
        self.assertEqual(result,('insufficient','Check the threshold'))
        self.assertEqual(len(seen),3)
        seen,entry,result=await self.run_case(['?','INSUFFICIENT'],True)
        self.assertEqual(len(seen),2)
        self.assertEqual(result[0],'insufficient')

    async def test_ambiguous_never_passes(self):
        for txt in ['not supported','UNSUPPORTED','SUPPORTED: unclear','SUPPORTED INSUFFICIENT','']:
            self.assertEqual(parse_label(txt),'unparsed')
        seen,entry,result=await self.run_case(['?','not SUPPORTED'])
        self.assertEqual(result[0],'unparsed')
        self.assertEqual(len(seen),2)

    async def test_shortlist(self):
        seen,entry,result=await self.run_case([],tool='get_unauthorized')
        self.assertEqual(result[0],'outside_shortlist')
        self.assertEqual(len(seen),0)


if __name__=="__main__":
    unittest.main()
