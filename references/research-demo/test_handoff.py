"""The checked handoff has no remote dependencies."""
from dataclasses import replace
import unittest
from handoff import affected, prepare_case, InMemoryEndpoint, dispatch, acknowledge, exercise, receipt_for
from lab_core import Lab, Conflict, Worker, digest


class CheckedHandoff(unittest.TestCase):
    def setUp(self):
        self.lab = Lab()
        self.addCleanup(self.lab.close)
        self.seq, self.access, _ = prepare_case(self.lab)
        self.host = InMemoryEndpoint(self.access.profile)
        self.aid = 'try1'

    def prepare(self):
        return self.access.prepare(self.lab, 'count', self.aid, 2, ttl=6)

    def begin(self):
        return dispatch(self.lab, self.access, self.host, self.aid, 3)

    def phase(self):
        return self.lab._attempt(self.aid)[0]['delivery']

    def test_offline_screen_and_two_checks(self):
        self.assertEqual(exercise(), dict(ready=['count','inspect'],host_calls=2,
                         results=dict(totals=2,differences=0), after_replay=[],
                         view_on_first_and_second_delivery=[True,False]))

    def test_only_acceptance_wakes_successors(self):
        self.assertEqual(affected(self.lab, self.seq-1), [])
        self.assertEqual(affected(self.lab, self.seq), ['count','inspect'])
        self.prepare()
        self.assertEqual(affected(self.lab, self.seq), ['inspect'])

    def test_requires_every_parent(self):
        self.lab.add('S1','owner',1,'use-both','write','text',parents=['list','count'])
        self.assertNotIn('use-both', affected(self.lab, self.seq))
        pkt=self.prepare()
        self.assertTrue(self.begin())
        x=self.lab.offer(self.aid,pkt['slot'],pkt['snapshot'],'entry',4)
        self.lab.accept(x,'owner','approved')
        self.assertEqual(affected(self.lab,self.lab.events()[-1]['seq']),['use-both'])

    def test_prior_revision_does_not_wake_successors(self):
        self.lab.revise('S1','pi',1,'changed','v2','rule2')
        self.assertEqual(affected(self.lab, self.seq), [])

    def test_same_accepted_input_two_different_keys(self):
        a = self.prepare()
        b = self.access.prepare(self.lab, 'inspect', 'try2', 2)
        self.assertEqual(a['files'],b['files'])
        self.assertNotEqual(digest(a),digest(b))

    def test_failed_permission_check_never_commits_claim(self):
        before = self.lab.events()
        self.access.policy['role'] = []
        with self.assertRaisesRegex(Conflict, 'tool'):self.prepare()
        self.assertEqual(self.lab.events(),before)
        self.assertEqual(self.lab.task('count')['generation'],0)
        self.assertEqual(self.lab.task('count')['state'],'ready')

    def test_local_compiler_cannot_substitute_work(self):
        p = self.host.probe()
        actor = Worker(p.account,p.project,p.engine,p.capabilities)
        def invalid(packet):
            return dict(self.access.compile(packet,2),task='inspect')
        with self.assertRaisesRegex(Conflict,'compiler changed'):
            self.lab.claim('count',self.aid,actor,2,compile_for=invalid)
        self.assertEqual(self.lab.task('count')['generation'],0)

    def test_new_policy_revision_requires_fresh_packet(self):
        self.prepare()
        self.access.policy['policy_rev']='p2'
        with self.assertRaisesRegex(Conflict, 'changed'):self.begin()
        self.assertEqual(self.phase(),'prepared')
        self.assertEqual(self.host.calls,0)

    def test_runtime_added_intrinsic_tool(self):
        self.prepare()
        self.host.profile=replace(self.host.profile,effective_tools=frozenset({'read_rows','write'}))
        with self.assertRaisesRegex(Conflict, 'capabilities'):self.begin()
        self.assertFalse(self.host.inbox)

    def test_revoke_after_ack_blocks_read(self):
        self.prepare()
        self.assertTrue(self.begin())
        ref = next(iter(self.access.catalog))
        self.access.catalog[ref]=replace(self.access.catalog[ref],readers=frozenset())
        with self.assertRaisesRegex(Conflict, 'source unavailable'):
            self.access.recheck(self.lab,self.aid,4)

    def test_unbound_direct_receipt_rejected(self):
        self.prepare()
        with self.assertRaisesRegex(Conflict, 'packet digest'):
            self.lab.delivery(self.aid,'uncertain',3)
        self.assertEqual(self.phase(),'prepared')

    def test_receipt_must_match_every_field(self):
        pkt=self.prepare()
        self.host.lose_reply=True
        self.assertFalse(self.begin())
        for change in [dict(kind='messages-consumed'),dict(attempt='other'),dict(generation=2),
                       dict(account='other'),dict(engine='other'),dict(packet_hash='stale')]:
            with self.subTest(change=change):
                with self.assertRaisesRegex(Conflict,'matching receipt'):
                    acknowledge(self.lab,self.aid,dict(receipt_for(pkt),**change),4)
        self.assertEqual(self.phase(),'uncertain')
        self.assertTrue(acknowledge(self.lab,self.aid,self.host.reconcile(self.aid),4))

    def test_missing_reply_cannot_retry_or_reassign(self):
        self.prepare()
        self.host.lose_reply=True
        self.assertFalse(self.begin())
        self.assertFalse(acknowledge(self.lab,self.aid,None,4))
        with self.assertRaisesRegex(Conflict,'dispatch phase'):self.begin()
        with self.assertRaisesRegex(Conflict,'reconcile delivery'):
            self.access.prepare(self.lab,'count','next',9)
        self.assertEqual(self.host.calls,1)

    def test_client_failure_preserves_uncertainty(self):
        class NoReply(InMemoryEndpoint):
            def dispatch(self, packet):
                super().dispatch(packet)
                raise TimeoutError('reply lost')
        self.prepare()
        self.host=NoReply(self.access.profile)
        with self.assertRaises(TimeoutError):self.begin()
        self.assertEqual(self.phase(),'uncertain')
        self.assertTrue(acknowledge(self.lab, self.aid, self.host.reconcile(self.aid),4))
        self.assertEqual(self.host.calls,1)

    def test_duplicate_ack_is_harmless(self):
        self.prepare()
        self.assertTrue(self.begin())
        before=self.lab.events()
        self.assertFalse(acknowledge(self.lab, self.aid, self.host.reconcile(self.aid),4))
        self.assertEqual(self.lab.events(),before)

    def test_lease_expired_blocks_actor_read(self):
        self.prepare()
        self.assertTrue(self.begin())
        with self.assertRaisesRegex(Conflict,'inactive'):
            self.access.recheck(self.lab,self.aid,8)

    def test_old_receipt_cannot_acknowledge_successor(self):
        self.prepare()
        self.assertTrue(self.begin())
        self.access.prepare(self.lab,'count','next',8)
        with self.assertRaisesRegex(Conflict,'receipt'):
            acknowledge(self.lab,'next',self.host.reconcile(self.aid),9)
        self.assertEqual(self.lab._attempt('next')[0]['delivery'],'prepared')

    def test_late_receipt_after_change_never_reactivates_old_version(self):
        self.prepare()
        self.host.lose_reply=True
        self.assertFalse(self.begin())
        self.lab.revise('S1','pi',1,'changed','v2','rule2')
        with self.assertRaisesRegex(Conflict,'retired'):
            acknowledge(self.lab,self.aid,self.host.reconcile(self.aid),4)
        self.assertEqual(self.lab.task('count')['state'],'retired')


if __name__ == '__main__':
    unittest.main()

