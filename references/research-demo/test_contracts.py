"""Policy examples. No external files, network, accounts or models are used."""
from dataclasses import replace
import unittest
from contracts import Profile,Source,Grant,context,check_claim,search_progress,check_build
from lab_core import Conflict,wire
from demo import rehearse

class Scope(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.task=rehearse()['review_packet']
    def setUp(self):
        self.backend=Profile('independent','lab','local','1',frozenset({'read','recompute'}),
                             frozenset({'read','compare'}),'on_site')
        self.data={item['ref']:Source(item['ref'],'lab','split-v2',item['slot'],frozenset({'independent'}),
                              frozenset({'on_site'}))for item in self.task['files']}
        self.ref=next(iter(self.data))
        self.rules={'account':'independent','project':'lab','destinations':['on_site','provider'],
                     'policy_rev':'v5','role_rev':'auditor/1','prompt_rev':'brief/2','skill_rev':'review/4',
                     'slots':['split-manifest','predictions-M','predictions-B','note'],
                     'max_bytes':4096,'needed':['read','compare'],'blind_review':True}
        for k in ('site','project_tools','role','task_tools','granted'):
            self.rules[k]=['read','compare']
        self.data['n1']=Source('n1','lab','split-v2','note',frozenset({'independent'}),frozenset({'on_site'}))
    def build(self,**kwargs):
        return context(self.task,self.backend,self.data,self.rules,10,**kwargs)
    def test_direct_review(self):
        packet,_=self.build(notes=['n1'])
        self.assertEqual(len(packet['files']),3)
        self.assertEqual(packet['notes'],[])
        self.assertEqual(packet['tools'],['compare','read'])
    def test_builtin_tools_count(self):
        self.backend=replace(self.backend,effective_tools=self.backend.effective_tools|{'shell'})
        with self.assertRaisesRegex(Conflict,'effective tool'):self.build()
    def test_stricter_role_wins(self):
        self.rules['role']=['read']
        with self.assertRaises(Conflict):self.build()
    def test_missing_inventory(self):
        self.backend=replace(self.backend,inventory_complete=False)
        with self.assertRaises(Conflict):self.build()
    def test_remote_model_requires_source_clearance(self):
        self.backend=replace(self.backend,destination='provider')
        with self.assertRaises(Conflict):self.build()
    def test_scope_and_identity(self):
        for mismatch in (dict(account='guest'),dict(project='other'),dict(engine='changed')):
            with self.subTest(mismatch=mismatch):
                b=replace(self.backend,**mismatch)
                with self.assertRaises(Conflict):context(self.task,b,self.data,self.rules,10)
    def test_explicit_cross_project_access(self):
        self.data[self.ref]=replace(self.data[self.ref],project='another')
        grant=Grant(self.ref,'lab','independent','on_site',11)
        for option in ([],[replace(grant,withdrawn=True)],[replace(grant,expires=10)],
                       [replace(grant,ref='n1')],[replace(grant,destination='provider')]):
            with self.assertRaises(Conflict):self.build(grants=option)
        p,_=self.build(grants=[grant])
        self.assertEqual(p['files'][0]['ref'],self.ref)
    def test_old_or_unaccepted_data(self):
        orig=self.data[self.ref]
        for state in (dict(snapshot='split-v1'),dict(approved=False),dict(slot='summary')):
            self.data[self.ref]=replace(orig,**state)
            with self.assertRaises(Conflict):self.build()
    def test_required_fields_never_truncated(self):
        self.rules['blind_review']=False
        pkt,_=self.build()
        self.rules['max_bytes']=len(wire(pkt).encode('utf-8'))
        self.assertEqual(self.build(notes=['n1'])[0],pkt)
        self.rules['max_bytes']-=1
        with self.assertRaisesRegex(Conflict,'truncated'):self.build()
    def test_optional_memory_and_cache_invalidation(self):
        self.rules['blind_review']=False
        self.data['n2']=replace(self.data['n1'],ref='n2',snapshot='old')
        p,k=self.build(notes=['n1','n2','n1'])
        self.assertEqual(p['notes'],['n1'])
        self.rules['skill_rev']='review/5'
        self.assertNotEqual(k,self.build(notes=['n1'])[1])

class Provenance(unittest.TestCase):
    def setUp(self):
        self.src=dict(snapshot='v2',manifest='table-2',row='k1',group='A',method='new',
                      metric='accuracy',split='by-person',population='set-test')
        self.claim=dict(**self.src,anchor='p.5 / Table 2',manuscript='ms.3',unit='%',places=0,display='84%')
        self.table=[dict(**self.src,unit='fraction',value='0.843')]
    def check(self):
        return check_claim(self.claim,self.table,manuscript='ms.3',snapshot='v2',manifest='table-2')
    def test_rounding(self):
        self.assertEqual(self.check()['status'],'cell_matches')
        self.table[0]['value']='0.845'
        with self.assertRaises(Conflict):self.check()
    def test_same_value_in_wrong_group(self):
        self.table.append(dict(self.table[0],row='k2',group='B'))
        self.table[0]['value']='0.630'
        with self.assertRaisesRegex(Conflict,'display'):self.check()
    def test_duplicate_row(self):
        self.table*=2
        with self.assertRaisesRegex(Conflict,'ambiguous'):self.check()
    def test_revision_and_denominator(self):
        for key,value in [('population','other'),('snapshot','v1'),('manifest','table-1'),('manuscript','ms.2')]:
            prior=self.claim[key];self.claim[key]=value
            with self.assertRaises(Conflict):self.check()
            self.claim[key]=prior
    def test_wrong_unit(self):
        self.table[0]['unit']='percent'
        with self.assertRaises(Conflict):self.check()
    def test_failed_build_stale_pdf(self):
        r=dict(success=False,has_pdf=True,pdf='paper.pdf',build_id='b2')
        f=dict(source='ms2',build_id='b1',file='paper.pdf',manifest='m2')
        with self.assertRaisesRegex(Conflict,'failed'):check_build(r,'ms2',f)
        r['success']=True
        with self.assertRaisesRegex(Conflict,'wrong'):check_build(r,'ms2',f)
        f['build_id']='b2'
        self.assertEqual(check_build(r,'ms2',f),'m2')
    def test_source_failure_not_empty_search(self):
        progress=search_progress({'A':1,'B':1},{'A':dict(start=1,through=3,ids=['paper','paper'],complete=True),
                                                  'B':dict(start=1,through=3,ids=[],complete=False)})
        self.assertEqual(progress['cursors'],{'A':3,'B':1})
        self.assertFalse(progress['fully_checked'])
        self.assertEqual(len(progress['candidates']),1)
    def test_empty_but_complete_search(self):
        progress=search_progress({'A':1},{'A':dict(start=1,through=2,ids=[],complete=True)})
        self.assertEqual(progress['cursors'],{'A':2})
        self.assertTrue(progress['fully_checked'])
    def test_late_window_cannot_move_cursor(self):
        progress=search_progress({'A':4},{'A':dict(start=1,through=3,ids=[],complete=True)})
        self.assertEqual(progress['cursors'],{'A':4})
        self.assertFalse(progress['fully_checked'])

if __name__=='__main__':unittest.main()

