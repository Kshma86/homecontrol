import unittest
from unittest.mock import Mock
from contextlib import nullcontext
from datetime import datetime,date,timedelta,timezone
from decimal import Decimal
from electricity_saldo_service import (ElectricitySaldoService,register_electricity_saldo_routes,
    counter,point,manual_opening,at_boundary,daily_balance,midnight,difference)

NOW=datetime(2026,11,16,20,27,tzinfo=timezone.utc)
DAY=midnight(date(2026,11,16))
METER=dict(id=1,name='Villanyóra',serial='',billing_month=8,billing_day=28,kind='electricity',dual_register=True)

def reading(day,imported,exported,**extra):
    return dict(read_on=date.fromisoformat(day),value=Decimal(str(imported)),export_value=Decimal(str(exported)) if exported is not None else None,is_replacement=False,**extra)

def sample(at,imported='100',exported='200',**extra):
    result=dict(received_at=at,imported=imported,exported=exported,contract_version=1,invalid_fields=[],meter_serial='meter',logical_device='logical')
    result.update(extra);return result


class SaldoCalculationTest(unittest.TestCase):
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
        self.assertIsNone(point(sample(NOW,contract_version=2)))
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


def service_fixture(*,meter=None,readings=None,latest=None,daily=None,first=None,boundary=None):
    if latest is None:latest=sample(NOW,'29894.678','30853.959')
    if first is None:first=sample(DAY+timedelta(hours=12),'29882.281','30853.641')
    readings=readings if readings is not None else [reading('2026-08-05',28826,28866),reading('2026-09-28',29289,30173)]
    cursor=Cursor([[meter or METER],readings,[latest],daily or [first,latest],[first],boundary or []])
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
