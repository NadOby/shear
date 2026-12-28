"""Offline launcher integration. No GitHub, model calls or production state."""
import os,sys
import tempfile,subprocess,unittest,shutil,json
from pathlib import Path
class Launch(unittest.TestCase):
 def test_launch(self):
    here=Path(__file__).resolve().parent
    for tier,model in [('routine','gpt-6-luna'),('complex','gpt-6.2-sol')]:
        with self.subTest(tier=tier),tempfile.TemporaryDirectory() as td:
            root=Path(td)
            d=root/'.local/loop'
            d.mkdir(parents=True)
            code=root/'tools/loop'
            shutil.copytree(here,code,ignore=shutil.ignore_patterns('__pycache__'))
            roles=Path('.agents/skills/shear-operate/roles.json')
            (root/roles).parent.mkdir(parents=True)
            shutil.copy(here.parents[1]/roles,root/roles)
            bindings=root/'.shear-dev/models.json'
            bindings.parent.mkdir()
            bindings.write_text(json.dumps(dict(economy='gpt-6-luna',coding='gpt-6.2-sol',reasoning='gpt-6.3-astra')))
            subprocess.run(['git','init','-q'],cwd=root,check=True)
            subprocess.run(['git','-c','user.name=Test','-c','user.email=test@example.com','commit','-qm','base','--allow-empty'],cwd=root,check=True)
            scope=json.dumps(dict(current=dict(number=1,effort=tier)))
            (code/'gate.py').write_text('print('+repr(scope)+')')
            sha=subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip()
            fake='CI_WAIT 1 '+sha
            (root/'gh').write_text('#!/bin/sh\nexit 1\n')
            (root/'gh').chmod(0o700)
            exe=root/'codex'
            exe.write_text(f"""#!{sys.executable}
import sys
from pathlib import Path
args=sys.argv
model=args[args.index('--model')+1]
print('model:',model)
print('user')
message=Path('response').read_text()
if '--sandbox' in args:
    assert 'read-only' in args and model=='gpt-6.3-astra'
    message='Blocking issue. Do not merge.'
Path(args[args.index('-o')+1]).write_text(message)
""")
            exe.chmod(0o700)
            def tick(response):
                (root/'response').write_text(response)
                subprocess.run([sys.executable,code/'observe','--tick'],cwd=root,check=True,
                               env=dict(os.environ,PATH=td+':/usr/bin'))
            tick(fake)
            data=json.loads(next((d/'audit').glob('*.json')).read_text())
            self.assertEqual((model,model,True),(data['requested'],data['reported'],data['output']))
            self.assertTrue((d/'ci-wait').read_text().startswith('1 '))
            self.assertFalse((d/'paused').exists())
            (d/'retry-after').write_text('0\n')
            fake_worker=fake.replace(fake, f'REVIEW 1 {sha}\nEvaluate test')
            tick(fake_worker)
            self.assertIn('completed review',(d/'helper-next').read_text())
            self.assertIn('Blocking issue',next(d.glob('*-review.md')).read_text())
            self.assertFalse((d/'paused').exists())
            def state():
                return json.loads((d/'state.json').read_text())
            self.assertEqual(state()['phase'],'resume')
            request=fake.replace(fake, f'ESCALATE 1 {sha}\nREPRO parity mismatch\nTRIED narrowed to one node\nQUESTION how to lower this node')
            for expected in (['complex','expert'] if tier=='routine' else ['expert']):
                tick(request)
                self.assertEqual(state()['pending']['role'],expected)
            partial=fake.replace(fake, f'Focused test passed, work incomplete.')
            tick(partial)
            self.assertEqual(state()['model'],'gpt-6.3-astra')
            self.assertNotIn('pending',state())
            self.assertEqual((d/'retry-after').read_text().strip(),'0')
            self.assertTrue((d/'incomplete').read_text().startswith('1 '))
            tick(partial)
            self.assertEqual(state()["model"],model)
            import time
            self.assertTrue(290 <= int((d/'retry-after').read_text())-time.time() <= 300)
            self.assertFalse((d/'paused').exists())
            (d/'retry-after').write_text('0\n')
            blocked=partial.replace('Focused test passed, work incomplete.', 'Git mount is read-only')
            tick(blocked)
            self.assertTrue((d/'paused').exists())
