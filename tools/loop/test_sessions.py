import json,os,tempfile,time,unittest
from pathlib import Path
import dashboard as ui
import sessions

def reply(key,model='claude-opus-5-6',**extra):
    d={'type':'assistant','timestamp':'2026-12-29T14:28:53.166Z','gitBranch':'task/7-example','effort':'medium',
       'message':{'id':key,'model':model,'stop_reason':extra.pop('stop','tool_use'),
                  'content':extra.pop('content',[{'type':'text','text':'text '+key}]),
                  'usage':{'input_tokens':2,'cache_creation_input_tokens':100,'cache_read_input_tokens':1000,'output_tokens':10}}}
    d.update(extra)
    return json.dumps(d)+'\n'

class Sessions(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name)
        self.agents=self.base/'s1'/'subagents'
        self.agents.mkdir(parents=True)

    def agent(self,text,description='GH-9 review change'):
        path=self.agents/'agent-abcdefgh.jsonl'
        path.write_text(text)
        path.with_suffix('.meta.json').write_text(json.dumps({'description':description}))
        return path

    def only(self):
        rows=sessions.launches(self.base)
        self.assertEqual(len(rows),1)
        return rows[0]

    def test_repeated_blocks_count_once(self):
        self.agent(reply('a')+reply('a')+reply('b',stop='end_turn'))
        d=self.only()
        self.assertEqual((d['issue'],d['role'],d['result']),('9','review','Match'))
        self.assertEqual((d['count'],d['cached'],d['context']),(224,2000,1102))
        self.assertIn('opus-5-6',ui.model_line(d,134))
        self.assertIn('opus',ui.model_line(d,60))

    def test_appended_and_partial_lines(self):
        path=self.agent(reply('a'))
        self.assertEqual(self.only()['result'],'Open')
        last=reply('b',stop='end_turn')
        with path.open('a') as f: f.write(last[:40])
        self.assertEqual(self.only()['count'],112)
        with path.open('a') as f: f.write(last[40:])
        self.assertEqual((self.only()['count'],self.only()['result']),(224,'Match'))

    def test_failure_and_recovery(self):
        path=self.agent(reply('a')+reply('x','<synthetic>',isApiErrorMessage=True))
        self.assertEqual(self.only()['result'],'Failed')
        self.assertEqual(self.only()['actual'],'claude-opus-5-6')
        with path.open('a') as f: f.write(reply('b',stop='end_turn'))
        self.assertEqual(self.only()['result'],'Match')

    def test_mismatch_and_unnamed_agent(self):
        self.agent(reply('a',requestedModel='claude-fable-5-2',stop='end_turn'),'Look around')
        d=self.only()
        self.assertEqual((d['issue'],d['role'],d['result']),('7','agent','Mismatch'))

    def test_main_session_splits_by_issue(self):
        path=self.base/'s1.jsonl'
        path.write_text(reply('a')+reply('b',gitBranch='main',timestamp='2026-12-29T15:00:00Z'))
        rows={d['issue']:d['result'] for d in sessions.launches(self.base)}
        self.assertEqual(rows,{'7':'Match','-':'Open'})
        old=time.time()-2*sessions.FRESH
        os.utime(path,(old,old))
        self.assertEqual({d['result'] for d in sessions.launches(self.base)},{'Match'})

    def test_malformed_input_is_skipped(self):
        self.agent('{"assistant"\n[1,"assistant"]\n'+reply('a',stop='end_turn'))
        (self.base/'bad.jsonl').write_text('{"type":"assistant","message":3}\n')
        self.assertEqual(self.only()['result'],'Match')
        self.assertEqual(sessions.launches(self.base/'missing'),[])

    def test_render_omits_private_output(self):
        content=[{'type':'thinking','thinking':'SECRET'},{'type':'tool_use','name':'Bash','input':{'command':'run\nSECRET'}}]
        user=json.dumps({'type':'user','message':{'content':'SECRET "assistant"'}})+'\n'
        path=self.agent(user+reply('a')+reply('b',content=content))
        text=sessions.render(path)
        self.assertIn('> Bash  run',text)
        self.assertNotIn('SECRET',text)
        self.assertEqual(sessions.answer(path),'text a')

if __name__=='__main__': unittest.main()
