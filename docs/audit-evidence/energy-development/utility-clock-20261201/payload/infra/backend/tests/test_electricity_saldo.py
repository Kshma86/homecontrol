import unittest
from unittest.mock import Mock
from contextlib import nullcontext
from datetime import datetime,date,timedelta,timezone
from decimal import Decimal
from electricity_saldo_service import (ElectricitySaldoService,register_electricity_saldo_routes,
    KEYS,counter,counter_rows,point,manual_opening,at_boundary,daily_balance,midnight,difference)

NOW=datetime(2026,11,16,20,27,tzinfo=timezone.utc)
DAY=midnight(date(2026,11,16))
METER=dict(id=1,name='Villanyóra',serial='',billing_month=8,billing_day=28,kind='electricity',dual_register=True)

def reading(day,imported,exported,**extra):
    return dict(read_on=date.fromisoformat(day),value=Decimal(str(imported)),export_value=Decimal(str(exported)) if exported is not None else None,is_replacement=False,**extra)

def sample(at,imported='100',exported='200',**extra):
    result=dict(received_at=at,imported=imported,exported=exported,contract_version=1,invalid_fields=[],meter_serial='meter',logical_device='logical')
    result.update(extra);return result


class SaldoCalculationTest(unittest.TestCase):
    def test_generated_counter_reset_does_not_break_real_daily_balance(self):
        rows=[sample(DAY,'30000','31000'),
              sample(DAY+timedelta(hours=1),'1000','200',meter_serial='SIMULATED-METER'),
              sample(NOW,'30010','31003')]
        self.assertIsNone(point(rows[1]))
        result=daily_balance(rows,DAY,point(rows[-1]))
        self.assertEqual(result['balance_kwh'],-7)
        self.assertFalse(result.get('integrity_error',False))

    def test_generated_midnight_cannot_become_a_real_opening(self):
        rows=[sample(DAY,'1000','200',meter_serial='SIMULATED-METER'),
              sample(DAY+timedelta(minutes=1),'30000','31000'),sample(NOW,'30010','31003')]
        result=daily_balance(rows,DAY,point(rows[-1]))
        self.assertTrue(result['partial'])
        self.assertEqual(result['balance_kwh'],-7)
        self.assertEqual(result['observed_start'],rows[1]['received_at'].isoformat())

    def test_generated_boundary_neighbor_is_not_used_for_interpolation(self):
        rows=[sample(DAY-timedelta(seconds=5),'1000','200',meter_serial='SIMULATED-METER'),
              sample(DAY+timedelta(seconds=5),'30000','31000')]
        self.assertIsNone(at_boundary(rows,DAY))

    def test_exact_manual_opening_is_not_estimated(self):
        p=manual_opening([reading('2026-08-28',100,200)],date(2026,8,28))
        result=difference(p,point(sample(NOW,'110','230')))
        self.assertEqual((result['import_kwh'],result['export_kwh'],result['balance_kwh']),(10,30,20))
        self.assertFalse(result['estimated'])

    def test_real_saved_bracketing_readings_give_explicit_estimate(self):
        rows=[reading('2026-08-05',28826,28866),reading('2026-09-28',29289,30173)]
        p=manual_opening(rows,date(2026,8,28))
        self.assertTrue(p['estimated']);self.assertEqual(p['bracket'],['2026-08-05','2026-09-28'])
        result=difference(p,point(sample(NOW,'29894.678','30853.959')))
        self.assertEqual(result['balance_kwh'],559.8)
        self.assertEqual(result['import_kwh'],871.474)
        self.assertEqual(result['export_kwh'],1431.274)

    def test_no_manual_extrapolation_or_assumed_missing_export(self):
        for rows in [[],[reading('2026-09-28',100,200)],[reading('2026-08-05',100,200)],
                     [reading('2026-08-05',100,None),reading('2026-09-28',200,300)]]:
            self.assertIsNone(manual_opening(rows,date(2026,8,28)))

    def test_replacement_and_counter_drop_are_never_interpolated(self):
        right=reading('2026-09-28',10,20);right['is_replacement']=True
        self.assertIsNone(manual_opening([reading('2026-08-05',100,200),right],date(2026,8,28)))
        right['is_replacement']=False
        self.assertIsNone(manual_opening([reading('2026-08-05',100,200),right],date(2026,8,28)))

    def test_decimal_counter_is_bounded_and_bad_data_is_unknown(self):
        for value in [None,True,-1,'-1','NaN','Infinity','1e9999','10000000000000']:
            self.assertIsNone(counter(value))
        self.assertEqual(counter('12345.123'),Decimal('12345.123'))
        self.assertIsNone(point(sample(NOW,contract_version=99)))
        self.assertIsNone(point(sample(NOW,invalid_fields=['active_import_energy_total'])))
        self.assertIsNone(point(sample(NOW,meter_serial=None,logical_device=None)))

    def test_daily_boundary_interpolation_is_estimated_and_clipped_to_midnight(self):
        rows=[sample(DAY-timedelta(seconds=5),'100','200'),sample(DAY+timedelta(seconds=5),'100.002','200.004'),sample(NOW,'101.001','202.002')]
        p=at_boundary(rows,DAY);self.assertEqual(p['imported'],Decimal('100.001'))
        result=daily_balance(rows,DAY,point(rows[-1]))
        self.assertEqual(result['balance_kwh'],1)
        self.assertTrue(result['estimated']);self.assertFalse(result['partial'])

    def test_first_day_is_partial_and_not_reported_as_full_day(self):
        rows=[sample(DAY+timedelta(hours=12),'29882.281','30853.641'),sample(NOW,'29894.678','30853.959')]
        result=daily_balance(rows,DAY,point(rows[-1]))
        self.assertEqual(result['balance_kwh'],-12.079)
        self.assertTrue(result['partial']);self.assertFalse(result['estimated'])
        self.assertEqual(result['observed_start'],rows[0]['received_at'].isoformat())

    def test_counter_gaps_still_have_exact_cumulative_difference(self):
        rows=[sample(DAY,'100','200'),sample(NOW,'110','230')]
        result=daily_balance(rows,DAY,point(rows[-1]))
        self.assertEqual(result['balance_kwh'],20);self.assertFalse(result['partial'])

    def test_long_midnight_gap_is_not_interpolated(self):
        rows=[sample(DAY-timedelta(hours=1)),sample(DAY+timedelta(hours=1),'101','201'),sample(NOW,'102','202')]
        self.assertIsNone(at_boundary(rows,DAY))
        self.assertTrue(daily_balance(rows,DAY,point(rows[-1]))['partial'])

    def test_identity_changes_and_midday_reset_block_both_signs(self):
        for middle in [sample(DAY+timedelta(hours=1),'90','190'),sample(DAY+timedelta(hours=1),'101','201',meter_serial='other')]:
            rows=[sample(DAY),middle,sample(NOW,'110','230')]
            result=daily_balance(rows,DAY,point(rows[-1]))
            self.assertIsNone(result['balance_kwh']);self.assertTrue(result['integrity_error'])

    def test_known_zero_negative_and_missing_are_distinct(self):
        for imported,exported,expected in [('100','200',0),('101','200',-1),('100','201',1)]:
            rows=[sample(DAY),sample(NOW,imported,exported)]
            self.assertEqual(daily_balance(rows,DAY,point(rows[-1]))['balance_kwh'],expected)
        self.assertIsNone(daily_balance([sample(NOW)],DAY,point(sample(NOW)))['balance_kwh'])
        self.assertIsNone(daily_balance([],DAY,None)['balance_kwh'])


class Cursor:
    def __init__(self,results):self.results=iter(results);self.calls=[]
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def execute(self,sql,params=()):
        self.calls.append((sql,params))
        if not sql.startswith('set transaction'):self.rows=next(self.results)
    def fetchall(self):return self.rows
    def fetchone(self):return self.rows[0] if self.rows else None


def service_fixture(*,meter=None,readings=None,latest=None,daily=None,first=None,boundary=None,tail=None):
    if latest is None:latest=sample(NOW,'29894.678','30853.959')
    if first is None:first=sample(DAY+timedelta(hours=12),'29882.281','30853.641')
    readings=readings if readings is not None else [reading('2026-08-05',28826,28866),reading('2026-09-28',29289,30173)]
    cursor=Cursor([[meter or METER],readings,[latest],tail if tail is not None else [latest],daily or [first,latest],[first],boundary or [],[]])
    connection=Mock();connection.cursor.return_value=cursor
    return ElectricitySaldoService(lambda:nullcontext(connection),now=lambda:NOW),cursor


class SaldoServiceTest(unittest.TestCase):
    def test_uses_saved_turnover_read_only_and_never_queries_entire_year_series(self):
        service,cur=service_fixture();payload=service.snapshot()
        self.assertEqual(payload['billing_start'],'2026-08-28');self.assertEqual(payload['billing_end'],'2027-08-28')
        self.assertEqual(payload['annual']['balance_kwh'],559.8)
        self.assertTrue(payload['annual']['estimated']);self.assertTrue(payload['daily']['partial'])
        self.assertIn('repeatable read read only',cur.calls[0][0])
        self.assertTrue(all(sql.startswith('select') for sql,_ in cur.calls[1:]))
        self.assertTrue(all('limit' in sql for sql,_ in cur.calls if 'utility_p1_sample' in sql))

    def test_exact_manual_reading_overrides_estimate(self):
        service,_=service_fixture(readings=[reading('2026-08-28',29000,29400)])
        payload=service.snapshot();self.assertFalse(payload['annual']['estimated'])
        self.assertEqual(payload['annual']['balance_kwh'],559.281)

    def test_bounded_p1_midnight_is_preferred_to_manual_interpolation(self):
        start=midnight(date(2026,8,28))
        service,_=service_fixture(boundary=[sample(start,'29000','29400')])
        payload=service.snapshot();self.assertEqual(payload['annual']['opening_source'],'p1')
        self.assertFalse(payload['annual']['estimated'])

    def test_missing_and_ambiguous_meters_do_not_mix_p1_with_other_registers(self):
        for meters in [[],[METER,METER]]:
            cursor=Cursor([meters]);conn=Mock();conn.cursor.return_value=cursor
            payload=ElectricitySaldoService(lambda:nullcontext(conn),now=lambda:NOW).snapshot()
            self.assertFalse(payload['available'])

    def test_wrong_meter_invalid_latest_and_reset_block_annual_balance(self):
        scenarios=[dict(meter={**METER,'serial':'wrong'}),dict(latest=sample(NOW,'NaN')),
                   dict(first=sample(DAY,'40000','50000')),dict(first=sample(DAY,meter_serial='other'))]
        for scenario in scenarios:
            service,_=service_fixture(**scenario);self.assertIsNone(service.snapshot()['annual']['balance_kwh'])

    def test_manual_replacement_and_current_below_saved_reading_are_unknown(self):
        replaced=reading('2026-10-01',29000,30000);replaced['is_replacement']=True
        for rows in [[reading('2026-08-28',28000,28000),replaced],[reading('2026-08-28',28000,28000),reading('2026-11-10',40000,50000)]]:
            service,_=service_fixture(readings=rows);self.assertIsNone(service.snapshot()['annual']['balance_kwh'])

    def test_turnover_and_leap_day_use_budapest_dates(self):
        service,_=service_fixture(meter={**METER,'billing_month':2,'billing_day':29},readings=[])
        service.now=lambda:datetime(2026,2,27,23,1,tzinfo=timezone.utc)
        payload=service.snapshot();self.assertEqual(payload['billing_start'],'2026-02-28')
        self.assertEqual(payload['billing_end'],'2027-02-28')


class SaldoRouteTest(unittest.TestCase):
    def test_read_only_endpoint_refresh_and_no_store(self):
        from flask import Flask
        app=Flask(__name__);callback=Mock(return_value={'ok':True})
        register_electricity_saldo_routes(app,get_payload=callback)
        client=app.test_client();response=client.get('/api/utility/saldo?refresh=1')
        self.assertEqual(response.status_code,200);self.assertEqual(response.headers['Cache-Control'],'no-store')
        callback.assert_called_once_with(True)
        self.assertEqual(client.post('/api/utility/saldo').status_code,405)

    def test_database_errors_are_sanitized(self):
        from flask import Flask
        app=Flask(__name__)
        register_electricity_saldo_routes(app,get_payload=Mock(side_effect=RuntimeError('secret credentials')))
        response=app.test_client().get('/api/utility/saldo')
        self.assertEqual(response.status_code,503);self.assertNotIn('secret',response.get_data(as_text=True))


class SparseSaldoTest(unittest.TestCase):
    def patch(self,seconds,*,imported=None,exported=None,**extra):
        flags=dict(recording_mode='thinned',imported_stored=imported is not None,exported_stored=exported is not None)
        flags.update(extra)
        return sample(DAY+timedelta(seconds=seconds),imported,exported,**flags)

    def closing(self,rows):return point(counter_rows(rows)[-1])

    def test_independent_counter_updates_use_their_own_times(self):
        rows=[sample(DAY),self.patch(10,imported='101'),self.patch(20,exported='203')]
        closing=self.closing(rows);result=daily_balance(rows,DAY,closing)
        self.assertEqual(result['balance_kwh'],2)
        self.assertEqual(result['current_import_at'],rows[1]['received_at'].isoformat())
        self.assertEqual(result['current_export_at'],rows[2]['received_at'].isoformat())
        self.assertEqual(result['observed_end'],rows[2]['received_at'].isoformat())
        self.assertTrue(result['estimated']);self.assertTrue(result['registers_asynchronous'])

    def test_context_does_not_refresh_counter_receipt_time(self):
        rows=[sample(DAY),self.patch(10,imported='101'),self.patch(20)]
        self.assertEqual(self.closing(rows)['at'],rows[1]['received_at'])
        self.assertIsNone(self.closing(rows+[self.patch(361)]))

    def test_explicit_null_invalid_or_full_missing_never_hold_old_value(self):
        for patch in [self.patch(10,imported_stored=True),
                      self.patch(10,imported='101',invalid_fields=[KEYS[0]]),
                      sample(DAY+timedelta(seconds=10),imported=None)]:
            self.assertIsNone(self.closing([sample(DAY),patch]))

    def test_source_identity_discontinuity_and_unknown_contract_clear_state(self):
        for extra in [dict(topic='other'),dict(meter_serial='other'),
                      dict(continuity_break=True),dict(contract_version=99)]:
            self.assertIsNone(self.closing([sample(DAY),self.patch(10,imported='101',**extra)]))

    def test_counter_drop_is_not_hidden_when_other_register_missing(self):
        rows=[sample(DAY),self.patch(10,imported_stored=True),
              self.patch(20,exported='190'),sample(DAY+timedelta(seconds=30),'110','230')]
        result=daily_balance(rows,DAY,self.closing(rows))
        self.assertTrue(result['integrity_error']);self.assertIsNone(result['balance_kwh'])

    def test_midnight_does_not_interpolate_held_counter_values(self):
        rows=[sample(DAY-timedelta(seconds=10)),self.patch(10,imported='101'),
              self.patch(20,exported='203'),sample(DAY+timedelta(seconds=90),'102','204')]
        self.assertIsNone(at_boundary(counter_rows(rows),DAY))
        result=daily_balance(rows,DAY,self.closing(rows))
        self.assertTrue(result['partial'])
        self.assertEqual(result['observed_start'],rows[2]['received_at'].isoformat())

    def test_known_v2_and_v1_energy_semantics_are_compatible(self):
        rows=[sample(DAY),sample(DAY+timedelta(seconds=10),'101','203',contract_version=2)]
        self.assertEqual(daily_balance(rows,DAY,self.closing(rows))['balance_kwh'],2)

    def test_incomplete_temporary_other_meter_still_blocks_daily_balance(self):
        rows=[sample(DAY),self.patch(10,imported='1',meter_serial='other'),
              sample(DAY+timedelta(seconds=20),'101','203')]
        self.assertTrue(daily_balance(rows,DAY,self.closing(rows))['integrity_error'])

    def test_unidentified_adapter_startup_zero_is_not_a_meter_reset(self):
        rows=[sample(DAY),sample(DAY+timedelta(seconds=10),'0','0',meter_serial=None,logical_device=None),
              sample(DAY+timedelta(seconds=20),'101','203')]
        result=daily_balance(rows,DAY,self.closing(rows))
        self.assertEqual(result['balance_kwh'],2)
        self.assertFalse(result.get('integrity_error',False))
        self.assertIsNone(self.closing(rows[:2]+[self.patch(15,imported='101')]))

class SaldoTrendTest(unittest.TestCase):
    def trends(self, rows, *, annual_value=10, closing=None):
        from electricity_saldo_service import saldo_trends
        start=date(2026,11,13)
        opening=manual_opening([reading('2026-11-13',100,200)],start)
        closing=closing or point(sample(NOW,'110','220'))
        return saldo_trends(rows,start,date(2026,11,16),opening,closing,
                            dict(balance_kwh=annual_value,estimated=False),dict(balance_kwh=-2,partial=True))

    def end(self, day, imported, exported, **extra):
        d=date.fromisoformat(day)
        return sample(midnight(d+timedelta(days=1))-timedelta(seconds=10),str(imported),str(exported),day=d,**extra)

    def test_daily_sign_zero_and_current_match_cards(self):
        result=self.trends([self.end('2026-11-13',101,201),self.end('2026-11-14',103,201),self.end('2026-11-15',104,202)])
        self.assertEqual([p['balance_kwh'] for p in result['annual']],[0,-2,-2,10])
        self.assertEqual([p['balance_kwh'] for p in result['daily']],[None,-2,0,-2])
        self.assertTrue(result['daily'][1]['estimated'])
        self.assertTrue(result['daily'][-1]['partial'])

    def test_missing_day_never_becomes_zero_or_multiday_daily_amount(self):
        result=self.trends([self.end('2026-11-13',101,201),self.end('2026-11-15',105,205)])
        self.assertIsNone(result['annual'][1]['balance_kwh'])
        self.assertIsNone(result['daily'][2]['balance_kwh'])

    def test_wrong_meter_and_unknown_annual_do_not_create_annual_curve(self):
        result=self.trends([self.end('2026-11-13',101,201,meter_serial='other'),self.end('2026-11-14',102,202)],annual_value=None)
        self.assertTrue(all(p['balance_kwh'] is None for p in result['annual']))
        self.assertIsNone(result['daily'][1]['balance_kwh'])

    def test_counter_reset_and_midday_last_sample_do_not_create_daily_amount(self):
        rows=[self.end('2026-11-13',105,205),self.end('2026-11-14',101,201),self.end('2026-11-15',110,210)]
        rows[-1]['received_at']=midnight(date(2026,11,15))+timedelta(hours=12)
        result=self.trends(rows)
        self.assertIsNone(result['daily'][1]['balance_kwh'])
        self.assertIsNone(result['daily'][2]['balance_kwh'])

    def test_stale_closing_does_not_get_a_new_day_label(self):
        result=self.trends([],closing=point(sample(NOW-timedelta(days=1),'110','220')))
        self.assertIsNone(result['annual'][-1]['balance_kwh'])
        self.assertIsNone(result['daily'][-1]['balance_kwh'])

    def test_budapest_dst_day_boundaries_are_calendar_days(self):
        self.assertEqual((midnight(date(2026,10,26))-midnight(date(2026,10,25))).total_seconds(),25*3600)
