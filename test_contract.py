"""Controlled-output unit tests, not GenVM execution or live-model accuracy tests."""
import copy
import importlib.util
import itertools
import json
from pathlib import Path
import random
import sys
import types
import unittest

ROOT = Path(__file__).parent

class UserError(Exception):
    pass

class Return:
    def __init__(self, calldata):
        self.calldata = calldata

def load(name):
    runtime = types.SimpleNamespace(output=None, second=None, mutate=None, phase=0, prompts=[])
    fake = types.ModuleType('genlayer')
    fake.contract = types.SimpleNamespace(Contract=object)
    fake.storage = types.SimpleNamespace(TreeMap=dict)
    fake.public = types.SimpleNamespace(write=lambda x:x, view=lambda x:x)
    fake.message = types.SimpleNamespace(sender_address='0x'+'1'*40)
    def prompt(p, response_format):
        if response_format != 'json':
            raise AssertionError('JSON required')
        runtime.prompts.append(p)
        out = runtime.second if runtime.phase == 1 and runtime.second is not None else runtime.output
        if isinstance(out, Exception):
            raise out
        return copy.deepcopy(out)
    def run(leader, validator):
        runtime.phase = 0
        result = leader()
        if runtime.mutate:
            result = runtime.mutate(copy.deepcopy(result))
        runtime.phase = 1
        if not validator(Return(result)):
            raise AssertionError('Full receipt rejected')
        return result
    fake.nondet = types.SimpleNamespace(exec_prompt=prompt)
    fake.vm = types.SimpleNamespace(UserError=UserError, Return=Return, run_nondet_default=run)
    ty = types.ModuleType('genlayer.types')
    ty.u64, ty.__all__ = int, ['u64']
    old = {k:sys.modules.get(k) for k in ['genlayer','genlayer.types']}
    sys.modules.update({'genlayer':fake,'genlayer.types':ty})
    try:
        spec = importlib.util.spec_from_file_location(name, ROOT/(name+'.py'))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        for key, value in old.items():
            if value is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = value
    contract = getattr(module,name)()
    contract.cases, contract.attempts = {}, {}
    return module, contract, runtime, fake

class Common:
    def setUp(self):
        self.m,self.c,self.r,self.f=load(self.NAME)
        self.items=[{'name':'A','text':'Complete test output A'}, {'name':'B','text':'Complete test output B'}]
        if self.REMEDY:
            for item in self.items:
                item['cost']=1
        self.r.output=self.model([['FULFILLS','DOES_NOT'],['DOES_NOT','FULFILLS']])

    def model(self, matrix, whole='COMPLETE', labels=None):
        result={'matrix':matrix,'whole_set':whole}
        if self.REMEDY:
            n=len(matrix[0])
            result['pairs']=labels if labels is not None else ['COMPATIBLE']*(n*(n-1)//2)
        return result

    def open(self, req=None, items=None):
        return self.c.open_case('Technical build acceptance',json.dumps(['Build passes','Report exists'] if req is None else req),json.dumps(self.items if items is None else items))

    def assess(self, cid=0):
        return self.c.assess(cid,self.c.get_case(cid)['case_hash'])

    def test_complete_and_consume_once(self):
        self.open(); receipt=self.assess()
        case=self.c.get_case(0)
        plan=receipt['plan']['co_winners'][0] if self.REMEDY else receipt['plan']['assignment']
        self.c.accept_plan(0,case['receipt_hash'],json.dumps(plan))
        self.assertTrue(self.c.get_case(0)['consumed'])
        self.assertEqual(self.c.get_accepted_plan(0)['plan'],plan)
        with self.assertRaises(UserError): self.c.accept_plan(0,case['receipt_hash'],json.dumps(plan))

    def test_no_overwrite_final_receipt(self):
        self.open(); self.assess()
        with self.assertRaises(UserError): self.assess()

    def test_exact_owner_required(self):
        self.open(); self.f.message.sender_address='0x'+'2'*40
        with self.assertRaises(UserError): self.assess()
        with self.assertRaises(UserError): self.c.cancel(0)

    def test_hash_guard(self):
        self.open()
        with self.assertRaises(UserError): self.c.assess(0,'0'*64)

    def test_invalid_identifiers(self):
        self.open()
        for value in [-1,True,1,0.0,'0']:
            with self.subTest(value=value), self.assertRaises(UserError): self.c.get_case(value)

    def test_cancel_blocks_assessment(self):
        self.open(); self.c.cancel(0)
        with self.assertRaises(UserError): self.assess()
        with self.assertRaises(UserError): self.c.get_accepted_plan(0)

    def test_cancel_after_accept_rejected(self):
        self.open(); receipt=self.assess(); case=self.c.get_case(0)
        plan=receipt['plan']['co_winners'][0] if self.REMEDY else receipt['plan']['assignment']
        self.c.accept_plan(0,case['receipt_hash'],json.dumps(plan))
        with self.assertRaises(UserError): self.c.cancel(0)

    def test_unknown_missing_proof_fails_closed(self):
        self.open(); self.r.output=self.model([['UNCERTAIN','DOES_NOT'],['DOES_NOT','FULFILLS']])
        self.assertEqual(self.assess()['decision'],'UNRESOLVED')
        self.assertEqual(self.c.get_case(0)['status'],'RETRYABLE')

    def test_full_collection_guard(self):
        self.open(); self.r.output['whole_set']='UNCERTAIN'
        self.assertIsNone(self.assess()['plan'])

    def test_three_failures_are_final_and_archived(self):
        self.open(); self.r.output=TimeoutError()
        for attempt in range(1,4):
            self.assess()
            self.assertEqual(self.c.get_attempt(0,attempt)['attempt'],attempt)
        self.assertEqual(self.c.get_case(0)['status'],'UNRESOLVED_FINAL')
        with self.assertRaises(UserError): self.assess()

    def test_temporary_failure_can_recover(self):
        self.open(); good=self.r.output; self.r.output=None
        self.assess(); self.r.output=good
        self.assertEqual(self.assess()['decision'],'COVERED')

    def test_negative_evidence_is_final_gap(self):
        self.open(); self.r.output=self.model([['DOES_NOT']*2]*2)
        self.assertEqual(self.assess()['decision'],'GAP')
        with self.assertRaises(UserError): self.assess()

    def test_malformed_and_extra_schema_rejected(self):
        self.open()
        for bad in [{'matrix':[],'whole_set':'COMPLETE'}, {'matrix':[[True]],'whole_set':'COMPLETE'},dict(self.r.output,extra='fake')]:
            with self.subTest(bad=bad):
                self.r.output=bad
                self.assertEqual(self.m.receipt(self.c.get_case(0)['locked'],1,self.REMEDY)['decision'],'UNRESOLVED')

    def test_validator_independently_reads_all_input(self):
        self.open(); self.assess()
        self.assertEqual(len(self.r.prompts),2)
        self.assertEqual(self.r.prompts[0],self.r.prompts[1])
        for item in self.items: self.assertIn(item['text'],self.r.prompts[1])

    def test_independent_disagreement_leaves_state_unchanged(self):
        self.open(); before=copy.deepcopy(self.c.cases)
        self.r.second=self.model([['DOES_NOT']*2]*2)
        with self.assertRaises(AssertionError): self.assess()
        self.assertEqual(self.c.cases,before)

    def test_every_receipt_field_is_bound(self):
        self.open()
        candidate=self.m.receipt(self.c.get_case(0)['locked'],1,self.REMEDY)
        for field in candidate:
            with self.subTest(field=field):
                def mutate(v, field=field):
                    v[field]='tampered'
                    return v
                self.r.mutate=mutate
                with self.assertRaises(AssertionError): self.assess()
                self.assertEqual(self.c.get_case(0)['attempts'],0)

    def test_nested_plan_tamper_rejected(self):
        self.open()
        def mutate(v):
            v['plan']['complete']=False
            return v
        self.r.mutate=mutate
        with self.assertRaises(AssertionError): self.assess()

    def test_model_cell_tamper_rejected(self):
        self.open()
        def mutate(v):
            v['model']['matrix'][0][0]='DOES_NOT'
            return v
        self.r.mutate=mutate
        with self.assertRaises(AssertionError): self.assess()

    def test_no_boolean_plan_alias(self):
        self.open(); self.assess(); case=self.c.get_case(0)
        with self.assertRaises(UserError): self.c.accept_plan(0,case['receipt_hash'],'[false,true]')

    def test_stale_receipt_hash(self):
        self.open(); self.assess()
        with self.assertRaises(UserError): self.c.accept_plan(0,'f'*64,'[0,1]')

    def test_case_hash_is_id_bound(self):
        self.open(); self.open()
        self.assertNotEqual(self.c.get_case(0)['case_hash'],self.c.get_case(1)['case_hash'])

    def test_duplicates_and_bounds_rejected_before_state(self):
        for req in [[],['x']*2,['x']*9,['x'*601],['\ud800']]:
            with self.subTest(req=repr(req)),self.assertRaises(UserError):
                self.c.open_case('purpose',json.dumps(req),json.dumps(self.items))
        for items in [[],self.items*2,[dict(self.items[0],text='x'*1001)]]:
            with self.subTest(items=items),self.assertRaises(UserError): self.open(items=items)
        self.assertEqual(self.c.count,0)

    def test_maximum_unicode_sources_fully_inspected(self):
        items=[{'name':chr(0x1F620+i)*80,'text':chr(0x1F600+i)*995+'END-'+str(i)} for i in range(8)]
        if self.REMEDY:
            for item in items: item['cost']=1
        req=[chr(0x1F610+i)*600 for i in range(8)]
        self.open(req,items)
        self.r.output=self.model([['FULFILLS']*8]*8)
        result=self.assess()
        self.assertFalse(result['truncated'])
        self.assertLess(result['inspected_bytes'],self.m.MAX_PROMPT_BYTES)
        for prompt in self.r.prompts:
            for item in items: self.assertIn(item['text'],prompt)
            for criterion in req: self.assertIn(criterion,prompt)

class ScopeTests(Common,unittest.TestCase):
    NAME,REMEDY='ScopeCover',False

    def test_one_artifact_cannot_be_reused(self):
        self.r.output=self.model([['FULFILLS','DOES_NOT']]*2)
        self.open(); self.assertEqual(self.assess()['decision'],'GAP')

    def test_augmenting_choice_required(self):
        result=self.m.solve(self.model([['FULFILLS','FULFILLS'],['FULFILLS','DOES_NOT']]),self.items)
        self.assertEqual(result['assignment'],[1,0])

    def test_exhaustive_3_by_3_against_permutation_reference(self):
        for mask in range(512):
            matrix=[['FULFILLS' if mask & (1<<(r*3+c)) else 'DOES_NOT' for c in range(3)] for r in range(3)]
            reference=[list(p) for p in itertools.permutations(range(3)) if all(matrix[r][p[r]]=='FULFILLS' for r in range(3))]
            actual=self.m.solve(self.model(matrix),[{}]*3)
            self.assertEqual(actual['assignment'],min(reference) if reference else [])
            self.assertEqual(actual['complete'],bool(reference))

if __name__=='__main__':
    unittest.main()
