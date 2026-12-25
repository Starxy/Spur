"""Standard-library regression tests. All identifiers are synthetic."""
import concurrent.futures, sqlite3, tempfile, threading, unittest
from pathlib import Path
from demo import receive, submit, rehearse, OWNER, PI, CODER, NEXT, DOC, AUDIT
from lab_core import Lab, Worker, Conflict

def setup(l):
    l.start('R','lab',OWNER,PI,10,'Question?','v1','rule')
    l.add('R',OWNER,1,'C','compute','output',needs=['compute'],ceiling=8)
    l.add('R',OWNER,1,'L','collect','source',needs=['read'])

class Plan(unittest.TestCase):
    def setUp(self):
        self.l=Lab();self.addCleanup(self.l.close)
        setup(self.l)
    def add_worker(self,ttl=50):
        return receive(self.l,'C','A',CODER,0,ttl)
    def reserve(self):
        self.add_worker()
        self.l.approve('g',PI,'A','lab1',6,'run',0)
        return self.l.reserve('A','lab1',6,'run',1,'g')
    def send(self):
        op=self.reserve(); self.assertTrue(self.l.send_once(op)); return op
    def known(self):
        op=self.send();self.assertTrue(self.l.observe(op,'lab1','J6',op));return op
    def settled(self):
        op=self.known();self.l.settle(op,'lab1','J6','succeeded',4,'out1');return op
    def pivot(self):
        self.l.revise('R',PI,1,'new question','v2','rule2')
    def lit(self,w=DOC):
        receive(self.l,'L','A-lit',w,1)
        return self.l.offer('A-lit','source','v1','page',2)
    def test_claim_requires_capability(self):
        with self.assertRaises(Conflict):self.l.claim('C','A',DOC,1)
        self.assertEqual(self.l.task('C')['generation'],0)
    def test_compute_task_must_declare_compute_capability(self):
        with self.assertRaisesRegex(Conflict,'missing compute'):
            self.l.add('R',OWNER,1,'C2','compute','predictions',needs=['read'],ceiling=2)
    def test_no_project_crossover(self):
        with self.assertRaises(Conflict):self.l.claim('L','S',Worker('agent','foreign','llm',frozenset({'read'})),0)
    def test_handoff_only_after_expiry(self):
        self.add_worker(4)
        with self.assertRaises(Conflict):self.l.claim('C','B',NEXT,3)
        self.assertEqual(receive(self.l,'C','B',NEXT,4)['generation'],2)
    def test_abort_unknown_delivery_then_reconcile(self):
        self.l.claim('C','A',CODER,0,ttl=1)
        self.l.delivery('A','uncertain',0)
        with self.assertRaises(Conflict):self.l.claim('C','B',CODER,1)
        self.l.delivery('A','not_received',1)
        self.assertEqual(receive(self.l,'C','B',NEXT,2)['generation'],2)
    def test_unreceived_cannot_offer(self):
        self.l.claim('L','A',DOC,1)
        with self.assertRaises(Conflict):self.l.offer('A','source','v1','page',2)
    def test_delivery_replay_no_extra_event(self):
        self.add_worker()
        self.assertFalse(self.l.delivery('A','received',1))
        self.assertEqual(len([r for r in self.l.events()if r['kind']=='attempt.received']),1)
    def test_needs_acceptance(self):
        self.l.add('R',OWNER,1,'P','write','paragraph',parents=['L'])
        ref=self.lit()
        with self.assertRaises(Conflict):self.l.claim('P','A',DOC,2)
        self.l.accept(ref,OWNER,'checked')
        self.assertEqual(self.l.claim('P','A',DOC,3)['files'],[{'slot':'source','ref':ref}])
    def test_no_foreign_dependencies(self):
        self.pivot()
        with self.assertRaises(Conflict):self.l.add('R',OWNER,2,'W','write','p',parents=['L'])
        with self.assertRaises(Conflict):self.l.task('W')
    def test_outputs_need_slot_and_snapshot(self):
        receive(self.l,'L','x',DOC,1)
        for slot,snap in [('wrong','v1'),('source','v0')]:
            with self.assertRaises(Conflict):self.l.offer('x',slot,snap,'file',2)
    def test_stale_candidate_cannot_be_accepted(self):
        r=self.lit();self.pivot()
        with self.assertRaises(Conflict):self.l.accept(r,OWNER,'old review')
    def test_self_approval_blocked(self):
        r=self.lit(Worker(OWNER,'lab','human',frozenset({'read'})))
        with self.assertRaises(Conflict):self.l.accept(r,OWNER,'signed')
    def test_approval_bound_to_request(self):
        self.add_worker();self.l.approve('g',PI,'A','lab1',6,'one',0)
        for args in [('lab2',6,'one'),('lab1',7,'one'),('lab1',6,'two')]:
            with self.assertRaises(Conflict):self.l.reserve('A',*args,1,'g')
        self.assertEqual(self.l.order('R')['held'],0)
        self.l.reserve('A','lab1',6,'one',1,'g')
    def test_approval_cannot_follow_handoff(self):
        self.add_worker(2);self.l.approve('g',PI,'A','lab1',6,'run',0)
        receive(self.l,'C','B',NEXT,2)
        with self.assertRaises(Conflict):self.l.reserve('B','lab1',6,'run',3,'g')
    def test_expired_grant(self):
        self.add_worker()
        self.l.approve('g',PI,'A','lab1',6,'run',0,1)
        with self.assertRaises(Conflict):self.l.reserve('A','lab1',6,'run',1,'g')
    def test_auto_compute_only_preapproved_by_pi(self):
        with self.assertRaises(Conflict):self.l.add('R',OWNER,1,'C2','compute','m',needs=['auto_compute'],ceiling=3)
        self.l.add('R',PI,1,'C2','compute','m',needs=['auto_compute'],ceiling=3)
        receive(self.l,'C2','A2',Worker('s','lab','local',frozenset({'auto_compute'})),0)
        self.l.reserve('A2','batch',3,'x',1)
        self.assertEqual(self.l.order('R')['held'],3)
    def test_cannot_expand_without_pi(self):
        with self.assertRaises(Conflict):self.l.revise('R',OWNER,1,'other','v2','rule2')
        self.add_worker()
        with self.assertRaises(Conflict):self.l.approve('x',OWNER,'A','lab1',5,'job',1)
        with self.assertRaises(Conflict):self.l.approve('x',PI,'A','lab1',9,'job',1)
    def test_one_reservation_despite_duplicate_request(self):
        op=self.reserve()
        self.assertEqual(op,self.l.reserve('A','lab1',6,'run',2,'g'))
        with self.assertRaises(Conflict):self.l.reserve('A','lab1',6,'changed',2,'g')
        self.assertEqual(self.l.order('R')['held'],6)
    def test_order_budget_spans_tasks_and_branch(self):
        self.send();self.pivot()
        self.l.add('R',OWNER,2,'C2','compute','p',needs=['compute'],ceiling=6)
        receive(self.l,'C2','B',NEXT,4)
        self.l.approve('grant',PI,'B','batch',5,'second',4)
        with self.assertRaises(Conflict):self.l.reserve('B','batch',5,'second',5,'grant')
        self.assertEqual(self.l.order('R')['held'],6)
        self.assertEqual(self.l._row('SELECT used FROM approvals WHERE id=?','grant')['used'],0)
    def test_unknown_not_resubmitted(self):
        op=self.send()
        self.assertFalse(self.l.send_once(op))
        self.assertEqual(self.l.job(op)['phase'],'unknown')
        self.assertEqual(self.l.order('R')['held'],6)
    def test_exact_remote_match(self):
        op=self.send()
        with self.assertRaises(Conflict):self.l.observe(op,'lab1','J1','wrong')
        with self.assertRaises(Conflict):self.l.observe(op,'other','J1',op)
        self.l.observe(op,'lab1','J1',op)
        self.assertFalse(self.l.observe(op,'lab1','J1',op))
        with self.assertRaises(Conflict):self.l.observe(op,'lab1','J2',op)
    def test_cancel_not_settled(self):
        op=self.known()
        self.l.request_stop(op,OWNER)
        self.assertEqual(self.l.order('R')['held'],6)
        self.l.settle(op,'lab1','J6','cancelled',2)
        self.assertEqual(self.l.order('R')['held'],0)
        self.assertEqual(self.l.order('R')['spent'],2)
    def test_late_success_after_cancel_is_history(self):
        op=self.known();self.l.request_stop(op,OWNER)
        self.l.settle(op,'lab1','J6','succeeded',3,'out')
        self.l.offer('A','output','v1','out',2,job=op)
        self.assertEqual(self.l.events()[-1]['kind'],'artifact.history_only')
    def test_pivot_withdraws_only_prepared(self):
        op=self.reserve();self.pivot()
        self.assertFalse(self.l.send_once(op))
        self.assertEqual(self.l.order('R')['held'],0)
    def test_unknown_then_cancel_then_found(self):
        op=self.send();self.l.request_stop(op,PI)
        self.l.observe(op,'lab1','J6',op)
        self.assertTrue(self.l.events()[-1]['data']['stop'])
        self.l.settle(op,'lab1','J6','cancelled',2)
        self.assertEqual(self.l.order('R')['spent'],2)
    def test_settlement_replay_charges_once(self):
        op=self.settled()
        self.assertFalse(self.l.settle(op,'lab1','J6','succeeded',4,'out1'))
        with self.assertRaises(Conflict):self.l.settle(op,'lab1','J6','succeeded',5,'out1')
        self.assertEqual(self.l.order('R')['spent'],4)
    def test_underdelivery_requires_file_recovery(self):
        op=self.known();self.l.settle(op,'lab1','J6','succeeded',4)
        with self.assertRaises(Conflict):self.l.offer('A','output','v1','wrong',2,job=op)
        self.l.collect(op,'J6','file')
        self.assertFalse(self.l.collect(op,'J6','file'))
        with self.assertRaises(Conflict):self.l.collect(op,'J6','file2')
        self.l.offer('A','output','v1','file',3,job=op)
        self.assertFalse(self.l.send_once(op))
    def test_actual_overspend_preserved(self):
        op=self.known()
        self.l.settle(op,'lab1','J6','failed',11)
        self.assertEqual(self.l.order('R')['spent'],11)
        self.assertTrue(self.l.events()[-1]['data']['over_reservation'])
        with self.assertRaises(Conflict):self.l.offer('A','output','v1','file',3,job=op)
    def test_handoff_reuses_job(self):
        op=self.known();pkt=receive(self.l,'C','B',NEXT,51)
        self.assertEqual(pkt['job']['op'],op)
        self.assertEqual(self.l.reserve('B','lab1',6,'run',52),op)
        self.assertEqual(self.l.order('R')['held'],6)
    def test_stale_attempt_and_duplicate_receipt(self):
        op=self.settled()
        receive(self.l,'C','B',NEXT,51)
        old=self.l.offer('A','output','v1','out1',52,job=op)
        with self.assertRaises(Conflict):self.l.accept(old,OWNER,'no')
        new=self.l.offer('B','output','v1','out1',53,job=op)
        self.assertEqual(new,self.l.offer('B','output','v1','out1',53,job=op))
        self.l.accept(new,OWNER,'checked')
    def test_reviewer_separated_from_producer(self):
        r=self.lit();self.l.accept(r,OWNER,'ok')
        self.l.add('R',OWNER,1,'V','review','report',parents=['L'])
        with self.assertRaises(Conflict):self.l.claim('V','same',DOC,3)
        self.l.claim('V','review',AUDIT,3)
    def test_no_decision_without_accepted_review(self):
        with self.assertRaises(Conflict):self.l.decide('R',1,PI,'L','continue','bad')
    def test_inbox_dedupe_per_consumer(self):
        self.assertTrue(self.l.consume_locally('view',1))
        self.assertFalse(self.l.consume_locally('view',1))
        self.assertTrue(self.l.consume_locally('report',1))
    def test_pivot_conflict(self):
        self.pivot()
        with self.assertRaises(Conflict):self.pivot()
        self.assertEqual(self.l.order('R')['rev'],2)
    def test_demo_history_and_budget(self):
        d=rehearse()
        self.assertEqual(d['order']['spent'],12)
        self.assertEqual(d['order']['held'],0)
        self.assertEqual(d['events'][-1]['data']['action'],'hold')
        self.assertEqual(len([e for e in d['events']if e['kind']=='artifact.history_only']),2)
        self.assertEqual(len([e for e in d['events']if e['kind']=='job.reserved']),3)


    def test_delayed_terminal_after_recovery(self):
        op=self.known()
        self.l.settle(op,'lab1','J6','succeeded',3)
        self.l.collect(op,'J6','later')
        self.assertFalse(self.l.settle(op,'lab1','J6','succeeded',3))
        self.assertEqual(self.l.job(op)['outputs'],'later')
        self.assertEqual(self.l.order('R')['spent'],3)
        with self.assertRaises(Conflict):self.l.settle(op,'lab1','J6','succeeded',3,'other')

    def test_negative_observation_not_a_rejection(self):
        op=self.send()
        proof=dict(op=op,backend='lab1',state='not_found',receipt='transient')
        with self.assertRaises(Conflict):self.l.confirm_not_sent(op,PI,proof)
        self.assertEqual(self.l.order('R')['held'],6)
        proof.update(state='definitively_rejected',receipt='final-rejection')
        self.l.confirm_not_sent(op,PI,proof)
        self.assertEqual(self.l.order('R')['held'],0)
        self.assertFalse(self.l.send_once(op))
        self.assertEqual(self.l.task('C')['state'],'retired')


    def report(self):
        r=self.lit()
        self.l.accept(r,OWNER,'source OK')
        self.l.add('R',OWNER,1,'V','review','report',parents=['L'])
        receive(self.l,'V','X',AUDIT,4)
        v=self.l.offer('X','report','v1','comparison',5)
        self.l.accept(v,OWNER,'checked')

    def test_review_excludes_predecessor(self):
        op=self.settled()
        receive(self.l,'C','B',NEXT,51)
        ref=self.l.offer('B','output','v1','out1',52,job=op)
        self.l.accept(ref,OWNER,'file OK')
        self.l.add('R',OWNER,1,'V','review','report',parents=['C'])
        for who in (NEXT,CODER):
            with self.assertRaisesRegex(Conflict,'producer'):self.l.claim('V','r',who,53)
        self.l.claim('V','r',AUDIT,53)

    def test_accept_excludes_predecessor(self):
        receive(self.l,'L','first',Worker(OWNER,'lab','human',frozenset({'read'})),0,1)
        r=self.lit()
        with self.assertRaises(Conflict):self.l.accept(r,OWNER,'I was involved')
        self.l.accept(r,PI,'reviewed')

    def test_rejection_blocks_dependency(self):
        r=self.lit()
        self.l.add('R',OWNER,1,'P','write','paragraph',parents=['L'])
        self.l.reject(r,OWNER,'Need page reference')
        self.assertEqual(self.l.task('L')['state'],'blocked')
        self.assertEqual(self.l.events()[-1]['data']['note'],'Need page reference')
        with self.assertRaises(Conflict):self.l.accept(r,OWNER,'late')
        with self.assertRaises(Conflict):self.l.claim('P','A',DOC,3)

    def test_failed_compute_cannot_be_blindly_reclaimed(self):
        op=self.known()
        self.l.settle(op,'lab1','J6','failed',2)
        self.assertEqual(self.l.task('C')['state'],'blocked')
        with self.assertRaises(Conflict):self.l.claim('C','next',NEXT,99)

    def test_hold_withdraws_unsent_and_requires_revision(self):
        op=self.reserve()
        self.report()
        self.l.decide('R',1,PI,'V','hold','do not expand')
        self.assertFalse(self.l.send_once(op))
        self.assertEqual(self.l.order('R')['held'],0)
        with self.assertRaises(Conflict):self.l.add('R',OWNER,1,'P','write','draft')
        self.pivot()
        self.l.add('R',OWNER,2,'P','write','draft')

    def test_hold_does_not_erase_unknown(self):
        op=self.send()
        self.report()
        self.l.decide('R',1,PI,'V','hold','review scope')
        self.assertEqual(self.l.order('R')['held'],6)
        self.l.observe(op,'lab1','J6',op)
        self.l.settle(op,'lab1','J6','succeeded',5,'out')
        self.assertTrue(self.l.events()[-1]['data']['historical'])
        self.assertEqual(self.l.order('R')['spent'],5)
        self.l.offer('A','output','v1','out',9,job=op)
        self.assertEqual(self.l.events()[-1]['kind'],'artifact.history_only')

    def test_continue_still_requires_grant(self):
        self.add_worker()
        self.report()
        self.l.decide('R',1,PI,'V','continue','scope unchanged')
        self.l.add('R',OWNER,1,'P','write','draft')
        with self.assertRaises(Conflict):self.l.reserve('A','lab1',6,'run',6)



class Durable(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'test.db'
        l=Lab(self.path)
        try:setup(l)
        finally:l.close()

    def contest(self,action):
        latch=threading.Barrier(2,timeout=10)
        def worker(n):
            l=Lab(self.path)
            try:
                latch.wait()
                try:return action(l,n)
                except Conflict:return False
            finally:l.close()
        with concurrent.futures.ThreadPoolExecutor(max_workers=2)as pool:
            return list(pool.map(worker,(1,2)))

    def test_two_connections_compete(self):
        got=self.contest(lambda l,n:bool(l.claim('C','A'+str(n),CODER,1)))
        self.assertEqual(sorted(got),[False,True])

    def test_two_reservations_compete(self):
        l=Lab(self.path)
        try:
            l.add('R',OWNER,1,'C2','compute','output',needs=['compute'],ceiling=8)
            for n,tid in enumerate(['C','C2'],1):
                receive(l,tid,'A'+str(n),CODER,0)
                l.approve('g'+str(n),PI,'A'+str(n),'lab1',6,'job',0)
        finally:l.close()
        got=self.contest(lambda l,n:bool(l.reserve('A'+str(n),'lab1',6,'job',1,'g'+str(n))))
        self.assertEqual(sorted(got),[False,True])
        l=Lab(self.path)
        try:self.assertEqual(l.order('R')['held'],6)
        finally:l.close()

    def test_reopen_mid_submit(self):
        l=Lab(self.path)
        try:
            receive(l,'C','A',CODER,0)
            op=submit(l,'A','method',6,0)
        finally:l.close()
        l=Lab(self.path)
        try:
            self.assertFalse(l.send_once(op))
            l.observe(op,'batch-lab','J6',op)
            self.assertEqual(receive(l,'C','B',NEXT,51)['job']['remote'],'J6')
        finally:l.close()

    def test_outbox_failure_rolls_back_claim(self):
        l=Lab(self.path)
        try:
            l._do("""CREATE TRIGGER reject_outbox BEFORE INSERT ON outbox
                   BEGIN SELECT RAISE(ABORT,'simulated write failure'); END""")
            with self.assertRaises(sqlite3.IntegrityError):l.claim('C','A',CODER,0)
            self.assertEqual(l.task('C')['generation'],0)
            self.assertEqual(l._row('SELECT count(*) AS n FROM attempts')['n'],0)
        finally:l.close()

if __name__=='__main__':unittest.main()

