"""Read-only snapshot of current HC configuration and observed switch history."""
import copy
import math
from datetime import datetime, timedelta, timezone

from energy_consumer_constraints import ConstraintError
from energy_consumer_profiles import build_consumer_profiles
from process_binding_service import PROCESS_BINDING_DEFINITIONS


def _time(value):
    return isinstance(value, datetime) and value.utcoffset() is not None


def _valid_sample(row):
    if not row or type(row.get('v_bool')) is not bool or not _time(row.get('ts')):
        return False
    meta = row.get('meta')
    if type(meta) is not dict or meta.get('retained') is not False:
        return False
    receipt = meta.get('recv_ts')
    return (type(receipt) in (int, float) and 0 <= receipt <= 10**12
        and math.isfinite(receipt) and abs(row['ts'].timestamp() - receipt) < 1.1
        and type(meta.get('topic_base')) is str and bool(meta['topic_base']))


def transition_bounds(state, history):
    """Bracket the newest observed transition. Receipt refresh is not a transition.

    Earliest = previous opposite observation, latest = first following same-state
    observation. Neither is claimed to be an exact physical switching timestamp.
    Invalid/retained/source-changing/contradictory samples break the proof.
    """
    if not _valid_sample(state) or not history:
        return None
    same = None
    previous_ts = state['ts']
    for row in history:
        if (not _valid_sample(row) or row['ts'] > previous_ts
                or row['meta']['topic_base'] != state['meta']['topic_base']):
            return None
        previous_ts = row['ts']
        if row['v_bool'] == state['v_bool']:
            same = row['ts']
        else:
            if same is None or row['ts'] >= same:
                return None
            return row['ts'], same
    return None


class ConsumerContextProvider:
    def __init__(self, connection, binding_provider, blocked, clock=None):
        self.connection = connection
        self.binding_provider = binding_provider
        self.blocked = blocked
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def __call__(self, entity_id):
        if type(entity_id) is not int or not 1 <= entity_id <= 2**63 - 1:
            raise ConstraintError('entity_id:integer_range')
        now = self.clock()
        if not _time(now):
            raise ConstraintError('provider_clock_invalid', 503)
        with self.connection() as conn, conn.transaction():
            # One consistent snapshot: metric/state/history/policy/bindings/override.
            conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
            conn.execute("SET LOCAL statement_timeout='3000ms'")
            fetch_all = lambda sql, params=(): conn.execute(sql, params).fetchall()
            fetch_one = lambda sql, params=(): conn.execute(sql, params).fetchone()
            inventory = build_consumer_profiles(fetch_all, self.blocked)
            profile = next((p for p in inventory['profiles'] if p['entity_id'] == entity_id), None)
            if profile is None:
                return {'profile': None, 'observation': None, 'issues': ['not_in_inventory']}
            profile = copy.deepcopy(profile)
            # Inventory describes configured mappings. Disabled bindings cannot supply
            # a working command capability to this stricter simulation provider.
            metric = fetch_one("""select bool_or(is_enabled) as enabled from hc.entity_metric
                where entity_id=%s and metric_key='switch_state'""", (entity_id,))
            if not metric or metric['enabled'] is not True:
                profile['switch_command_supported'] = False
            reservations = []
            for key in PROCESS_BINDING_DEFINITIONS:
                binding = self.binding_provider(key, fetch_one=fetch_one)
                if type(binding) is not dict or not {'selected_entity_id', 'stored_entity_id'} <= set(binding):
                    raise ConstraintError('domain_binding_unavailable', 503)
                if entity_id in (binding['selected_entity_id'], binding['stored_entity_id']):
                    reservations.append('process:' + key)
            channels = fetch_all('''select slot, manual_value, manual_until from hc.play_light_channel
                where entity_id=%s order by slot''', (entity_id,))
            reservations += ['play:' + row['slot'] for row in channels]
            sessions = fetch_one('''select exists(select 1 from hc.power_wall_schedule_session
                where entity_id=%s and status in ('planned','running')) as active''', (entity_id,))
            if sessions['active']:
                reservations.append('power_wall_session')
            profile['existing_automation'] = sorted(set(profile['existing_automation'] + reservations))
            presence = fetch_one('select status from hc.entity_presence where entity_id=%s', (entity_id,))
            state = fetch_one("select ts,v_bool,meta from hc.entity_state where entity_id=%s and key='switch_state'", (entity_id,))
            issues = []
            if presence and presence['status'] != 'online':
                state = None; issues.append('presence_not_online')
            if not _valid_sample(state):
                return {'profile': profile, 'observation': None, 'issues': issues + ['live_sample_unverified']}
            history = fetch_all('''select ts,v_bool,meta from hc.measurement
                where entity_id=%s and key='switch_state' and ts >= %s
                order by ts desc limit 1001''', (entity_id, now - timedelta(days=7)))
            bounds = transition_bounds(state, history)
            if not bounds:
                issues.append('transition_not_bracketed')
            override = False
            for row in channels:
                manual, until = row['manual_value'], row['manual_until']
                if manual is not None and type(manual) is not bool:
                    override = None; issues.append('override_invalid'); break
                if until is not None and not _time(until):
                    override = None; issues.append('override_invalid'); break
                if type(manual) is bool and (until is None or now < until):
                    override = True
            observation = {'entity_id': entity_id, 'is_on': state['v_bool'],
                'manual_override_active': override, 'observed_at': state['ts'].isoformat(),
                'last_changed_at': bounds[1].isoformat() if bounds else None,
                'last_changed_earliest_at': bounds[0].isoformat() if bounds else None,
                'time_basis': 'bracketed_received_switch_observations',
                'override_basis': 'current_hc_play_light_channel',
                'history_rows_examined': len(history), 'history_limit': 1001,
                'issues': issues, 'domain_reservations': reservations}
            return {'profile': profile, 'observation': observation, 'issues': issues}
