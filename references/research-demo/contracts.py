"""Small pure examples of admission, evidence and coverage rules.
The host supplies the identities, verified metadata and effective backend profile.
These functions do not inspect or secure real CLIs, files, access lists or services.
"""
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from lab_core import Conflict, require, digest, wire

@dataclass(frozen=True)
class Profile:
    account: str
    project: str
    engine: str
    version: str
    capabilities: frozenset[str]
    effective_tools: frozenset[str]   # includes intrinsic tools
    destination: str                 # where model input actually goes
    inventory_complete: bool = True

@dataclass(frozen=True)
class Source:
    ref: str                         # verified version, not a mutable path
    project: str
    snapshot: str
    slot: str
    readers: frozenset[str]
    destinations: frozenset[str]
    approved: bool = True

@dataclass(frozen=True)
class Grant:
    ref: str
    target_project: str
    target_account: str
    destination: str
    expires: int
    withdrawn: bool = False

def context(task, profile, catalog, policy, tick, grants=(), notes=()):
    """Compile an immutable, reference-only packet. Inputs are trusted, not user JSON.
    The caller must re-evaluate rules at use time. max_bytes measures JSON bytes, not tokens.
    Raw notes are NOT accepted: they too must already be versioned in catalog.
    """
    require(profile.project==task['project']==policy['project'] and profile.account==policy['account'],'scope')
    require(profile.inventory_complete and profile.version and profile.destination in policy['destinations'],'unverified profile')
    require(set(task['required'])<=profile.capabilities,'capability')
    toolset=profile.effective_tools
    allow=set.intersection(*(set(policy[k]) for k in ('site','project_tools','role','task_tools','granted')))
    require(set(policy['needed'])<=toolset<=allow,'effective tool set')
    require(all(policy[k] for k in ('policy_rev','role_rev','prompt_rev','skill_rev')),'missing revision')
    def allowed(src):
        if not (src.approved and profile.destination in src.destinations):return False
        if src.project==task['project']:return profile.account in src.readers
        return any(g.ref==src.ref and g.target_project==task['project'] and
                   g.target_account==profile.account and g.destination==profile.destination and
                   not g.withdrawn and tick<g.expires for g in grants)
    def resolve(item):
        src=catalog.get(item['ref'])
        require(src and src.ref==item['ref'] and allowed(src),'source unavailable')
        require(src.snapshot==task['snapshot'] and src.slot==item['slot'],'wrong input revision or slot')
        require(src.slot in policy['slots'],'role cannot read that slot')
        return {'ref':src.ref,'slot':src.slot}
    packet={k:task[k] for k in ('project','order','rev','task','attempt','generation',
              'snapshot','question','rule','required','slot','ceiling','job')}
    require(task['backend']==profile.engine,'engine mismatch')
    packet.update(account=profile.account,engine=profile.engine,version=profile.version,
        destination=profile.destination,tools=sorted(toolset),files=[resolve(f)for f in task['files']],
        revisions={k:policy[k]for k in ('policy_rev','role_rev','prompt_rev','skill_rev')},notes=[])
    require(len(wire(packet).encode('utf8'))<=policy['max_bytes'],'required material would be truncated')
    # Independent review: do not pass conversational memory or the first author's analysis.
    if not policy['blind_review']:
        for ref in dict.fromkeys(notes):
            src=catalog.get(ref)
            if (not src or src.ref!=ref or src.snapshot!=task['snapshot'] or src.slot!='note'
                    or 'note' not in policy['slots'] or not allowed(src)):continue
            with_note={**packet,'notes':[*packet['notes'],ref]}
            if len(wire(with_note).encode('utf8'))<=policy['max_bytes']:packet=with_note
    return packet,digest(packet)

def check_claim(claim, table, *, manuscript, snapshot, manifest):
    """Verify ONE registered claim against an identified, normalized, fractional metric.
    Requires a unique key, an explicit display rule and a manuscript anchor. No text mining.
    """
    require(claim['manuscript']==manuscript and claim['anchor'].strip(),'draft version or location')
    require(claim['snapshot']==snapshot and claim['manifest']==manifest,'stale source')
    require(claim['unit']=='%' and type(claim['places'])is int and 0<=claim['places']<=4,'unit or precision')
    keys=('snapshot','manifest','row','group','method','metric','split','population')
    matches=[r for r in table if all(r[k]==claim[k]for k in keys)]
    require(len(matches)==1,'missing or ambiguous cell')
    row=matches[0]
    require(row['unit']=='fraction' and type(row['value'])is str,'source units')
    base=Decimal(row['value'])
    require(base.is_finite() and 0<=base<=1,'fraction out of range')
    quantum=Decimal(1).scaleb(-claim['places'])
    result=(base*100).quantize(quantum,rounding=ROUND_HALF_UP)
    require(claim['display']==format(result,'f')+'%','display mismatch')
    return {'anchor':claim['anchor'],'source':row['manifest'],'row':row['row'],
            'display':claim['display'],'status':'cell_matches'}

def search_progress(previous, reports):
    """Keep a cursor for each source for ONE question/query version.
    A successful response must explicitly cover the requested window, even if empty.
    """
    require(previous and set(reports)<=set(previous),'unknown source or missing plan')
    next_cursor=dict(previous)
    incomplete=[]
    candidates=[]
    for name,start in previous.items():
        r=reports.get(name)
        if not r or r.get('start')!=start or r.get('complete') is not True or not r.get('through'):
            incomplete.append(name)
            continue
        require(r['through']>=start and type(r['ids'])is list,'invalid search window')
        next_cursor[name]=r['through']
        candidates.extend([{'source':name,'id':i}for i in dict.fromkeys(r['ids'])])
    return dict(cursors=next_cursor,incomplete=incomplete,candidates=candidates,
                fully_checked=not incomplete)

def check_build(result, expected_source, fetched):
    """A staged build is matched to a newly ingested PDF using external metadata."""
    require(result['success'] is True and result['has_pdf'] is True,'compile failed')
    require(fetched['source']==expected_source and fetched['build_id']==result['build_id']
            and fetched['file']==result['pdf'] and fetched['manifest'],'wrong build')
    return fetched['manifest']

