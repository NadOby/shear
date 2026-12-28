from paths import DATA
import json
from pathlib import Path
import subprocess
import gate

def validate(data, branch, lookup=gate.live_issue):
    gate.require(branch == 'main', 'Select from main')
    gate.require(len(data['tickets']) == 1, 'Expected one issue')
    gate.require(any(d['path']=='docs/language_principles.md' for d in data['decisions']), 'Missing principles')
    item=data['tickets'][0]
    gate.require(item.get('effort') in ('routine','complex') and bool(str(item.get('reason') or '').strip()), 'Specify routine or complex and reason')
    issue=lookup(data['tickets'][0]['number'])
    gate.require('pull_request' not in issue, 'Expected issue')
    return gate.select(data,lookup=lambda n:issue,branch=branch)

if __name__=='__main__':
    root=DATA
    candidate=root/'candidate.json'
    data=json.loads(candidate.read_text())
    branch=subprocess.check_output(['git','branch','--show-current'],text=True).strip()
    print(validate(data,branch)['current']['number'])
    candidate.replace(root/'batch.json')
