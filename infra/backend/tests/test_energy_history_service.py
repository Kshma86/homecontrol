import unittest
from datetime import datetime, timezone
from energy_history_service import hourly_energy, p1_hourly_energy, EnergyHistoryService


def sample(ts, value): return {'ts':ts, 'v_num':value}


class EnergyHistoryTest(unittest.TestCase):
    def test_counter_crosses_hours_without_losing_energy(self):
        values, coverage, _ = hourly_energy([sample(-1800,10),sample(5400,12)],0,7200,counter=True,max_gap=7200)
        self.assertEqual(values,[1,.5]); self.assertEqual(coverage,[1,.5])

    def test_power_is_time_weighted_and_converted_to_kwh(self):
        values, coverage, _ = hourly_energy([sample(0,1000),sample(900,0),sample(1800,2000),sample(2700,0)],0,3600,counter=False,max_gap=900)
        self.assertEqual(values,[.75]);self.assertEqual(coverage,[.75])

    def test_zero_is_known_and_missing_is_null(self):
        values, coverage, _ = hourly_energy([sample(0,4),sample(3600,4)],0,7200,counter=True,max_gap=7200)
        self.assertEqual(values,[0,None]); self.assertEqual(coverage,[1,0])

    def test_reset_and_long_gap_do_not_manufacture_energy(self):
        values,coverage,resets=hourly_energy([sample(0,8),sample(1800,0),sample(3600,1),sample(20000,99)],0,7200,counter=True,max_gap=7200)
        self.assertEqual(values,[1,None]);self.assertEqual(coverage,[.5,0]);self.assertEqual(resets,1)

    def test_invalid_values_break_intervals_and_no_stale_tail_is_extended(self):
        for invalid in [None,float('nan'),float('inf'),-1]:
            values,coverage,_=hourly_energy([sample(0,2),sample(600,invalid),sample(1200,2)],0,3600,counter=False,max_gap=900)
            self.assertEqual(values,[None]);self.assertEqual(coverage,[0])

    def test_duplicate_timestamp_and_clip_right_boundary(self):
        values,coverage,_=hourly_energy([sample(0,1),sample(0,2),sample(7200,4)],0,3600,counter=True,max_gap=7200)
        self.assertEqual(values,[1]);self.assertEqual(coverage,[1])

    def test_climate_power_divisor(self):
        values,_,_=hourly_energy([sample(0,10000),sample(900,0)],0,3600,counter=False,max_gap=900,divisor=10)
        self.assertEqual(values,[.25])

    def service(self, rows, now=None):
        devices=[{'entity_id':1,'entity_name':'Plug','display_name':'Plug','platform':'zigbee','location':'Kitchen','role':'consumption'},
                 {'entity_id':2,'entity_name':'Solar','display_name':'Solar','platform':'growatt','location':None,'role':'production'}]
        calls=[]
        def fetch(sql, params=()):
            calls.append((sql,params))
            return [] if 'hc.utility_p1_sample' in sql else rows if 'hc.measurement' in sql else devices
        obj=EnergyHistoryService(fetch,now=lambda:now or datetime(2026,11,15,22,30,tzinfo=timezone.utc))
        return obj,calls

    def test_24_hour_slots_include_current_hour_and_counter_is_preferred(self):
        end=datetime(2026,11,15,22,tzinfo=timezone.utc).timestamp();start=end-23*3600
        rows=[{'entity_id':1,'key':key,**sample(start+offset,value)} for key,value,offset in [('energy_kwh',10,0),('energy_kwh',12,3600),('power',999999,0),('power',999999,300)]]
        obj,calls=self.service(rows);d=obj.build();self.assertEqual(len(d['hours']),24);self.assertTrue(d['end'].endswith('22:30:00+00:00'))
        self.assertEqual(d['hours'][-1], '2026-11-15T22:00:00+00:00')
        self.assertTrue(d['includes_current_hour'])
        self.assertEqual(d['series'][0]['method'],'counter_difference');self.assertEqual(d['series'][0]['values_kwh'][0],2)
        self.assertEqual(d['series'][1]['method'],'missing');self.assertIsNone(d['series'][1]['total_kwh'])
        self.assertIn('em.is_enabled=true',calls[0][0]);self.assertIn("'brightness'",calls[0][0])
        self.assertEqual(calls[1][1][0],[1,2])

    def test_sparse_counter_falls_back_to_power(self):
        end=datetime(2026,11,15,22,tzinfo=timezone.utc).timestamp();start=end-23*3600
        rows=[{'entity_id':1,'key':key,**sample(start+offset,value)} for key,value,offset in [('energy_kwh',1,0),('energy_kwh',2,12000),('power',1000,0),('power',0,300)]]
        d=self.service(rows)[0].build();self.assertEqual(d['series'][0]['method'],'power_integral');self.assertAlmostEqual(d['series'][0]['values_kwh'][0],1/12,places=6)

    def test_repeated_counter_drops_use_power_instead_of_summing_rises(self):
        end=datetime(2026,11,15,22,tzinfo=timezone.utc).timestamp();start=end-23*3600
        rows=[{'entity_id':1,'key':'energy_kwh',**sample(start+i*300,value)} for i,value in enumerate([3,0,2,0,1])]
        rows += [{'entity_id':1,'key':'power',**sample(start+i*300,1000)} for i in range(5)]
        d=self.service(rows)[0].build();self.assertEqual(d['series'][0]['method'],'power_integral');self.assertAlmostEqual(d['series'][0]['values_kwh'][0],1/3,places=6)

    def test_dst_uses_24_unambiguous_utc_hour_slots_including_empty_current_hour(self):
        for now in [datetime(2026,10,25,12,tzinfo=timezone.utc),datetime(2026,3,29,12,tzinfo=timezone.utc)]:
            d=self.service([],now)[0].build();self.assertEqual(len(set(d['hours'])),24)
            self.assertEqual((datetime.fromisoformat(d['hours'][-1])-datetime.fromisoformat(d['hours'][0])).total_seconds(),23*3600)
            self.assertEqual(d['hours'][-1], now.isoformat())
            self.assertEqual(d['hour_ends'][-1], now.isoformat())
            self.assertTrue(all(len(s['values_kwh'])==24 for s in d['series']))

    def test_partial_hour_uses_only_observed_samples_without_extending_the_tail(self):
        for fn, kwargs, rows in ((hourly_energy, dict(counter=True,max_gap=900), [sample(0, 1),sample(60,1.1)]),
                                 (p1_hourly_energy, {}, [p1(0,'1'),p1(60,'1.1')])):
            result = fn(rows, 0, 2520, **kwargs)
            values = result[0]['values_kwh'] if fn is p1_hourly_energy else result[0]
            coverage = result[0]['coverage'] if fn is p1_hourly_energy else result[1]
            self.assertEqual(values, [.1])
            self.assertEqual(coverage, [.0167])

    def test_current_hour_is_present_at_1342_and_rolls_forward_at_next_hour(self):
        before = datetime(2026,11,16,12,42,tzinfo=timezone.utc)
        after = datetime(2026,11,16,13,0,tzinfo=timezone.utc)
        for now in (before,after):
            d = self.service([],now)[0].build()
            self.assertEqual(d['current_hour'], now.replace(minute=0).isoformat())
            self.assertEqual(d['end'], now.isoformat())
            self.assertEqual(d['hour_ends'][-1], now.isoformat())
            self.assertEqual(d['hours'][-1], d['current_hour'])
            self.assertEqual(len(d['hours']),24)

    def test_calendar_day_is_budapest_midnight_to_midnight_and_queries_stop_at_now(self):
        now = datetime(2026,11,16,12,42,tzinfo=timezone.utc)
        midnight = datetime(2026,11,15,23,tzinfo=timezone.utc)
        rows = [{'entity_id':1, 'key':'energy_kwh', **sample(midnight.timestamp()+offset, value)}
                for offset,value in [(-1800,10),(1800,11)]]
        service,calls = self.service(rows,now)
        payload = service.build(window='day')
        self.assertEqual(payload['window'],'day')
        self.assertEqual(payload['start'],midnight.isoformat())
        self.assertEqual(payload['end'],'2026-11-16T23:00:00+00:00')
        self.assertEqual(payload['observed_until'],now.isoformat())
        self.assertEqual(len(payload['hours']),24)
        self.assertEqual(payload['hour_ends'][13],now.isoformat())
        self.assertEqual(payload['hour_ends'][14],'2026-11-16T14:00:00+00:00')
        self.assertEqual(payload['series'][0]['values_kwh'][0],.5)
        self.assertEqual(payload['series'][0]['total_kwh'],.5)
        self.assertTrue(all(v is None for v in payload['series'][0]['values_kwh'][14:]))
        self.assertEqual(calls[1][1][-1],now)
        self.assertEqual(calls[2][1][-1],now)

    def test_calendar_days_follow_dst_with_23_or_25_actual_hour_slots(self):
        for month,day,count,start,end in [
            (3,29,23,'2026-03-28T23:00:00+00:00','2026-03-29T22:00:00+00:00'),
            (10,25,25,'2026-10-24T22:00:00+00:00','2026-10-25T23:00:00+00:00')]:
            payload=self.service([],datetime(2026,month,day,12,tzinfo=timezone.utc))[0].build(window='day')
            self.assertEqual(payload['start'],start)
            self.assertEqual(payload['end'],end)
            self.assertEqual(len(set(payload['hours'])),count)
            self.assertTrue(all(len(s['values_kwh'])==count for s in payload['series']))
            self.assertTrue(all(len(s['coverage'])==count for s in payload['series']))

    def test_day_rolls_at_local_midnight_without_carrying_previous_energy(self):
        now = datetime(2026,11,15,23,tzinfo=timezone.utc)
        rows=[{'entity_id':1,'key':'energy_kwh',**sample(now.timestamp()+offset,value)}
              for offset,value in [(-60,10),(0,11)]]
        payload=self.service(rows,now)[0].build(window='day')
        self.assertEqual(payload['start'],now.isoformat())
        self.assertEqual(payload['current_hour'],now.isoformat())
        self.assertEqual(payload['hour_ends'][0],now.isoformat())
        self.assertIsNone(payload['series'][0]['total_kwh'])
        self.assertTrue(all(v is None for s in payload['series'] for v in s['values_kwh']))

    def test_p1_day_preserves_current_partial_hour_and_empty_future(self):
        now=datetime(2026,11,16,12,42,tzinfo=timezone.utc)
        def fetch(sql,params=()):
            return [p1(now.timestamp()-60,'100','20'),p1(now.timestamp(),'100.02','20')] if 'hc.utility_p1_sample' in sql else []
        payload=EnergyHistoryService(fetch,now=lambda:now).build(window='day')
        imported,exported=payload['series']
        self.assertEqual(imported['values_kwh'][13],.02)
        self.assertEqual(exported['values_kwh'][13],0)
        self.assertEqual(imported['total_kwh'],.02)
        self.assertTrue(all(v is None for v in imported['values_kwh'][14:]))
        self.assertEqual(imported['coverage'][13],.0167)

class EnergyHistoryRouteTest(unittest.TestCase):
    def test_route_is_read_only_and_returns_the_chart_contract(self):
        from flask import Flask
        from types import SimpleNamespace
        from api_route_modules import register_energy_routes
        app=Flask(__name__)
        def forbidden(*args,**kwargs): self.fail('Unexpected external or mutating callback')
        payload={'ok':True,'hours':[],'series':[],'unit':'kWh'}
        register_energy_routes(app,get_context_service=forbidden,
            get_power_wall_service=lambda:SimpleNamespace(energy_history_payload=lambda:payload),
            invalidate_context_sections=forbidden,context_command_meta=forbidden,
            normalize_text=lambda value:str(value),json_ready=lambda value:value)
        client=app.test_client()
        result=client.get('/api/power-wall/energy-history')
        self.assertEqual(result.status_code,200);self.assertEqual(result.get_json(),payload)
        self.assertEqual(result.headers['Cache-Control'],'no-store')
        self.assertEqual(client.post('/api/power-wall/energy-history').status_code,405)

    def test_refresh_query_explicitly_requests_recalculation(self):
        from flask import Flask
        from types import SimpleNamespace
        from unittest.mock import Mock
        from api_route_modules import register_energy_routes
        app=Flask(__name__)
        service=SimpleNamespace(energy_history_payload=Mock(return_value={'ok':True}))
        register_energy_routes(app,get_context_service=lambda:None,
            get_power_wall_service=lambda:service,invalidate_context_sections=lambda *args:None,
            context_command_meta=lambda *args:None,normalize_text=str,json_ready=lambda v:v)
        response=app.test_client().get('/api/power-wall/energy-history?refresh=1')
        self.assertEqual(response.status_code,200)
        service.energy_history_payload.assert_called_once_with(refresh=True)
        self.assertEqual(response.headers['Cache-Control'],'no-store')

    def test_day_query_and_invalid_window(self):
        from flask import Flask
        from types import SimpleNamespace
        from unittest.mock import Mock
        from api_route_modules import register_energy_routes
        app=Flask(__name__)
        service=SimpleNamespace(energy_history_payload=Mock(return_value={'ok':True,'window':'day'}))
        register_energy_routes(app,get_context_service=lambda:None,
            get_power_wall_service=lambda:service,invalidate_context_sections=lambda *args:None,
            context_command_meta=lambda *args:None,normalize_text=str,json_ready=lambda v:v)
        client=app.test_client()
        self.assertEqual(client.get('/api/power-wall/energy-history?window=day&refresh=1').status_code,200)
        service.energy_history_payload.assert_called_once_with(window='day',refresh=True)
        service.energy_history_payload.reset_mock()
        self.assertEqual(client.get('/api/power-wall/energy-history?window=unknown').status_code,400)
        service.energy_history_payload.assert_not_called()


def p1(stamp, imported='100.000', exported='20.000', *, receipt=None, serial='meter', invalid=(), version=1):
    return dict(source_time=stamp, received_at=stamp if receipt is None else receipt,
                active_import_energy_total=imported, active_export_energy_total=exported,
                meter_serial_number=serial, cosem_logical_device_name='meter-name',
                contract_version=version, invalid_fields=list(invalid))


class P1EnergyHistoryTest(unittest.TestCase):
    def test_counter_precision_and_independent_directions(self):
        result = p1_hourly_energy([p1(0, '12345678901234567890.000', '20.000'),
                                  p1(60, '12345678901234567890.001', '20.002')], 0, 3600)
        self.assertEqual(result[0]['values_kwh'], [.001])
        self.assertEqual(result[1]['values_kwh'], [.002])
        self.assertEqual(result[0]['coverage'], [.0167])

    def test_hour_boundary_and_steady_zero_export(self):
        result = p1_hourly_energy([p1(3570, '100', '0'), p1(3630, '100.002', '0')], 0, 7200)
        self.assertEqual(result[0]['values_kwh'], [.001, .001])
        self.assertEqual(result[1]['values_kwh'], [0, 0])

    def test_source_gap_or_receipt_gap_has_no_interpolated_energy(self):
        for rows in ([p1(0), p1(61, '101')], [p1(0), p1(20, '101', receipt=100)]):
            result = p1_hourly_energy(rows, 0, 3600)
            self.assertEqual(result[0]['values_kwh'], [None])
            self.assertEqual(result[0]['coverage'], [0])

    def test_invalid_field_breaks_only_its_direction(self):
        rows = [p1(0), p1(20, 'NaN', invalid=('active_import_energy_total',)), p1(40, '100.002')]
        result = p1_hourly_energy(rows, 0, 3600)
        self.assertEqual(result[0]['values_kwh'], [None])
        self.assertEqual(result[1]['values_kwh'], [0])
        self.assertEqual(result[1]['coverage'], [.0111])

    def test_bad_time_version_identity_and_counter_reset_break_continuity(self):
        for middle in (p1(None, receipt=20), p1(20, serial='new'), p1(20, version=99)):
            result = p1_hourly_energy([p1(0), middle, p1(40, '100.002')], 0, 3600)
            self.assertEqual(result[0]['values_kwh'], [None])
        result = p1_hourly_energy([p1(0), p1(20, '0')], 0, 3600)
        self.assertEqual(result[0]['counter_resets'], 1)
        self.assertEqual(result[0]['values_kwh'], [None])

    def test_clock_rewind_does_not_double_count_previously_covered_time(self):
        result = p1_hourly_energy([p1(0, '100', receipt=0), p1(60, '101', receipt=60),
                                  p1(0, '101', receipt=80), p1(60, '102', receipt=100),
                                  p1(120, '103', receipt=120)], 0, 3600)
        self.assertEqual(result[0]['values_kwh'], [2])
        self.assertEqual(result[0]['coverage'], [.0333])

    def test_duplicate_source_stamp_has_no_false_energy_and_no_tail_is_filled(self):
        result = p1_hourly_energy([p1(0), p1(0), p1(20, '100.001')], 0, 7200)
        self.assertEqual(result[0]['values_kwh'], [.001, None])
        self.assertEqual(result[0]['coverage'], [.0056, 0])

    def test_extreme_values_are_not_serialized_as_non_finite_energy(self):
        for value in ('1e999999', 'Infinity', None, True, '-1'):
            result = p1_hourly_energy([p1(0), p1(20, value)], 0, 3600)
            self.assertEqual(result[0]['values_kwh'], [None])

    def test_thinned_energy_uses_independent_saved_counter_times(self):
        rows = [dict(p1(0),recording_mode='checkpoint'),
                dict(p1(30),recording_mode='thinned',import_stored=False,export_stored=False),
                dict(p1(150,'100','20.010'),recording_mode='thinned',import_stored=False),
                dict(p1(300,'100.020','20.020'),recording_mode='thinned')]
        result = p1_hourly_energy(rows,0,3600)
        self.assertEqual(result[0]['values_kwh'],[.020])
        self.assertEqual(result[1]['values_kwh'],[.020])
        self.assertEqual(result[0]['coverage'],[.0833])

    def test_thinned_gap_marker_prevents_interpolation_even_inside_heartbeat_limit(self):
        result = p1_hourly_energy([dict(p1(0),recording_mode='checkpoint'),
            dict(p1(100,'101'),recording_mode='checkpoint',continuity_break=True),
            dict(p1(120,'101.010'),recording_mode='thinned')],0,3600)
        self.assertEqual(result[0]['values_kwh'],[.010])
        self.assertEqual(result[0]['coverage'],[.0056])

    def test_service_exposes_grid_series_without_adding_them_to_consumers(self):
        now = datetime(2026, 11, 16, 12, 30, tzinfo=timezone.utc)
        stamp = now.replace(hour=11, minute=0).timestamp()
        calls = []
        def fetch(sql, params=()):
            calls.append((sql, params))
            return [p1(stamp), p1(stamp + 60, '100.001', '20.002')] if 'hc.utility_p1_sample' in sql else []
        result = EnergyHistoryService(fetch, now=lambda:now).build()
        self.assertEqual([s['role'] for s in result['series']], ['grid_import', 'grid_export'])
        self.assertEqual(result['series'][0]['values_kwh'][-2], .001)
        self.assertIsNone(result['series'][0]['values_kwh'][-1])
        self.assertEqual(result['series'][1]['total_kwh'], .002)
        self.assertEqual(len(result['hours']), 24)
        self.assertEqual(result['p1_max_gap_seconds'], 60)
        self.assertIn('received_at >= %s', calls[-1][0])
        self.assertNotIn('password', calls[-1][0])

    def test_current_hour_contains_real_p1_energy_at_1342(self):
        now=datetime(2026,11,16,12,42,tzinfo=timezone.utc)
        stamp=now.replace(minute=40).timestamp()
        def fetch(sql,params=()):
            return [p1(stamp),p1(stamp+60,'100.001','20.002')] if 'hc.utility_p1_sample' in sql else []
        d=EnergyHistoryService(fetch,now=lambda:now).build()
        self.assertEqual(d['series'][0]['values_kwh'][-1],.001)
        self.assertEqual(d['series'][1]['values_kwh'][-1],.002)
        self.assertEqual(d['series'][0]['coverage'][-1],.0167)

if __name__=='__main__': unittest.main()


class ReaderV2EnergyTest(unittest.TestCase):
    def test_v2_energy_fields_work_across_upgrade(self):
        rows=[p1(0),p1(10,imported='101.000',version=2)]
        result=p1_hourly_energy(rows,0,3600)
        self.assertEqual(result[0]['values_kwh'],[1.0])
