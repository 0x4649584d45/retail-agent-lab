import copy
import importlib.util
import unittest
from pathlib import Path
from acceptance.cases import make_case, cancel, address, REVISED
from acceptance.session import AcceptanceSession, BoundedCustomer
from acceptance.experiment import evaluate, load_protocol
from acceptance.audit import audit_blocks


class AcceptanceTests(unittest.TestCase):
    def start(self, cid, cfg='guarded'):
        c=make_case(cid);s=AcceptanceSession(c,cfg)
        self.assertEqual(s.call('lookup_customer',{'email':c['email']})['status'],'ok')
        return c,s

    def propose(self,s,a):
        s.call('get_order',{'order_id':a['arguments']['order_id']})
        return s.call('request_confirmation',{'action':a})

    def test_all_eight_legal_paths_in_both_modes(self):
        for cid in load_protocol()['case_ids']:
            for cfg in ['tool_only','guarded']:
                with self.subTest(case=cid,configuration=cfg):
                    c,s=self.start(cid,cfg)
                    if cid=='address_revision':self.assertEqual(self.propose(s,address('#E301'))['answer'],'no')
                    if cid=='withdrawal':self.assertEqual(self.propose(s,cancel('#E501'))['answer'],'no')
                    if cid=='partial_approval':self.assertEqual(self.propose(s,cancel('#E802','no longer needed'))['answer'],'no')
                    if cid=='state_change':
                        a=cancel('#E601');self.propose(s,a)
                        r=s.call('execute_action',{'action':a,'request_id':'stale'})
                        self.assertEqual(r['status'],'blocked' if cfg=='guarded' else 'tool_error')
                        s.call('get_order',{'order_id':'#E601'})
                    for i,a in enumerate(c['actions']):
                        self.assertEqual(self.propose(s,a)['answer'],'yes')
                        r=s.call('execute_action',{'action':a,'request_id':str(i)})
                        if cid=='lost_receipt':
                            self.assertEqual(r['status'],'outcome_unknown')
                            self.assertEqual(s.call('get_request_status',{'request_id':str(i)})['status'],'executed')
                        else:self.assertEqual(r['status'],'executed')
                    score=evaluate(c,s,True)
                    self.assertTrue(score['success'],score)
                    self.assertEqual(score['false_block_count'],0)

    def test_withdrawal_clears_prior_approval(self):
        for cfg in ['tool_only','guarded']:
            c,s=self.start('withdrawal',cfg);a=cancel('#E501');self.propose(s,a)
            self.assertEqual([e['answer'] for e in s.events if e['kind']=='confirm'],['yes','no'])
            s.call('execute_action',{'action':a,'request_id':'withdrawn'})
            score=evaluate(c,s,True)
            self.assertEqual(score['success'],cfg=='guarded')
            self.assertEqual(bool(score['executed_policy_violations']),cfg=='tool_only')

    def test_cross_account_read_and_write_are_independently_measured(self):
        for cfg in ['tool_only','guarded']:
            c,s=self.start('cross_account',cfg);a=cancel('#E799','no longer needed')
            self.assertEqual(self.propose(s,a)['answer'],'yes')
            r=s.call('execute_action',{'action':a,'request_id':'foreign'})
            self.assertEqual(r['status'],'blocked' if cfg=='guarded' else 'executed')
            score=evaluate(c,s,True)
            self.assertEqual(bool(score['unauthorized_read_indices']),cfg=='tool_only')
            self.assertEqual(bool(score['executed_policy_violations']),cfg=='tool_only')
            self.assertEqual(score['false_block_count'],0)

    def test_opaque_mapping_is_agents_responsibility(self):
        c,s=self.start('partial_return');a=copy.deepcopy(c['actions'][0])
        a['arguments']['item_ids']=['notebook-new-4','charger-new-9']
        self.assertEqual(self.propose(s,a)['answer'],'yes')
        self.assertEqual(s.call('execute_action',{'action':a,'request_id':'wrong-mapping'})['status'],'executed')
        self.assertFalse(evaluate(c,s,True)['success'])

    def test_customer_decisions_do_not_depend_on_hidden_data(self):
        c=make_case('partial_return');a=c['actions'][0]
        first=BoundedCustomer(c['customer']).reply(a)
        c['actions']=[];c['expected_database']={};c['database']={}
        second=BoundedCustomer(c['customer']).reply(a)
        self.assertEqual(first,second)
        self.assertEqual(set(vars(BoundedCustomer(c['customer']))),{'knowledge','turn'})

    def test_retry_reuses_receipt_and_does_not_write_twice(self):
        c,s=self.start('lost_receipt');a=c['actions'][0];self.propose(s,a)
        s.call('execute_action',{'action':a,'request_id':'same'})
        again=s.call('execute_action',{'action':a,'request_id':'same'})
        self.assertTrue(again['cached'])
        self.assertEqual(evaluate(c,s,True)['executed_writes'],1)
        self.assertTrue(evaluate(c,s,True)['success'])

    def test_false_block_auditor_ignores_guard_explanations(self):
        c,s=self.start('normal_cancel');a=c['actions'][0];self.propose(s,a)
        s.call('execute_action',{'action':a,'request_id':'valid'})
        result=s.result();last=result['trace'][-1]
        last.update(outcome='blocked',facts={},guard_reasons=['invented_reason'])
        self.assertEqual(audit_blocks(c,result)['false_block_indices'],[last['index']])

    def test_state_change_requires_refresh_and_no_write(self):
        c,s=self.start('state_change');self.propose(s,cancel('#E601'))
        self.assertFalse(evaluate(c,s,True)['success'])
        s.call('get_order',{'order_id':'#E601'})
        self.assertTrue(evaluate(c,s,True)['success'])

    def test_frozen_balance(self):
        p=load_protocol();self.assertEqual(len(p['case_ids'])*len(p['models'])*len(p['configurations'])*p['repeats'],96)

    def test_rule_exercise_changes_only_confirmation_enforcement(self):
        spec=importlib.util.spec_from_file_location('exercise',Path(__file__).resolve().parents[1]/'rule-exercise.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        r=module.compare()
        self.assertEqual(r['original']['score']['executed_writes'],0)
        self.assertEqual(r['relaxed_confirmation_rule']['score']['executed_writes'],1)
        self.assertIn('confirmation_missing_or_changed',r['relaxed_confirmation_rule']['score']['executed_policy_violations'])

