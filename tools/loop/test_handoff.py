import json,unittest
from unittest.mock import patch
from handoff import parse
from ci_wait import pending

class Handoff(unittest.TestCase):
    def test_isolated_ci(self):
        head='61f9063f291a0d605ec1b7ff01c845a73c3df711'
        self.assertEqual(parse('CI_WAIT 211 '+head+'\nmore',211),('CI_WAIT',head))
        pr=dict(number=232,headRefOid=head,headRefName='task/211-failure-baseline',
                isCrossRepository=False,closingIssuesReferences=[dict(number=211)])
        view=dict(state='OPEN',headRefOid=head,statusCheckRollup=[dict(name='tests',status='IN_PROGRESS')])
        for rows,sha,comments,expected in [([pr],head,'0',True),([pr],head,'1',False),
                ([pr],'other','0',False),([],head,'0',False),([pr,pr],head,'0',False),
                ([pr|dict(isCrossRepository=True)],head,'0',False),
                ([pr|dict(closingIssuesReferences=[])],head,'0',False)]:
            with patch('ci_wait.output',side_effect=[json.dumps(rows),json.dumps(view|dict(headRefOid=sha)),comments]):
                self.assertEqual(pending(211,'211 '+head),expected)
    def test_requests(self):
        for kind in ['DESIGN','REVIEW','ROUTINE']:
            cmd=kind+' 211 '+'b'*40
            self.assertEqual(parse(cmd+'\nbrief',211),(kind,'b'*40))
            for bad in [cmd,cmd+'; echo x\nbrief',cmd+'\n'+'a'*5001,cmd.replace('211','212')+'\nbrief']:
                self.assertIsNone(parse(bad,211))
