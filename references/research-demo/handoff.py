"""A narrow, executable B/C/D/G handoff. The screen H may be offline.
This is a deterministic teaching example, not an implementation of Hapi, ACP
or Codex. Endpoint identities, policy snapshots and all receipts are synthetic.
"""
from dataclasses import dataclass
import json
from typing import Protocol
from contracts import Profile, Source, context
from lab_core import Lab, Worker, Conflict, digest, require, wire


def affected(lab, seq):
    """B: read an internal outbox event as a hint. Only today's facts can unblock a task.
    Read-only, safe to replay. The final comparison and claim are atomic in Lab.claim.
    Real subscriptions must also process task.planned and run a periodic reconciliation.
    """
    event = lab._row("SELECT * FROM outbox WHERE seq=?", seq)
    if event['kind'] != 'artifact.accepted':
        return []
    tid = json.loads(event['data'])['tid']
    parent = lab.task(tid)
    if (parent['oid'] != event['oid'] or parent['live'] != event['rev']
            or parent['rev'] != event['rev'] or parent['state'] != 'accepted'
            or lab._accepted(tid)['ref'] != event['entity']):
        return []
    sql = """SELECT t.id FROM deps d JOIN tasks t ON d.child=t.id
             WHERE d.parent=? AND t.oid=? AND t.rev=? AND t.state='ready'
             AND NOT EXISTS (SELECT 1 FROM deps x JOIN tasks p ON p.id=x.parent
                             WHERE x.child=t.id AND p.state!='accepted') ORDER BY t.id"""
    return [r['id'] for r in lab._do(sql, tid, parent['oid'], parent['rev'])]


@dataclass(frozen=True)
class Admission:
    """C: a trusted local snapshot supplied afresh at each operation.
    No network call during a ledger transaction. Production code must also
    lock or compare the current policy revision at commit and enforce it at use.
    """
    profile: Profile
    catalog: dict
    policy: dict
    grants: tuple = ()
    notes: tuple = ()

    def compile(self, task, tick):
        env, _ = context(task, self.profile, self.catalog, self.policy, tick,
                         grants=self.grants, notes=self.notes)
        env['backend'] = self.profile.engine
        return env

    def prepare(self, lab, tid, aid, tick, ttl=30):
        p = self.profile
        worker = Worker(p.account, p.project, p.engine, p.capabilities)
        return lab.claim(tid, aid, worker, tick, ttl,
                         compile_for=lambda base: self.compile(base, tick))

    def recheck(self, lab, aid, tick, *, before_send=False):
        a, task = lab._attempt(aid)
        require(a['generation']==task['generation'] and task['live']==task['rev']
                and task['state']=='running' and a['until_tick']>tick, 'inactive attempt')
        require(a['delivery']==('prepared' if before_send else 'received'), 'dispatch phase')
        prior = json.loads(a['packet'])
        require(a['assignee']==self.profile.account, 'wrong caller')
        require(wire(self.compile(prior, tick))==wire(prior), 'profile or authorization changed')
        return prior


def receipt_for(packet):
    """Creates a simulated durable acknowledgement. A hash is not authentication."""
    return dict(kind='attempt.received', attempt=packet['attempt'], generation=packet['generation'],
                account=packet['account'], engine=packet['engine'], packet_hash=digest(packet))


class Endpoint(Protocol):
    """D: a real host needs authenticated, durable storage and a verified identity."""
    def probe(self) -> Profile: ...
    def dispatch(self, packet: dict) -> dict | None: ...
    def reconcile(self, aid: str) -> dict | None: ...


class InMemoryEndpoint:
    """Test double. A lost first reply is distinct from an absent message."""
    def __init__(self, profile, lose_reply=False):
        self.profile = profile
        self.inbox = {}
        self.lose_reply = lose_reply
        self.calls = 0

    def probe(self):
        return self.profile

    def dispatch(self, packet):
        self.calls += 1
        require((packet['account'], packet['project'], packet['engine'], packet['version']) ==
                (self.profile.account, self.profile.project, self.profile.engine, self.profile.version),
                'wrong host')
        aid, receipt = packet['attempt'], receipt_for(packet)
        require(self.inbox.setdefault(aid, receipt) == receipt, 'conflicting envelope')
        return None if self.lose_reply else dict(receipt)

    def reconcile(self, aid):
        return dict(self.inbox[aid]) if aid in self.inbox else None


def acknowledge(lab, aid, receipt, tick):
    """Apply a positive receipt from a trusted channel. A missing reply is not a rejection."""
    if receipt is None:
        return False
    attempt, _ = lab._attempt(aid)
    packet = json.loads(attempt['packet'])
    expected = receipt_for(packet)
    require(wire(expected)==wire(receipt), 'not a matching receipt')
    return lab.delivery(aid, 'received', tick, packet_hash=expected['packet_hash'])


def dispatch(lab, admission, host: Endpoint, aid, tick):
    """External call is outside the transaction. If it raises, delivery stays uncertain."""
    require(host.probe()==admission.profile, 'host capabilities changed')
    packet = admission.recheck(lab, aid, tick, before_send=True)
    ok = lab.delivery(aid, 'uncertain', tick, packet_hash=digest(packet))
    require(ok, 'already dispatched')
    return acknowledge(lab, aid, host.dispatch(packet), tick)


def prepare_case(lab):
    """One checked input enables two independent local checks, no machine jobs."""
    lab.start('S1', 'group', 'owner', 'pi', 0, '两项检查能否分别开始？', 'snapshot', '缺材料先等待')
    lab.add('S1', 'owner', 1, 'list', 'collect', 'row-keys', needs=['read'])
    for tid,slot in [('inspect','differences'), ('count','totals')]:
        lab.add('S1', 'owner', 1, tid, 'collect', slot, needs=['read'], parents=['list'])
    # G receives one human delivery. As in demo.py, this first receipt is simulated.
    lab.claim('list', 'human-1', Worker('human', 'group', 'human', frozenset({'read'})), 0)
    lab.delivery('human-1', 'uncertain', 0)
    lab.delivery('human-1', 'received', 0)
    rows = ['sample-1', 'sample-2']
    ref = lab.offer('human-1', 'row-keys', 'snapshot', digest(rows), 1)
    require(affected(lab, lab.events()[-1]['seq'])==[], 'proposal unlocked a successor')
    lab.accept(ref, 'owner', '已核对行键')
    seq = lab.events()[-1]['seq']
    src = Source(ref, 'group', 'snapshot', 'row-keys', frozenset({'checker'}), frozenset({'local'}))
    p = Profile('checker', 'group', 'script', '1', frozenset({'read'}), frozenset({'read_rows'}), 'local')
    rules = dict(account=p.account, project=p.project, destinations=['local'], slots=['row-keys'],
                 policy_rev='p1', role_rev='analyst/1', skill_rev='checks/1', prompt_rev='none/1',
                 max_bytes=2048, blind_review=True, needed=['read_rows'])
    for k in ('site','project_tools','role','task_tools','granted'):
        rules[k] = ['read_rows']
    return seq, Admission(p, {ref:src}, rules), rows


def exercise():
    lab = Lab()
    try:
        seq, access, rows = prepare_case(lab)
        todo = affected(lab, seq)
        require(todo==['count','inspect'], 'fanout missing')
        result = {}
        calls = 0
        for tid in todo:
            aid = 'run-'+tid
            host = InMemoryEndpoint(access.profile, lose_reply=tid=='count')
            access.prepare(lab, tid, aid, 2)
            received = dispatch(lab, access, host, aid, 3)
            if not received:
                try:
                    acknowledge(lab, aid, {'kind':'messages-consumed'}, 3)
                except Conflict:
                    pass
                else:
                    raise AssertionError('a chat signal cannot prove delivery')
                require(acknowledge(lab, aid, host.reconcile(aid), 4), 'lost receipt')
            # E checks the scope again before reading the versioned material.
            envelope = access.recheck(lab, aid, 5)
            source = lab._accepted('list')
            require(envelope['files']==[{'ref':source['ref'],'slot':'row-keys'}]
                    and digest(rows)==json.loads(source['manifest'])['value'], 'wrong source')
            value = len(rows) if tid=='count' else len(rows)-len(set(rows))
            ref = lab.offer(aid, envelope['slot'], envelope['snapshot'], digest(value), 5)
            lab.accept(ref, 'owner', '已核对本地检查结果')
            result[envelope['slot']] = value
            calls += host.calls
        replay = affected(lab, seq)
        require(replay==[], 'completed work reselected')
        # H first comes online now. This demonstrates deduplication, not a durable UI.
        first = lab.consume_locally('H', seq)
        again = lab.consume_locally('H', seq)
        return dict(ready=todo, host_calls=calls, results=result, after_replay=replay,
                    view_on_first_and_second_delivery=[first,again])
    finally:
        lab.close()


if __name__=='__main__':
    print(json.dumps(exercise(), ensure_ascii=False, indent=2))

