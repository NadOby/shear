import unittest,tempfile,contextlib,io
from pathlib import Path
from unittest.mock import patch
import routing as r
from ci_wait import waiting
class Routing(unittest.TestCase):
 def setUp(self):
    r.TIERS.update(routine="economy", complex="coding", review="reasoning", design="reasoning", select="coding")
    r.MODELS.update(routine="gpt-6-luna",complex="gpt-6.2-sol",review="gpt-6.3-astra",design="gpt-6.3-astra",select="gpt-6.2-sol")
 def test_policy(self):
    for mode,item,model in [('select',{},'gpt-6.2-sol'),('work',{'effort':'routine'},'gpt-6-luna'),('work',{'effort':'complex'},'gpt-6.2-sol')]:
        self.assertEqual(r.MODELS[r.role_for(mode,item)],model)
    self.assertRaises(ValueError,r.role_for,'work',{'effort':'review'})
    self.assertEqual(r.MODELS['review'],r.MODELS['design'])
 def test_audit(self):
    for header,rc,out,expected in [('gpt-6-luna',0,'done',True),('wrong',0,'done',False),('',0,'done',False),('gpt-6-luna',1,'done',False),('gpt-6-luna',0,'',False)]:
        with self.subTest(header=header,rc=rc,out=out), tempfile.TemporaryDirectory() as td, patch.object(r,'ROOT',Path(td)):
            (r.ROOT/'audit').mkdir()
            b=r.ROOT/'sample'
            r.record(b,'routine',1,'test')
            b.with_suffix('.log').write_text(('model: '+header+'\n' if header else '')+'user\nmodel: gpt-6-luna\ntokens used\n2,003\n')
            b.with_suffix('.md').write_text(out)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertTrue(r.summary(1))
                self.assertEqual(r.verify(b,rc),expected)
                self.assertEqual(not r.summary(1),expected)
            self.assertEqual(r.reported(b.with_suffix('.log'))[1],2003)
 def test_wait(self):
    c=dict(name='tests',status='IN_PROGRESS')
    pr=dict(state='OPEN',headRefOid='abc',statusCheckRollup=[c])
    self.assertTrue(waiting(pr,'abc'))
    self.assertFalse(waiting(pr,'old'))
    for changes in [dict(comments=[1]),dict(reviews=[1]),dict(statusCheckRollup=[c,dict(name='lint',conclusion='FAILURE')]),dict(statusCheckRollup=[])]:
        self.assertFalse(waiting(pr|changes,'abc'))
if __name__=='__main__': unittest.main()
