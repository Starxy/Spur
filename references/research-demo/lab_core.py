"""Executable design model, stdlib only. The caller is a trusted test harness.
It supplies synthetic actors, monotonic ticks and verified scheduler facts.
No network, process execution, real authorisation, file transfer or billing.
"""
from __future__ import annotations
import hashlib, json, sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

class Conflict(ValueError):
    """Reject without changing the ledger."""

def require(ok, reason):
    if not ok:
        raise Conflict(reason)

def wire(x):
    return json.dumps(x, sort_keys=True, ensure_ascii=False, separators=(',',':'), allow_nan=False)

def digest(x):
    return hashlib.sha256(wire(x).encode()).hexdigest()

@dataclass(frozen=True)
class Worker:
    who: str
    project: str
    backend: str
    capabilities: frozenset[str]

class Lab:
    def __init__(self, path=':memory:'):
        self.db=sqlite3.connect(path,isolation_level=None,timeout=5)
        self.db.row_factory=sqlite3.Row
        self.db.executescript(Path(__file__).with_name('schema.sql').read_text('utf-8-sig'))

    def close(self):
        self.db.close()

    def _do(self, stmt, *args):
        return self.db.execute(stmt,args)

    def _row(self, stmt, *args):
        r=self._do(stmt,*args).fetchone()
        require(r is not None, 'missing record')
        return dict(r)

    @contextmanager
    def _tx(self):
        self._do('BEGIN IMMEDIATE')
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def _event(self, scope, kind, entity, **payload):
        self._do('INSERT INTO outbox(oid,rev,kind,entity,data) VALUES(?,?,?,?,?)',
                 scope['oid'],scope['rev'],kind,entity,wire(payload))

    def events(self):
        return [{**dict(r),'data':json.loads(r['data'])} for r in self._do('SELECT * FROM outbox ORDER BY seq')]

    def consume_locally(self, consumer, seq):
        """Demonstrates a local inbox. External delivery still requires its own receipt."""
        with self._tx():
            return self._do('INSERT OR IGNORE INTO received VALUES(?,?)',consumer,seq).rowcount==1

    def order(self, oid):
        return self._row('SELECT *,id AS oid FROM orders WHERE id=?',oid)

    def task(self, tid):
        return self._row('''SELECT t.*,o.project,o.owner,o.pi,o.rev AS live,v.snapshot,v.rule,v.question
                FROM tasks t JOIN orders o ON o.id=t.oid
                JOIN revisions v ON v.oid=t.oid AND v.rev=t.rev WHERE t.id=?''',tid)

    def _attempt(self, aid):
        a=self._row('SELECT * FROM attempts WHERE id=?',aid)
        return a,self.task(a['tid'])

    def _current(self, a, t, tick):
        return (t['state']=='running' and t['rev']==t['live'] and t['generation']==a['generation']
                and a['until_tick']>tick and a['delivery']=='received')

    def _accepted(self, tid):
        return self._row('''SELECT c.ref,a.assignee,x.manifest FROM checks c
                    JOIN artifacts x ON c.ref=x.ref JOIN attempts a ON a.id=x.attempt WHERE c.tid=?''',tid)

    def start(self, oid, project, owner, pi, ceiling, question, snapshot, rule):
        require(owner and pi and question and snapshot and rule and type(ceiling) is int and ceiling>=0,'bad order')
        with self._tx():
            self._do('INSERT INTO orders(id,project,owner,pi,rev,ceiling) VALUES(?,?,?,?,1,?)',
                     oid,project,owner,pi,ceiling)
            self._do('INSERT INTO revisions VALUES(?,?,?,?,?)',oid,1,question,snapshot,rule)
            self._event(self.order(oid),'revision.opened',oid,snapshot=snapshot)

    def _freeze(self, o):
        oid,expected=o['oid'],o['rev']
        self._do("""UPDATE tasks SET state='retired' WHERE oid=? AND rev=? AND state NOT IN ('accepted','retired')""",oid,expected)
        # A never-sent job can be released locally. Unknown or live jobs still count.
        for row in self._do("""SELECT j.op,j.amount,j.tid FROM jobs j JOIN tasks t ON j.tid=t.id
                          WHERE t.oid=? AND t.rev=? AND j.phase='prepared'""",oid,expected).fetchall():
            self._do("UPDATE jobs SET phase='cancelled',charged=0,stop_requested=1 WHERE op=?",row['op'])
            self._do("UPDATE orders SET held=held-? WHERE id=?",row['amount'],oid)
            self._event(o,'job.withdrawn',row['op'],tid=row['tid'])

    def _paused(self, o):
        return bool(self._do(
            "SELECT 1 FROM decisions WHERE oid=? AND rev=? AND action<>'continue'",
            o['oid'],o['rev']).fetchone())

    def _participated(self, tid, actor):
        # Include prior owners of this task: a handoff must not erase authorship.
        return bool(self._do(
            "SELECT 1 FROM attempts WHERE tid=? AND assignee=? AND delivery='received'",
            tid,actor).fetchone())

    def revise(self, oid, pi, expected, question, snapshot, rule):
        """Freeze old work. Cancellation of remote work is a separate decision."""
        with self._tx():
            o=self.order(oid)
            require(pi==o['pi'] and o['rev']==expected and question and snapshot and rule,'stale or unauthorised revision')
            self._freeze(o)
            self._event(o,'revision.closed',oid,next_rev=expected+1)
            self._do('UPDATE orders SET rev=rev+1 WHERE id=?',oid)
            self._do('INSERT INTO revisions VALUES(?,?,?,?,?)',oid,expected+1,question,snapshot,rule)
            self._event(self.order(oid),'revision.opened',oid,snapshot=snapshot)

    def add(self, oid, actor, rev, tid, kind, slot, *, needs=(), parents=(), ceiling=0):
        """Append-only edges to already existing tasks. Every edge in this model requires acceptance."""
        parents,needs=tuple(parents),frozenset(needs)
        with self._tx():
            o=self.order(oid)
            require(not self._paused(o),'decision freezes this revision')
            require(rev==o['rev'] and actor in (o['owner'],o['pi']),'scope')
            require(kind in ('collect','compute','review','write') and slot,'invalid contract')
            require(type(ceiling) is int and ((ceiling>0)==(kind=='compute')) and ceiling>=0,'invalid cap')
            require(kind!='compute' or needs.intersection({'compute','auto_compute'}),'missing compute capability')
            require(kind!='review' or parents,'empty review')
            if 'auto_compute' in needs:
                require(kind=='compute' and actor==o['pi'],'PI pre-authorization required')
            self._do('INSERT INTO tasks(id,oid,rev,kind,slot,need,ceiling) VALUES(?,?,?,?,?,?,?)',
                     tid,oid,rev,kind,slot,wire(sorted(set(needs))),ceiling)
            for prior in parents:
                p=self.task(prior)
                require(prior!=tid and p['oid']==oid and p['rev']==rev,'dependency scope')
                self._do('INSERT INTO deps VALUES(?,?)',tid,prior)
            self._event(o,'task.planned',tid,kind_name=kind,parents=list(parents),slot=slot)

    def claim(self, tid, aid, worker:Worker, tick, ttl=50, *, compile_for=None):
        """Trusted profiles. Optional local policy evaluation is pure, with no outside I/O.
        Rejecting a packet also rolls back the generation change and any expiry notice.
        """
        with self._tx():
            t=self.task(tid)
            require(t['live']==t['rev'] and t['state'] in ('ready','running'),'inactive task')
            require(worker.project==t['project'] and worker.who and worker.backend,'worker scope')
            require(ttl>0 and set(json.loads(t['need']))<=worker.capabilities,'missing capability')
            last=t['generation']
            if t['state']=='running':
                a=self._row('SELECT * FROM attempts WHERE tid=? AND generation=?',tid,last)
                require(tick>=a['until_tick'],'lease active')
                # An uncertain external action must be reconciled before changing execution attempt.
                require(a['delivery']!='uncertain','reconcile delivery')
                self._event(t,'attempt.expired',a['id'],tid=tid)
            files=[]
            for row in self._do('SELECT parent FROM deps WHERE child=? ORDER BY parent',tid):
                p=self.task(row[0])
                require(p['state']=='accepted','missing accepted input')
                evidence=self._accepted(p['id'])
                if t['kind']=='review':
                    require(not self._participated(p['id'],worker.who),'reviewer was producer')
                files.append({'slot':p['slot'],'ref':evidence['ref']})
            job=self._do('SELECT op,phase,remote FROM jobs WHERE tid=?',tid).fetchone()
            packet=dict(project=t['project'],order=t['oid'],rev=t['rev'],task=tid,generation=last+1,
                        attempt=aid,snapshot=t['snapshot'],question=t['question'],rule=t['rule'],files=files,
                        required=json.loads(t['need']),slot=t['slot'],ceiling=t['ceiling'],backend=worker.backend,
                        job=dict(job)if job else None)
            if compile_for is not None:
                compiled=compile_for(json.loads(wire(packet)))
                require(isinstance(compiled,dict) and all(k in compiled and wire(compiled[k])==wire(v)
                        for k,v in packet.items()),'compiler changed task identity or inputs')
                require(compiled.get('account')==worker.who and compiled.get('engine')==worker.backend
                        and compiled.get('revisions'),'missing policy binding')
                packet=compiled
            self._do('INSERT INTO attempts(id,tid,generation,assignee,backend,packet,until_tick) VALUES(?,?,?,?,?,?,?)',
                     aid,tid,last+1,worker.who,worker.backend,wire(packet),tick+ttl)
            self._do("UPDATE tasks SET state='running',generation=generation+1 WHERE id=?",tid)
            self._event(t,'attempt.prepared',aid,tid=tid,generation=last+1,digest=digest(packet))
            return packet

    def delivery(self, aid, state, tick, *, packet_hash=None):
        """Persist uncertain BEFORE sending. Checked dispatches must identify the exact payload.
        Plain demo.py uses a trusted synthetic receipt. See handoff.py for the checked path.
        """
        with self._tx():
            a,t=self._attempt(aid)
            require(t['generation']==a['generation'] and t['live']==t['rev'] and t['state']=='running','retired')
            packet=json.loads(a['packet'])
            if 'revisions' in packet or packet_hash is not None:
                require(packet_hash==digest(packet),'wrong packet digest')
            if a['delivery']==state:return False
            require((a['delivery'],state)in {('prepared','uncertain'),('uncertain','received'),('uncertain','not_received')},'delivery sequence')
            if state=='uncertain':require(tick<a['until_tick'],'expired')
            self._do('UPDATE attempts SET delivery=? WHERE id=?',state,aid)
            if state=='not_received':
                self._do("UPDATE tasks SET state='ready' WHERE id=?",t['id'])
            self._event(t,'attempt.'+state,aid,tid=t['id'])
            return True

    def operation(self, aid, backend, amount, recipe):
        a,t=self._attempt(aid)
        require(t['kind']=='compute'and type(amount)is int and 0<amount<=t['ceiling'] and backend and recipe,'invalid compute request')
        # Semantic identity deliberately omits session and attempt. One job per compute task here.
        body=dict(project=t['project'],order=t['oid'],rev=t['rev'],task=t['id'],
                  snapshot=t['snapshot'],backend=backend,amount=amount,recipe=recipe,
                  inputs=json.loads(a['packet'])['files'],output=t['slot'])
        return body,digest(body)

    def approve(self, token, pi, aid, backend, amount, recipe, tick, ttl=12):
        with self._tx():
            a,t=self._attempt(aid)
            require(pi==t['pi'] and self._current(a,t,tick) and ttl>0,'invalid approval')
            _,op=self.operation(aid,backend,amount,recipe)
            self._do('INSERT INTO approvals VALUES(?,?,?,?,?,0)',token,aid,op,pi,tick+ttl)
            self._event(t,'job.authorized',op,attempt=aid,amount=amount)
            return op

    def reserve(self, aid, backend, amount, recipe, tick, token=None):
        """A single transaction reserves capacity and records the one intended external job."""
        with self._tx():
            a,t=self._attempt(aid)
            require(self._current(a,t,tick),'invalid attempt')
            body,op=self.operation(aid,backend,amount,recipe)
            old=self._do('SELECT * FROM jobs WHERE tid=?',t['id']).fetchone()
            if old:
                require(old['op']==op and old['body']==wire(body),'new operation requires new task')
                return op
            if token is not None:
                ok=self._do('''UPDATE approvals SET used=1 WHERE id=? AND used=0 AND attempt=?
                             AND operation=? AND until_tick>? AND by_pi=?''',token,aid,op,tick,t['pi'])
                require(ok.rowcount==1,'wrong or expired grant')
            else:
                require('auto_compute' in json.loads(t['need']),'approval required')
            ok=self._do('''UPDATE orders SET held=held+? WHERE id=? AND rev=? AND spent+held+?<=ceiling''',
                        amount,t['oid'],t['rev'],amount)
            require(ok.rowcount==1,'order budget exhausted')
            self._do('INSERT INTO jobs(op,tid,origin,body,backend,amount) VALUES(?,?,?,?,?,?)',
                     op,t['id'],aid,wire(body),backend,amount)
            self._event(t,'job.reserved',op,amount=amount,tid=t['id'])
            return op


    def job(self, op):
        return self._row('SELECT * FROM jobs WHERE op=?',op)

    def send_once(self, op):
        """A True return permits ONE submission. Persist ambiguity before leaving the DB."""
        with self._tx():
            j=self.job(op)
            t=self.task(j['tid'])
            if j['phase']!='prepared' or j['stop_requested'] or t['live']!=t['rev']:return False
            self._do("UPDATE jobs SET phase='unknown' WHERE op=?",op)
            self._event(t,'job.submission_unknown',op,tid=j['tid'])
            return True

    def observe(self, op, backend, remote, attested_op):
        """A trusted runner located the job by exact operation. A local id alone cannot establish this."""
        with self._tx():
            j=self.job(op)
            require(remote and backend==j['backend'] and attested_op==op,'mismatched job')
            if j['remote']:
                require(j['remote']==remote,'conflicting remote receipt')
                return False
            require(j['phase']=='unknown','not pending')
            self._do("UPDATE jobs SET phase='running',remote=? WHERE op=?",remote,op)
            self._event(self.task(j['tid']),'job.located',op,remote=remote,stop=bool(j['stop_requested']))
            return True

    def request_stop(self, op, actor):
        with self._tx():
            j=self.job(op);t=self.task(j['tid'])
            require(actor in (t['pi'],t['owner']),'not responsible')
            if j['stop_requested']or j['phase']not in ('prepared','unknown','running'):return False
            self._do("UPDATE jobs SET stop_requested=1 WHERE op=?",op)
            self._do("UPDATE tasks SET state='retired' WHERE id=?",t['id'])
            if j['phase']=='prepared':
                self._do("UPDATE jobs SET phase='cancelled',charged=0 WHERE op=?",op)
                self._do('UPDATE orders SET held=held-? WHERE id=?',j['amount'],t['oid'])
                self._event(t,'job.withdrawn',op,tid=t['id'])
            else:
                self._event(t,'job.stop_requested',op,tid=t['id'])
            return True

    def confirm_not_sent(self, op, pi, verified_final_rejection):
        """Simulated trusted runner supplied a durable, definitive no-submit receipt.
        'Not found', cached status and timeout are never such a receipt.
        """
        with self._tx():
            j=self.job(op);t=self.task(j['tid'])
            require(pi==t['pi'] and j['phase']=='unknown' and j['remote'] is None,'not unresolved')
            proof=verified_final_rejection
            require(isinstance(proof,dict) and proof.get('op')==op and
                    proof.get('backend')==j['backend'] and proof.get('state')=='definitively_rejected'
                    and proof.get('receipt'),'insufficient negative evidence')
            self._do("UPDATE jobs SET phase='not_submitted',charged=0 WHERE op=?",op)
            self._do("UPDATE tasks SET state='retired' WHERE id=?",t['id'])
            self._do("UPDATE orders SET held=held-? WHERE id=?",j['amount'],t['oid'])
            self._event(t,'job.not_submitted',op,tid=t['id'],receipt=proof['receipt'])

    def settle(self, op, backend, remote, phase, charged, outputs=None):
        """Trusted terminal observation. Booking actual cost survives a pivot or a late cancel."""
        with self._tx():
            j=self.job(op);t=self.task(j['tid'])
            require(backend==j['backend'] and remote and remote==j['remote'],'bad remote identity')
            require(phase in ('succeeded','failed','cancelled') and type(charged)is int and charged>=0,'invalid outcome')
            require(outputs is None or isinstance(outputs,str) and outputs,'bad output reference')
            if j['phase']!='running':
                require(j['phase']==phase and j['charged']==charged and
                        (outputs is None or j['outputs']==outputs),'conflicting terminal receipt')
                return False
            self._do('UPDATE jobs SET phase=?,charged=?,outputs=? WHERE op=?',phase,charged,outputs,op)
            self._do('UPDATE orders SET held=held-?,spent=spent+? WHERE id=?',j['amount'],charged,t['oid'])
            historical=t['rev']!=t['live'] or t['state']=='retired' or bool(j['stop_requested'])
            if not historical and phase in ('failed','cancelled'):
                self._do("UPDATE tasks SET state='blocked' WHERE id=?",t['id'])
            self._event(t,'job.settled',op,phase=phase,charged=charged,historical=historical,
                        over_reservation=charged>j['amount'],needs_files=phase=='succeeded' and not outputs)
            return True

    def collect(self, op, remote, outputs):
        """A separately verified file manifest may arrive after the scheduler ends."""
        with self._tx():
            j=self.job(op)
            require(j['phase']=='succeeded' and remote==j['remote'] and isinstance(outputs,str) and outputs,'bad recovery')
            if j['outputs']:
                require(j['outputs']==outputs,'manifest changed')
                return False
            self._do('UPDATE jobs SET outputs=? WHERE op=?',outputs,op)
            self._event(self.task(j['tid']),'job.files_recovered',op)
            return True

    def offer(self, aid, slot, snapshot, value, tick, *, job=None):
        """Called after file ingest. value is a verified manifest reference, never a raw path."""
        with self._tx():
            a,t=self._attempt(aid)
            require(a['delivery']=='received' and isinstance(value,str) and value,'not received or empty')
            require(slot==t['slot'] and snapshot==t['snapshot'],'contract mismatch')
            needed=json.loads(a['packet'])['files']
            payload=dict(slot=slot,snapshot=snapshot,value=value,inputs=needed,job=job)
            ref=digest([aid,payload])
            if self._do('SELECT 1 FROM artifacts WHERE ref=?',ref).fetchone():return ref
            if t['kind']=='compute':
                j=self.job(job)
                require(j['tid']==t['id'] and j['phase']=='succeeded' and j['outputs']==value,'unverified compute output')
            else:require(job is None,'unexpected job')
            current=self._current(a,t,tick)
            self._do('INSERT INTO artifacts VALUES(?,?,?,?,?)',ref,aid,slot,wire(payload),int(current))
            if current:self._do("UPDATE tasks SET state='delivered' WHERE id=?",t['id'])
            self._event(t,'artifact.delivered' if current else 'artifact.history_only',ref,attempt=aid,tid=t['id'])
            return ref

    def accept(self, ref, reviewer, note):
        self._check(ref,reviewer,note,positive=True)

    def reject(self, ref, reviewer, note):
        self._check(ref,reviewer,note,positive=False)

    def _check(self, ref, reviewer, note, positive):
        with self._tx():
            item=self._row('SELECT * FROM artifacts WHERE ref=?',ref)
            a,t=self._attempt(item['attempt'])
            require(item['current_on_arrival'] and t['live']==t['rev'] and t['state']=='delivered'
                    and a['generation']==t['generation'],'not a current delivery')
            require(reviewer in (t['owner'],t['pi']) and not self._participated(t['id'],reviewer)
                    and note.strip(),'review identity or note')
            if not positive:
                self._do("UPDATE tasks SET state='blocked' WHERE id=?",t['id'])
                self._event(t,'artifact.rejected',ref,tid=t['id'],by=reviewer,note=note)
                return
            self._do('INSERT INTO checks VALUES(?,?,?,?)',t['id'],ref,reviewer,note)
            self._do("UPDATE tasks SET state='accepted' WHERE id=?",t['id'])
            self._event(t,'artifact.accepted',ref,tid=t['id'],by=reviewer)

    def decide(self, oid, rev, pi, review_task, action, reason):
        with self._tx():
            o=self.order(oid);t=self.task(review_task)
            require(pi==o['pi'] and rev==o['rev'] and t['oid']==oid and t['rev']==rev,'stale or unauthorized decision')
            require(t['kind']=='review' and t['state']=='accepted','missing independent report')
            require(action in ('continue','hold','revise','stop') and reason.strip(),'invalid decision')
            evidence=self._accepted(review_task)
            self._do('INSERT INTO decisions VALUES(?,?,?,?,?,?)',oid,rev,evidence['ref'],pi,action,reason)
            if action!='continue':
                self._freeze(o)
            self._event(o,'decision.recorded',review_task,action=action)

