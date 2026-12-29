import json,os,tempfile,time,unittest
from unittest import mock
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
        self.assertEqual((self.only()['result'],self.only()['working']),('Failed',False))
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
        self.assertEqual([d['issue'] for d in sessions.launches(self.base) if d['working']],['-'])
        old=time.time()-2*sessions.FRESH
        os.utime(path,(old,old))
        self.assertEqual({d['result'] for d in sessions.launches(self.base)},{'Match'})

    def test_malformed_input_is_skipped(self):
        self.agent('{"assistant"\n[1,"assistant"]\n'+reply('a',stop='end_turn'))
        (self.base/'bad.jsonl').write_text('{"type":"assistant","message":3}\n')
        self.assertEqual(self.only()['result'],'Match')
        self.assertEqual(sessions.launches(self.base/'missing'),[])

    def test_unexpected_shapes_lose_only_their_record(self):
        bad=[]
        for change in (lambda d:d.pop('timestamp'),lambda d:d['message'].update(model=None),
                       lambda d:d['message'].update(content=None),lambda d:d.update(timestamp="soon"),lambda d:d.update(timestamp="0001-01-01T00:00:00+14:00")):
            d=json.loads(reply('bad')); change(d); bad.append(json.dumps(d)+'\n')
        odd=reply('c',content=[{'type':'tool_use','name':'Bash','input':'text'}])
        d=json.loads(reply('e')); d['message']['id']=[1]; listed=json.dumps(d)+'\n'
        path=self.agent(reply('a')+''.join(bad)+odd+listed+reply('b',stop='end_turn'))
        self.assertEqual((self.only()['count'],self.only()['result']),(448,'Match'))
        self.assertIn('> Bash',sessions.render(path))

    def test_handback_finishes_agent(self):
        report={'type':'tool_use','name':'SubagentHandback','input':{'message':'> 123456 final\n123456 report'}}
        path=self.agent(reply('a')+reply('b',content=[report])+reply('b',content=[]))
        self.assertEqual((self.only()['result'],self.only()['working']),('Match',False))
        self.assertEqual(sessions.answer(path),'> 123456 final\n123456 report')

    def test_interrupted_agent_is_open_but_not_working(self):
        path=self.agent(reply('a'))
        self.assertTrue(self.only()['working'])
        old=time.time()-2*sessions.LIVE
        os.utime(path,(old,old))
        self.assertEqual((self.only()['result'],self.only()['working']),('Open',False))

    def test_failure_before_first_reply(self):
        self.agent(reply('x','<synthetic>',isApiErrorMessage=True))
        d=self.only()
        self.assertEqual((d['result'],d['actual'],d['count'],d['working']),('Failed','—',None,False))
        self.assertIn('Failed',ui.model_line(d,134))
        self.assertIn('1 alerts',ui.totals([d]))

    def test_early_mismatch_and_window_suffix(self):
        self.agent(reply('a',requestedModel='claude-fable-5-2')+reply('b',stop='end_turn'))
        self.assertEqual(self.only()['result'],'Mismatch')
        self.agent(reply('a',requestedModel='claude-opus-5-6[1m]',stop='end_turn'))
        self.assertEqual(self.only()['result'],'Match')

    def test_substituted_model(self):
        path=self.agent(reply('a')+reply('b',stop='end_turn'))
        meta=path.with_suffix('.meta.json')
        for asked,result in (('opus','Match'),('claude-opus-5-6','Match'),('inherit','Match'),('fable','Mismatch')):
            meta.write_text(json.dumps({'description':'GH-9 design x','model':asked}))
            self.assertEqual(self.only()['result'],result,asked)
        self.assertEqual((self.only()['requested'],self.only()['actual']),('fable','claude-opus-5-6'))

    def test_failed_main_session_start(self):
        (self.base/'s1.jsonl').write_text(reply('x','<synthetic>',isApiErrorMessage=True))
        d=self.only()
        self.assertEqual((d['role'],d['result'],d['count']),('main','Failed',None))

    def test_render_follows_appends(self):
        path=self.agent(reply('a'))
        self.assertNotIn('text b',sessions.render(path))
        with path.open('a') as f: f.write(reply('b'))
        self.assertIn('text b',sessions.render(path))

    def test_replaced_transcript(self):
        path=self.agent(reply('a')+reply('b'))
        self.assertEqual(self.only()['count'],224)
        path.write_text(reply('c'))
        self.assertEqual(self.only()['count'],112)
        other=path.with_suffix('.new')
        other.write_text(reply('d')+reply('e')+reply('f')+reply('g'))
        other.replace(path)
        self.assertEqual(self.only()['count'],448)

    def test_failed_session_marks_only_current_issue(self):
        (self.base/'s1.jsonl').write_text(reply('a')+reply('b',gitBranch='main',timestamp='2026-12-29T15:00:00Z')
            +reply('x','<synthetic>',isApiErrorMessage=True))
        self.assertEqual({d['issue']:d['result'] for d in sessions.launches(self.base)},{'7':'Match','-':'Failed'})

    def test_session_splits_by_model(self):
        (self.base/'s1.jsonl').write_text(reply('a')+reply('b','claude-sonnet-5-6'))
        self.assertEqual({d['actual'] for d in sessions.launches(self.base)},{'claude-opus-5-6','claude-sonnet-5-6'})

    def test_oversized_tool_output_and_newest(self):
        path=self.agent(reply('a')+json.dumps({'type':'user','x':'y'*(1<<21)})+'\n')
        self.assertIn('text a',sessions.render(path))
        older=self.base/'old.jsonl'
        older.write_text(reply('z'))
        os.utime(older,(1,1))
        self.assertEqual(sessions.newest(self.base),path)

    def test_snapshot_and_merged_history(self):
        self.agent(reply('a'),'GH-9 review a\x1b[31mb')
        data=self.base/'loop'
        (data/'audit').mkdir(parents=True)
        (data/'paused').touch()
        (data/'state.json').write_text(json.dumps({'issue':5,'detail':'Blocked reason'}))
        for run in ('20200101-000000-000000','20300101-000000-000000'):
            (data/'audit'/(run+'.json')).write_text(json.dumps(
                {'run':run,'issue':5,'role':'review','requested':'gpt','exit':0,'output':True}))
        read=sessions.launches
        with mock.patch.object(ui,'D',data), mock.patch.object(ui,'command',lambda *a:''), \
             mock.patch.object(sessions,'launches',lambda:read(self.base)):
            title,side=ui.snapshot()
            self.assertIn('Claude running  /  #9 review',title)
            self.assertIn('paused',title)
            self.assertEqual(side[:5],['NEXT','Paused · check blocker below','','SCHEDULER','Blocked reason'])
            self.assertIn('CLAUDE',side)
            self.assertNotIn('\x1b','\n'.join(side))
            self.assertEqual([d['issue'] for d in ui.launches(2)],[5,'9'])
            self.assertEqual(len(ui.launches()),3)
            self.assertFalse(ui.matches_query(read(self.base)[0],'subagents'))

    def test_render_omits_private_output(self):
        content=[{'type':'thinking','thinking':'SECRET'},{'type':'tool_use','name':'Bash','input':{'command':'run\nSECRET'}}]
        user=json.dumps({'type':'user','message':{'content':'SECRET "assistant"'}})+'\n'
        path=self.agent(user+reply('a')+reply('b',content=content))
        text=sessions.render(path)
        self.assertIn('> Bash  run',text)
        self.assertNotIn('SECRET',text)
        self.assertEqual(sessions.answer(path),'text a')

if __name__=='__main__': unittest.main()
