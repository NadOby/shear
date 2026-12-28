from paths import DATA
"""Only skip a model launch for a clean, pushed PR waiting on tests."""
import json,re,subprocess,sys
def output(*args):
    return subprocess.check_output(args,text=True,stderr=subprocess.DEVNULL,timeout=20).strip()
def waiting(pr,head):
    if (pr.get('state')!='OPEN' or pr.get('headRefOid')!=head or pr.get('isDraft')
        or pr.get('comments') or pr.get('reviews') or pr.get('mergeStateStatus')=='DIRTY'):
        return False
    if any(c.get('conclusion') not in ('',None,'SUCCESS','SKIPPED','NEUTRAL')
           or c.get('state') in ('FAILURE','ERROR') for c in pr.get('statusCheckRollup',[])):
        return False
    checks=[c for c in pr.get('statusCheckRollup',[]) if c.get('name')=='tests']
    return any(c.get('status') in ('QUEUED','IN_PROGRESS','PENDING') for c in checks) and all(
        c.get('conclusion') in ('',None,'SUCCESS') for c in checks)
def pending(issue, marker):
    parts=marker.split()
    if len(parts)!=2 or parts[0]!=str(issue) or not re.fullmatch('[0-9a-f]{40}',parts[1]):
        return False
    head=parts[1]
    # The published SHA can belong to a separate checkout. Check its actual PR.
    prs=json.loads(output('gh','pr','list','--repo','NadOby/shear','--state','open',
                          '--limit','100','--json','number,headRefOid,headRefName,isCrossRepository,closingIssuesReferences'))
    matches=[p for p in prs if p['headRefOid']==head and not p['isCrossRepository']
             and re.match(rf'^task/{issue}(?:-|$)',p['headRefName'])
             and any(i['number']==issue for i in p['closingIssuesReferences'])]
    if len(matches)!=1:
        return False
    number=matches[0]['number']
    fields='state,headRefOid,isDraft,comments,reviews,mergeStateStatus,statusCheckRollup'
    pr=json.loads(output('gh','pr','view',str(number),'--repo','NadOby/shear','--json',fields))
    return waiting(pr,head) and output('gh','api',f'repos/NadOby/shear/pulls/{number}/comments','--jq','length')=='0'


if __name__=='__main__':
    from pathlib import Path
    issue=json.load(sys.stdin)['current']['number']
    try:
        marker=DATA / 'ci-wait'
        sys.exit(0 if marker.exists() and pending(issue,marker.read_text()) else 1)
    except (subprocess.SubprocessError,ValueError,OSError,KeyError,TypeError):
        sys.exit(1)
