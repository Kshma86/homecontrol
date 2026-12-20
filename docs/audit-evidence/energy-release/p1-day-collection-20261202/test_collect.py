"""Pure guards; PostgreSQL execution is exercised separately by lab.py."""
import copy
import json
from pathlib import Path
import unittest
import os
import tempfile
from contextlib import ExitStack
from unittest.mock import patch
import collect as c


class Guards(unittest.TestCase):
    def setUp(self):
        self.snapshot=json.loads((Path(__file__).parent/'readonly-preview.json').read_text())

    def test_exact_reviewed_input(self):
        self.assertEqual(c.validate(self.snapshot)['rows_examined'],8587)

    def test_changed_report(self):
        self.snapshot['report']['rows_examined']+=1
        with self.assertRaisesRegex(c.guard.ReleaseError,'reviewed_artifact_changed'):c.validate(self.snapshot)

    def test_rehashed_report_still_rejected(self):
        self.snapshot['report']['rows_examined']+=1
        self.snapshot['artifact_sha256']=c.canonical(self.snapshot['report'])
        with self.assertRaisesRegex(c.guard.ReleaseError,'reviewed_artifact_changed'):c.validate(self.snapshot)

    def test_source_pinned(self):
        self.snapshot['report']['source_id']='ada-1'
        with self.assertRaisesRegex(c.guard.ReleaseError,'day_changed'):c.validate(self.snapshot)

    def test_day_pinned(self):
        self.snapshot['report']['bucket_start']='2026-12-02T00:00:00Z'
        with self.assertRaisesRegex(c.guard.ReleaseError,'day_changed'):c.validate(self.snapshot)

    def test_plan_pinned(self):
        self.snapshot['plan']['plan_sha256']='0'*64
        with self.assertRaisesRegex(c.guard.ReleaseError,'plan_changed'):c.validate(self.snapshot)

    def test_plan_content_pinned(self):
        self.snapshot['plan']['plan']['days']=[]
        with self.assertRaisesRegex(c.guard.ReleaseError,'plan_integrity'):c.validate(self.snapshot)

    def test_root_before_engine_or_state(self):
        with patch.object(c.os,'geteuid',return_value=1000):
            with self.assertRaisesRegex(c.guard.ReleaseError,'root_required'):
                c.apply(object(),accepted=True,expected_plan=c.PLAN)

    def test_acceptance_before_engine_or_state(self):
        with patch.object(c.os,'geteuid',return_value=0):
            with self.assertRaisesRegex(c.guard.ReleaseError,'explicit_reviewed_plan_required'):
                c.apply(object(),accepted=False,expected_plan=c.PLAN)

    def test_wrong_plan_before_engine_or_state(self):
        with patch.object(c.os,'geteuid',return_value=0):
            with self.assertRaisesRegex(c.guard.ReleaseError,'explicit_reviewed_plan_required'):
                c.apply(object(),accepted=True,expected_plan='0'*64)

    def test_sql_nul(self):
        with self.assertRaisesRegex(c.guard.ReleaseError,'invalid_sql_text'):c.literal('a\0b')

    def test_delimiter_collision(self):
        self.assertTrue(c.literal('$hc_text_0$').startswith('$hc_text_1$'))

    def test_snapshot_must_succeed(self):
        self.snapshot['ok']=False
        with self.assertRaisesRegex(c.guard.ReleaseError,'snapshot_failed'):c.validate(self.snapshot)


class ApplyFlow(unittest.TestCase):
    def run_flow(self, failure=None):
        snapshot=json.loads((Path(__file__).parent/'readonly-preview.json').read_text())
        events=[]
        class Fake:
            def runtime(self):return {'backend':'unchanged'}
            def snapshot(self,stored=False):
                events.append('stored_read' if stored else 'fresh_read')
                row=copy.deepcopy(snapshot)
                if failure=='changed_input':row['report']['rows_examined']+=1
                if stored and failure=='readback':raise c.guard.ReleaseError('pinned_day_missing')
                return row
            def sql(self,sql,readonly=True):
                events.append('role_check' if readonly else 'append')
                if readonly:return {'absent':True}
                if failure=='transaction':raise c.guard.ReleaseError('command_failed: docker')
                return dict(document=snapshot['report'],artifact_sha256=c.PIN)
        with tempfile.TemporaryDirectory() as name,ExitStack() as stack:
            path=Path(name)
            stack.enter_context(patch.object(c,'STATE',path))
            stack.enter_context(patch.object(c,'state_lock',side_effect=lambda:os.open(path/'lock',os.O_CREAT|os.O_RDWR,0o600)))
            stack.enter_context(patch.object(c.os,'geteuid',return_value=0))
            stack.enter_context(patch.object(c.guard,'seal'))
            stack.enter_context(patch.object(c,'preflight',return_value={'ok':True}))
            try:result=c.apply(Fake(),accepted=True,expected_plan=c.PLAN)
            except c.guard.ReleaseError as error:result=str(error)
            files={p.name for p in path.iterdir()}
        return result,events,files

    def test_receipt_only_after_readback(self):
        result,events,files=self.run_flow()
        self.assertEqual(events,['fresh_read','append','stored_read','role_check'])
        self.assertEqual(result['covered_seconds'],11191.742344)
        self.assertIn('receipt.json',files)

    def test_input_drift_before_write(self):
        result,events,files=self.run_flow('changed_input')
        self.assertEqual(result,'reviewed_artifact_changed')
        self.assertEqual(events,['fresh_read'])
        self.assertNotIn('intent.json',files)

    def test_transaction_failure_preserves_intent_without_success(self):
        result,events,files=self.run_flow('transaction')
        self.assertIn('intent.json',files)
        self.assertNotIn('receipt.json',files)
        self.assertNotIn('append-committed.json',files)

    def test_postcommit_failure_preserves_committed_checkpoint(self):
        result,events,files=self.run_flow('readback')
        self.assertEqual(result,'pinned_day_missing')
        self.assertIn('append-committed.json',files)
        self.assertNotIn('receipt.json',files)


if __name__=='__main__':unittest.main()
