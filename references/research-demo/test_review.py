"""The reviewer works from the handed-off references, not a shared summary."""
import unittest
from demo import rehearse
from lab_core import Conflict,digest
from review import validate,recompute

class Review(unittest.TestCase):
    def setUp(self):
        self.trace=rehearse()
        self.p=self.trace['review_packet']
        self.lib=self.trace['evidence']
        self.objects=self.trace['objects']
        self.m=self.p['files'][1]
        self.item=self.lib[self.m['ref']]
        self.man=self.item['manifest']
        self.data=self.objects[self.man['value']]
    def recalc(self):
        return recompute(self.p,self.lib,self.objects)
    def index_modified_copy(self):
        # Assume a changed but internally consistent file was admitted by an earlier check.
        self.man['value']=digest(self.data)
        self.objects[self.man['value']]=self.data
        self.m['ref']=digest([self.item['attempt'],self.man])
        self.lib[self.m['ref']]=self.item
    def test_full_review(self):
        self.assertEqual(validate(self.trace),{'J6':2,'J7':3})
    def test_reordering_preserves_result(self):
        self.data.reverse()
        self.index_modified_copy()
        self.assertEqual(self.recalc(),{'J6':2,'J7':3})
    def test_similar_but_wrong_population(self):
        self.data[-1]['key']='different'
        self.index_modified_copy()
        with self.assertRaisesRegex(Conflict,'cohort'):self.recalc()
    def test_duplicate_or_missing_key(self):
        original=list(self.data)
        for modified in (original+[original[-1]],original[:-1]):
            with self.subTest(n=len(modified)):
                self.data=modified
                self.index_modified_copy()
                with self.assertRaisesRegex(Conflict,'cohort'):self.recalc()
    def test_missing_route(self):
        self.p['files'].pop()
        with self.assertRaisesRegex(Conflict,'incomplete'):self.recalc()
    def test_changed_file(self):
        self.data[0]['hit']=0
        with self.assertRaisesRegex(Conflict,'object digest'):self.recalc()
    def test_old_revision(self):
        self.item['rev']=1
        with self.assertRaisesRegex(Conflict,'scope'):self.recalc()
    def test_wrong_split(self):
        self.man['inputs']=[]
        self.index_modified_copy()
        with self.assertRaisesRegex(Conflict,'dependency'):self.recalc()
    def test_disputed_total(self):
        self.trace['toy_hits']={'J6':4,'J7':3}
        with self.assertRaisesRegex(Conflict,'reported counts'):validate(self.trace)
    def test_report_from_another_project(self):
        self.lib[self.trace['review_ref']]['project']='other'
        with self.assertRaisesRegex(Conflict,'review scope'):validate(self.trace)
    def test_decision_for_previous_revision(self):
        self.trace['decision']['rev']=1
        with self.assertRaisesRegex(Conflict,'decision scope'):validate(self.trace)
    def test_missing_report_even_if_inputs_survive(self):
        report=self.lib[self.trace['review_ref']]['manifest']['value']
        del self.objects[report]
        with self.assertRaisesRegex(Conflict,'report object'):validate(self.trace)

if __name__=='__main__':unittest.main()

