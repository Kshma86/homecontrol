import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from x10_consumables import ConsumablesReader, PROPERTIES, decode_consumables


def response():
    values = {(9, 1): 99, (9, 2): 33, (10, 1): 0, (10, 2): 0,
              (11, 1): 58, (11, 2): 87, (16, 1): 0, (16, 2): 0}
    return [{'siid': s, 'piid': p, 'value': value, 'code': 0} for (s, p), value in values.items()]


class ConsumablesTest(unittest.TestCase):
    def test_live_robot_values_preserve_zero_counters_and_match_by_ids(self):
        items = decode_consumables('Running command raw_command\n'+repr(list(reversed(response()))))
        self.assertEqual(items['main_brush'], {'hours': 99, 'percent': 33})
        self.assertEqual(items['filter'], {'hours': 87, 'percent': 58})
        self.assertEqual(items['sensors'], {'percent': 0, 'hours': 0})
        self.assertEqual(items['side_brush'], {'percent': 0, 'hours': 0})

    def test_rejected_and_missing_fields_are_unknown_rather_than_zero(self):
        rows = response()[1:]
        rows[-1].update(code=-1, value=0)
        items = decode_consumables(repr(rows))
        self.assertIsNone(items['main_brush']['hours'])
        self.assertIsNone(items['sensors']['hours'])
        self.assertEqual(items['sensors']['percent'], 0)

    def test_invalid_counter_values_are_rejected(self):
        for value in (True, False, None, '0', -1, 101, 2.5):
            rows = response()
            rows[1]['value'] = value
            with self.subTest(value=value):
                self.assertIsNone(decode_consumables(repr(rows))['main_brush']['percent'])

    def test_malformed_or_all_failed_response_raises(self):
        for output in ('not a response', '[]', "[{'code': -1}]", "[{'siid': 9, 'piid': 1, 'code': 0}]"):
            with self.subTest(output=output), self.assertRaises(ValueError): decode_consumables(output)

    def reader(self, transport):
        self.now = 0
        return ConsumablesReader(transport, clock=lambda: self.now, timestamp=lambda: 1000+self.now)

    def test_one_read_only_batch_and_poll_interval(self):
        calls = []
        reader = self.reader(lambda args: calls.append(args) or repr(response()))
        first = reader.poll()
        self.assertEqual(first['sampled_at'], 1000)
        self.assertIsNone(first['error'])
        self.assertEqual(calls[0][:2], ['raw_command', 'get_properties'])
        queries = json.loads(calls[0][2])
        self.assertEqual(len(queries), 8)
        self.assertEqual({(q['siid'], q['piid']) for q in queries},
                         {p for fields in PROPERTIES.values() for p in fields.values()})
        self.now = 899
        self.assertIsNone(reader.poll())
        self.now = 900
        self.assertIsNotNone(reader.poll())
        self.assertEqual(len(calls), 2)

    def test_failure_keeps_last_success_timestamp_and_retries_after_one_minute(self):
        calls = []
        def transport(args):
            calls.append(args)
            if len(calls) > 1: raise RuntimeError('transport failed')
            return repr(response())
        reader = self.reader(transport)
        first = reader.poll()
        self.now = 900
        failed = reader.poll()
        self.assertEqual(failed['items'], first['items'])
        self.assertEqual(failed['sampled_at'], 1000)
        self.assertEqual(failed['last_attempt_at'], 1900)
        self.assertEqual(failed['error'], 'read_failed')
        self.now = 959
        self.assertIsNone(reader.poll())
        self.now = 960
        self.assertEqual(reader.poll()['error'], 'read_failed')
        self.assertEqual(len(calls), 3)

    def test_first_failure_does_not_invent_counter_values(self):
        reader = self.reader(lambda args: '[]')
        result = reader.poll()
        self.assertEqual(result['items'], {})
        self.assertIsNone(result['sampled_at'])
        self.assertEqual(result['error'], 'read_failed')

    def test_partial_response_is_explicit_and_retried_soon(self):
        rows = response()[:-1]
        reader = self.reader(lambda args: repr(rows))
        self.assertEqual(reader.poll()['error'], 'partial_response')
        self.assertEqual(reader.next_poll, 60)

    def test_published_result_does_not_mutate_cached_sample(self):
        reader = self.reader(lambda args: repr(response()))
        data = reader.poll()
        data['items']['filter']['percent'] = 1
        self.assertEqual(reader.latest['items']['filter']['percent'], 58)


if __name__ == '__main__': unittest.main()
