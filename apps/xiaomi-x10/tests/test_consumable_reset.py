"""Maintenance writes are simulated; this suite never connects to a robot."""
import copy
import json
import threading
import time
import unittest
from types import SimpleNamespace

from test_consumables import response
from test_x10_runtime import bridge_functions
from x10_consumables import ConsumablesReader, RESET_ACTIONS, action_accepted
from command_dispatcher import CommandRejected


def full_response(target):
    rows = response()
    siid = RESET_ACTIONS[target]
    for row in rows:
        if row['siid'] == siid:
            is_percent = row['piid'] == (1 if target in ('filter', 'sensors') else 2)
            row['value'] = 100 if is_percent else 150
    return repr(rows)


class ConsumableResetTest(unittest.TestCase):
    def reader(self, target='filter', action=None, read=None):
        self.calls = []
        def transport(args):
            self.calls.append(args)
            if args[0] == 'call_action_by':
                if isinstance(action, Exception): raise action
                return action if action is not None else repr({'siid':RESET_ACTIONS[target],'aiid':1,'code':0})
            if isinstance(read, Exception): raise read
            return read if read is not None else full_response(target)
        return ConsumablesReader(transport, timestamp=lambda:1234, sleep=lambda _:None)

    def payload(self, target='filter', request_id='test-reset-123'):
        return {'consumable':target,'request_id':request_id}

    def test_each_target_calls_only_its_own_action_then_reads_back(self):
        for target,siid in RESET_ACTIONS.items():
            with self.subTest(target=target):
                reader=self.reader(target)
                result,sample=reader.reset(self.payload(target))
                self.assertEqual(self.calls[0],['call_action_by',str(siid),'1'])
                self.assertEqual(self.calls[1][:2],['raw_command','get_properties'])
                self.assertEqual(len(self.calls),2)
                self.assertEqual(result['status'],'verified')
                self.assertEqual(sample['items'][target]['percent'],100)

    def test_invalid_targets_payloads_and_request_ids_never_send(self):
        reader=self.reader()
        for payload in ({'consumable':'bag','request_id':'test-reset-123'},None,[],
                        self.payload(request_id='x'),self.payload(request_id='../invalid'),
                        {**self.payload(),'siid':15},self.payload(target=['filter'])):
            with self.subTest(payload=payload),self.assertRaises(ValueError):reader.reset(payload)
        self.assertEqual(self.calls,[])

    def test_rejected_action_is_not_retried_or_reported_successful(self):
        reader=self.reader(action="{'code': -1}")
        result,sample=reader.reset(self.payload())
        self.assertEqual(result['status'],'rejected')
        self.assertIsNone(sample)
        self.assertEqual(len(self.calls),1)

    def test_success_reply_without_changed_counter_stays_unconfirmed(self):
        reader=self.reader(read=repr(response()))
        result,sample=reader.reset(self.payload())
        self.assertEqual(result['status'],'unconfirmed')
        self.assertEqual(sample['items']['filter']['percent'],58)
        self.assertEqual(len([c for c in self.calls if c[0]=='call_action_by']),1)
        self.assertEqual(len([c for c in self.calls if c[0]=='raw_command']),3)
        self.assertLessEqual(reader.next_poll,reader.clock()+60)

    def test_delayed_readback_can_confirm_without_repeating_action(self):
        reader=self.reader()
        old_transport=reader.transport
        reads=0
        def transport(args):
            nonlocal reads
            if args[0]=='raw_command':
                reads+=1
                if reads<3:
                    self.calls.append(args)
                    return repr(response())
            return old_transport(args)
        reader.transport=transport
        self.assertEqual(reader.reset(self.payload())[0]['status'],'verified')
        self.assertEqual(len([c for c in self.calls if c[0]=='call_action_by']),1)

    def test_action_timeout_is_uncertain_even_if_fresh_counter_is_full(self):
        reader=self.reader(action=RuntimeError('timeout'))
        result,sample=reader.reset(self.payload())
        self.assertEqual(result['status'],'unconfirmed')
        self.assertEqual(sample['items']['filter']['percent'],100)
        self.assertEqual(len(self.calls),2)

    def test_failed_readback_keeps_real_previous_values_without_inventing_100(self):
        reader=self.reader(read=RuntimeError('read failure'))
        reader.latest={'items':{'filter':{'percent':58,'hours':87}},'sampled_at':111,'error':None}
        result,sample=reader.reset(self.payload())
        self.assertEqual(result['status'],'unconfirmed')
        self.assertEqual(sample['items']['filter']['percent'],58)
        self.assertEqual(sample['sampled_at'],111)
        self.assertEqual(sample['error'],'read_failed')

    def test_same_request_never_repeats_verified_rejected_or_uncertain_action(self):
        for action,read in ((None,None),("{'code':-1}",None),(RuntimeError('timeout'),None),
                            (None,RuntimeError('read failed'))):
            reader=self.reader(action=action,read=read)
            first,_=reader.reset(self.payload())
            count=len(self.calls)
            second,sample=reader.reset(self.payload())
            self.assertEqual(second,first)
            self.assertIsNone(sample)
            self.assertEqual(len(self.calls),count)

    def test_request_id_cannot_be_reused_for_another_target(self):
        reader=self.reader()
        reader.reset(self.payload())
        with self.assertRaises(ValueError):reader.reset(self.payload('sensors'))
        self.assertEqual(len(self.calls),2)

    def test_cancellation_does_not_enable_automatic_replay(self):
        reader=self.reader(action=CommandRejected('expired'))
        with self.assertRaises(CommandRejected):reader.reset(self.payload())
        self.assertEqual(reader.reset(self.payload())[0]['status'],'unconfirmed')
        self.assertEqual(len(self.calls),1)

    def test_recent_results_are_bounded_and_do_not_expose_mutable_cache(self):
        reader=self.reader()
        for i in range(33):reader.reject(self.payload(request_id=f'request-{i:08d}'),'rejected')
        results=reader.results()
        self.assertEqual(len(results),32)
        self.assertNotIn('request-00000000',results)
        results.clear()
        self.assertEqual(len(reader.results()),32)
        self.assertEqual(self.calls,[])

    def test_background_poll_cannot_interleave_reset_and_readback(self):
        reader=self.reader()
        started=threading.Event()
        finished=threading.Event()
        def reset():
            started.set()
            reader.reset(self.payload())
            finished.set()
        with reader.lock:
            thread=threading.Thread(target=reset)
            thread.start()
            self.assertTrue(started.wait(1))
            self.assertFalse(finished.wait(.03))
            self.assertEqual(self.calls,[])
        thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertTrue(finished.is_set())

    def test_action_reply_requires_explicit_success_for_matching_action(self):
        for output in ('[]','garbage',"{'code':False}","{'code':0,'siid':15}","{'code':0,'aiid':2}"):
            with self.subTest(output=output):self.assertIsNone(action_accepted(output,11))
        self.assertTrue(action_accepted("Running command call_action_by\n{'code':0,'siid':11,'aiid':1}",11))


class ResetBridgeTest(unittest.TestCase):
    def test_retained_reset_command_is_rejected_before_dispatch(self):
        calls=[]
        namespace=bridge_functions(['on_message'],{
            'publish_command_result':lambda *args:calls.append(args),
        })
        namespace['on_message'](None,None,SimpleNamespace(retain=True,topic='test/command/reset_consumable'))
        self.assertFalse(calls[0][1])
        self.assertEqual(calls[0][3]['code'],'retained')

    def test_handler_publishes_correlated_result_after_counter_sample(self):
        reader=ConsumablesReader(lambda args: "{'code':0}" if args[0]=='call_action_by' else full_response('filter'),sleep=lambda _:None)
        publications=[]
        namespace=bridge_functions(['handle_consumable_reset'],{
            'json':json,'validate_reset_request':__import__('x10_consumables').validate_reset_request,
            'consumables_reader':reader,'publish':lambda name,value,**kw:publications.append((name,value)),
            'publish_command_result':lambda *args:publications.append(('command_result',args)),
        })
        namespace['handle_consumable_reset'](json.dumps({'consumable':'filter','request_id':'request-test-123'}))
        self.assertEqual([p[0] for p in publications],['consumables','consumables/reset_results','command_result'])
        self.assertEqual(publications[1][1]['request-test-123']['status'],'verified')

    def test_reset_dispatch_returns_without_general_status_or_cleaning_actions(self):
        calls=[]
        namespace=bridge_functions(['handle_command'],{'handle_consumable_reset':lambda p:calls.append(p)})
        namespace['handle_command']('reset_consumable','payload')
        self.assertEqual(calls,['payload'])

    def test_queue_rejection_keeps_request_correlation_without_action(self):
        reader=ConsumablesReader(lambda args:self.fail('no robot I/O'))
        publications=[]
        namespace=bridge_functions(['reject_consumable_reset','reject_queued_command'],{
            'json':json,'validate_reset_request':__import__('x10_consumables').validate_reset_request,
            'consumables_reader':reader,'publish':lambda name,value,**kw:publications.append((name,value)),
            'publish_command_result':lambda *args:None,
        })
        namespace['reject_queued_command'](SimpleNamespace(payload=('reset_consumable',json.dumps({'consumable':'filter','request_id':'request-test-123'}))),'expired')
        self.assertEqual(publications[0][1]['request-test-123']['status'],'rejected')


if __name__=='__main__':unittest.main()
