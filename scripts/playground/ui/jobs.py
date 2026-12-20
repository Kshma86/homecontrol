"""Durable, single-flight admission for the one reviewed finite playground exercise."""
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import time
import uuid

CASES = ('relay_on', 'duplicate', 'request_id_conflict', 'relay_off', 'climate_setpoint',
         'device_reject', 'device_offline', 'expired_command', 'future_command',
         'historical_command', 'ack_lost', 'ack_lost_retry_no_second_apply',
         'final_relay_off', 'final_climate_off')


class Busy(Exception):
    pass


def identifier(value):
    return type(value) is str and re.fullmatch('[0-9a-f]{32}', value) is not None


def read_json(path):
    with path.open('rb') as stream:
        raw = stream.read(524289)
    if len(raw) > 524288:
        raise ValueError('Oversized metadata')
    return json.loads(raw)


def persist(path, value):
    temporary = path.with_suffix('.tmp')
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'w') as stream:
        json.dump(value, stream, sort_keys=True, allow_nan=False)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def summarize(lab, result):
    """Export only model states and case metadata; never household replay values."""
    run_id = result.get('run_id')
    if not identifier(run_id) or result.get('ok') is not True:
        raise ValueError('Invalid result')
    directory = lab.BASE / 'runs' / run_id
    journal = directory / 'events.jsonl'
    if journal.stat().st_size > 2 * 1024**2:
        raise ValueError('Journal exceeds UI bound')
    checked = lab.verify_journal(directory, result)
    cases = result['cases']
    if len(cases) != len(CASES) or [item['name'] for item in cases] != list(CASES) or not all(item['passed'] is True for item in cases):
        raise ValueError('Incomplete exercise')
    states = {}
    with journal.open('rb') as stream:
        for line in stream:
            row = json.loads(line)
            if row['kind'] != 'observed_state':
                continue
            value = row['value']
            if value['simulated'] is not True or value['physical_execution'] is not False:
                raise ValueError('Unexpected state origin')
            device, state = value['device'], value['state']
            if device == 'sim-relay' and set(state) == {'switch', 'power_w'}:
                if type(state['switch']) is not bool or state['power_w'] not in (0, 60):
                    raise ValueError('Unexpected relay state')
            elif device == 'sim-climate' and set(state) == {'power', 'setpoint_c'}:
                if type(state['power']) is not bool or type(state['setpoint_c']) not in (int, float) or not 16 <= state['setpoint_c'] <= 30:
                    raise ValueError('Unexpected climate state')
            else:
                raise ValueError('Unknown model')
            states[device] = state
    if set(states) != {'sim-relay', 'sim-climate'} or states['sim-relay']['switch'] or states['sim-climate']['power']:
        raise ValueError('Final model state unverified')
    return dict(run_id=run_id, cases=[dict(name=item['name'], passed=True) for item in cases],
                replayed_measurements=result['replayed_measurements'], states=states,
                verified=True, journal_sha256=checked['sha256'], simulated=True,
                physical_execution=False, control_eligible=False)


class Jobs:
    def __init__(self, base, lab, execute=None, history=None, window=None, coupled=None, faults=None, refreshed=None, daily=None):
        self.base, self.lab = Path(base), lab
        self.lock = threading.Lock()
        self.jobs = {}
        self.active = None
        self.history = history
        self.history_catalog = history.public_catalog() if history else None
        self.window = window
        self.window_catalog = window.public_catalog() if window else None
        self.daily = daily
        self.daily_catalog = daily.public_catalog() if daily else None
        self.refreshed = refreshed
        self.refreshed_catalog = refreshed.public_catalog() if refreshed else None
        self.faults = faults
        self.session = read_json(self.base / "session.json") if (self.base / "session.json").exists() else dict(generation=None, excluded_jobs=[], resets={})
        self.coupled = coupled
        self.coupled_catalog = coupled.public_catalog() if coupled else None
        self.execute = (lambda request: execute()) if execute else self._execute
        entries = list((self.base / 'jobs').iterdir())
        if len(entries) > 128:
            raise ValueError('Admission journal full')
        for path in entries:
            if path.suffix != '.json' or not identifier(path.stem):
                raise ValueError('Unexpected admission record')
            row = read_json(path)
            if row['request_id'] != path.stem:
                raise ValueError('Admission identity mismatch')
            if row['state'] == 'running':
                row.update(state='interrupted', finished_at=time.time())
                persist(path, row)
            if row['state'] == 'complete':
                summary = row['summary']
                if not identifier(summary.get('run_id')):
                    raise ValueError('Invalid completed run identity')
                scenario = summary.get('scenario')
                actual = self._daily_summary(summary['run_id']) if scenario == 'daily' else self._refreshed_summary(summary['run_id']) if scenario == 'refreshed' else self._fault_summary(summary['run_id']) if scenario == 'faults' else self._coupled_summary(summary['run_id']) if scenario == 'coupled' else self._window_summary(summary['run_id']) if scenario == 'window' else self._history_summary(summary['run_id']) if scenario == 'history' else summarize(lab, read_json(lab.BASE / 'runs' / summary['run_id'] / 'result.json'))
                if actual != summary:
                    raise ValueError('Completed admission differs from verified journal')
            self.jobs[path.stem] = row
        self.baseline = None
        # A previous CLI exercise is shown only after its complete journal verifies.
        candidates = list((lab.BASE / 'runs').iterdir())
        if len(candidates) > 512:
            raise ValueError('Too many prior exercises')
        for directory in sorted(candidates, key=lambda p: p.stat().st_mtime_ns, reverse=True):
            if identifier(directory.name) and (directory / 'verification.json').exists():
                self.baseline = summarize(lab, read_json(directory / 'result.json'))
                break

    def _daily_summary(self, run_id):
        if self.daily is None:
            raise ValueError('Daily replay unavailable')
        result = self.daily.read_result(run_id)
        checked = result['verification']
        summary = dict(scenario='daily', run_id=run_id, comparison=result['comparison'],
                       dataset=self.daily.public_catalog(), verified=True,
                       journal_sha256=checked['journal_sha256'], commands=checked['commands'],
                       replayed_measurements=checked['samples'], cases=[], simulated=True,
                       physical_execution=False, control_eligible=False)
        if len(json.dumps(summary, allow_nan=False).encode()) > 450000:
            raise ValueError('Daily result exceeds admission bound')
        return summary

    def _history_summary(self, run_id):
        if self.history is None:
            raise ValueError('Historical replay is unavailable')
        result = self.history.read_result(run_id)
        checked = result['verification']
        return dict(scenario='history', run_id=run_id, comparison=result['comparison'],
                    verified=True, journal_sha256=checked['journal_sha256'],
                    commands=checked['commands'], replayed_measurements=checked['samples'],
                    cases=[], simulated=True, physical_execution=False, control_eligible=False)

    def _window_summary(self, run_id):
        if self.window is None:
            raise ValueError('Window replay is unavailable')
        result = self.window.read_result(run_id)
        checked = result['verification']
        return dict(scenario='window', run_id=run_id, comparison=result['comparison'],
                    verified=True, journal_sha256=checked['journal_sha256'], commands=checked['commands'],
                    replayed_measurements=checked['samples'], cases=[], simulated=True,
                    physical_execution=False, control_eligible=False)

    def _coupled_summary(self, run_id, controller=None):
        controller = controller or self.coupled
        if controller is None:
            raise ValueError('Coupled replay is unavailable')
        result = controller.read_result(run_id)
        checked = result['verification']
        from coupled_engine import ReplayEngine
        snapshot = read_json(controller.BASE / 'inputs' / (run_id + '.json'))
        engine = ReplayEngine(snapshot)
        evaluations = []
        for index, point in enumerate(snapshot['points']):
            engine.step(point)
            pending_seed = index + 1 < len(snapshot['points']) and snapshot['points'][index + 1]['seed'] is True
            evaluation = None
            if not pending_seed:
                status = engine.contexts['coordinated'].policy.status()
                evaluation = dict(primary_exempt=bool(status['exempt']), blocked=status['blocked'],
                                  open_remaining_seconds=status['open_remaining_seconds'],
                                  close_remaining_seconds=status['close_remaining_seconds'])
            evaluations.append(evaluation)
        engine.finish()
        if engine.report() != result['comparison']:
            raise ValueError('Additional policy observations changed the verified replay')
        decisions, states, acknowledgements = [], {}, {}
        # read_result has already verified the bounded complete journal and every command/state/ACK.
        with (controller.BASE / 'runs' / run_id / 'events.jsonl').open('rb') as stream:
            for line in stream:
                row = json.loads(line)
                if row['kind'] == 'decision':
                    decisions.append(row['value'])
                elif row['kind'] == 'observed_state':
                    value = row['value']['value']; states[value['request_id']] = value['state']
                elif row['kind'] == 'observed_result':
                    value = row['value']['value']; acknowledgements[value['request_id']] = value['code']
        execution = [dict(at=d['at'], sequence=d['sequence'], profile=d['profile'], desired=d['desired'],
                          reason=d['reason'], contact=d['contact'], power_known=d['power_known'],
                          fan_active=d['fan_active'], primary_exempt=d.get('primary_exempt', False),
                          request_id=d['request_id'], actual_state=states[d['request_id']],
                          acknowledgement=acknowledgements[d['request_id']]) for d in decisions]
        return dict(scenario='coupled', run_id=run_id, comparison=result['comparison'], execution=execution,
                    evaluations=evaluations,
                    verified=True, journal_sha256=checked['journal_sha256'], commands=checked['commands'],
                    replayed_measurements=checked['samples'], cases=[], simulated=True,
                    physical_execution=False, control_eligible=False)

    def _refreshed_summary(self, run_id):
        if self.refreshed is None:
            raise ValueError('Refreshed snapshot unavailable')
        value = self._coupled_summary(run_id, self.refreshed)
        value.update(scenario='refreshed', dataset=self.refreshed_catalog)
        return value

    def _fault_summary(self, run_id):
        value = self.faults.read_result(run_id)
        return dict(scenario='faults', run_id=run_id, verified=True,
                    checks=value['checks'], cases=value['cases'], simulated=True,
                    physical_execution=False, automatic_resume=False)

    def reset(self, value):
        if type(value) is not dict or set(value) != {'action', 'request_id'} or value['action'] != 'reset' or not identifier(value['request_id']):
            raise ValueError('Invalid reset')
        with (self.base / 'admission.lock').open('a') as admission:
            try: fcntl.flock(admission, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError: raise Busy('Maintenance active') from None
            with self.lock:
                request_id = value['request_id']
                if request_id in self.session['resets']:
                    return dict(self.session['resets'][request_id], duplicate=True)
                if self.active or len(self.session['resets']) >= 32:
                    raise Busy('Exercise active or reset journal full')
                with (self.lab.BASE / 'controller.lock').open('a') as controller:
                    try: fcntl.flock(controller, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError: raise Busy('Controller active') from None
                    if hasattr(self.lab, 'verify_profile'): self.lab.verify_profile()
                    receipt = dict(ok=True, request_id=request_id, generation=uuid.uuid4().hex,
                                   archived_jobs=len(self.jobs), virtual_baseline='off', evidence_preserved=True)
                    updated = dict(generation=receipt['generation'], excluded_jobs=sorted(self.jobs),
                                   resets=dict(self.session['resets'], **{request_id:receipt}))
                    persist(self.base / 'session.json', updated)
                    self.session = updated
                    return dict(receipt, duplicate=False)

    def _execute(self, request):
        if request['scenario'] == 'daily':
            value = subprocess.run(['/usr/bin/python3', '-B', str(self.daily.PACKAGE / 'daily_control.py'), 'run'],
                                   capture_output=True, env=self.lab.ENV, timeout=500)
            if value.returncode or json.loads(value.stdout).get('ok') is not True:
                raise RuntimeError('Daily replay failed')
            return self._daily_summary(json.loads(value.stdout)['run_id'])
        if request['scenario'] == 'refreshed':
            result = subprocess.run(['/usr/bin/python3', '-B', str(self.refreshed.PACKAGE / 'refreshed_control.py')],
                                    capture_output=True, env=self.lab.ENV, timeout=220)
            if result.returncode or json.loads(result.stdout).get('ok') is not True:
                raise RuntimeError('Refreshed replay failed')
            return self._refreshed_summary(json.loads(result.stdout)['run_id'])
        if request['scenario'] == 'faults':
            value = subprocess.run(['/usr/bin/python3', '-B', str(self.faults.PACKAGE / 'fault_control.py')],
                                   capture_output=True, env=self.lab.ENV, timeout=100)
            if value.returncode or json.loads(value.stdout).get('ok') is not True:
                raise RuntimeError('Fault drill did not complete')
            return self._fault_summary(json.loads(value.stdout)['run_id'])
        if request['scenario'] == 'coupled':
            value = subprocess.run(['/usr/bin/python3', '-B', str(self.coupled.PACKAGE / 'coupled_control.py'),
                                    'run', '--start', str(request['start']), '--end', str(request['end'])],
                                   capture_output=True, env=self.lab.ENV, timeout=240)
            if value.returncode or json.loads(value.stdout).get('ok') is not True:
                raise RuntimeError('Coupled replay did not complete')
            return self._coupled_summary(json.loads(value.stdout)['run_id'])
        if request['scenario'] == 'window':
            value = subprocess.run(['/usr/bin/python3', '-B', str(self.window.PACKAGE / 'window_control.py'),
                                    'run', '--start', str(request['start']), '--end', str(request['end'])],
                                   capture_output=True, env=self.lab.ENV, timeout=240)
            if value.returncode or json.loads(value.stdout).get('ok') is not True:
                raise RuntimeError('Window replay did not complete')
            return self._window_summary(json.loads(value.stdout)['run_id'])
        if request['scenario'] == 'history':
            value = subprocess.run(['/usr/bin/python3', '-B', str(self.history.PACKAGE / 'replay_control.py'),
                                    'run', '--start', str(request['start']), '--end', str(request['end'])],
                                   capture_output=True, env=self.lab.ENV, timeout=240)
            if value.returncode:
                raise RuntimeError('Historical replay did not complete')
            result = json.loads(value.stdout)
            if result.get('ok') is not True:
                raise RuntimeError('Historical replay did not complete')
            return self._history_summary(result['run_id'])
        self.lab.verify_inputs()
        result = subprocess.run(['/usr/bin/python3', '-B', str(self.lab.PACKAGE / 'run_lab.py'), 'run'],
                                capture_output=True, env=self.lab.ENV, timeout=180)
        if result.returncode:
            raise RuntimeError('Exercise did not complete')
        value = json.loads(result.stdout)
        return summarize(self.lab, value)

    def _worker(self, request_id):
        try:
            summary = self.execute(self.jobs[request_id].get('request', dict(scenario='standard', request_id=request_id)))
            update = dict(state='complete', summary=summary, finished_at=time.time())
        except Exception:
            update = dict(state='failed', finished_at=time.time())
        with self.lock:
            row = dict(self.jobs[request_id], **update)
            try:
                persist(self.base / 'jobs' / (request_id + '.json'), row)
                self.jobs[request_id] = row
            finally:
                self.active = None

    def submit(self, value):
        fd = os.open(self.base / 'admission.lock', os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Busy('Playground maintenance is active') from None
            return self._submit(value)
        finally:
            os.close(fd)

    def _submit(self, value):
        if type(value) is not dict or not identifier(value.get('request_id')):
            raise ValueError('Invalid request identity')
        if value.get('scenario') in ('standard', 'faults', 'refreshed', 'daily'):
            if value['scenario'] == 'daily' and self.daily is None:
                raise ValueError('Daily dataset unavailable')
            if value['scenario'] == 'refreshed' and self.refreshed is None:
                raise ValueError('Refreshed dataset unavailable')
            if value['scenario'] == 'faults' and self.faults is None:
                raise ValueError('Fault drills unavailable')
            if set(value) != {'scenario', 'request_id'}:
                raise ValueError('Unexpected standard scenario fields')
        elif value.get('scenario') == 'history' and self.history is not None:
            if set(value) != {'scenario', 'request_id', 'start', 'end'}:
                raise ValueError('Unexpected historical scenario fields')
            self.history.validate_window(value['start'], value['end'], self.history_catalog)
        elif value.get('scenario') == 'window' and self.window is not None:
            if set(value) != {'scenario', 'request_id', 'start', 'end'}:
                raise ValueError('Unexpected window scenario fields')
            self.window.validate_window(value['start'], value['end'], self.window_catalog)
        elif value.get('scenario') == 'coupled' and self.coupled is not None:
            if set(value) != {'scenario', 'request_id', 'start', 'end'}:
                raise ValueError('Unexpected coupled scenario fields')
            self.coupled.validate_window(value['start'], value['end'], self.coupled_catalog)
        else:
            raise ValueError('Unknown scenario')
        request_id = value['request_id']
        with self.lock:
            if request_id in self.jobs:
                previous = self.jobs[request_id].get('request', dict(scenario='standard', request_id=request_id))
                if previous != value:
                    raise ValueError('Request identity conflict')
                return dict(accepted=True, duplicate=True, job=self.jobs[request_id])
            if self.active or len(self.jobs) >= 128:
                raise Busy('An exercise is active or admission storage is full')
            # A CLI exercise, including an orphan left by a process loss, owns this same lock.
            fd = os.open(self.lab.BASE / 'controller.lock', os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
            try:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise Busy('A CLI exercise is active') from None
            finally:
                os.close(fd)
            row = dict(request_id=request_id, request=dict(value), state='running', started_at=time.time())
            persist(self.base / 'jobs' / (request_id + '.json'), row)
            self.jobs[request_id] = row
            self.active = request_id
            thread = threading.Thread(target=self._worker, args=(request_id,), daemon=True)
            thread.start()
            return dict(accepted=True, duplicate=False, job=dict(row))

    def status(self):
        with self.lock:
            rows = sorted((r for r in self.jobs.values() if r['request_id'] not in self.session['excluded_jobs']), key=lambda row: row['started_at'], reverse=True)
            latest = rows[0] if rows else None
            return dict(schema='hc.playground.ui.status.v1', running=bool(self.active),
                        latest=latest, baseline=self.baseline if latest is None and not self.session['generation'] else None, session_generation=self.session['generation'], preserved_jobs=len(self.session['excluded_jobs']), history_catalog=self.history_catalog,
                        window_catalog=self.window_catalog,
                        coupled_catalog=self.coupled_catalog, refreshed_catalog=self.refreshed_catalog, daily_catalog=self.daily_catalog,
                        history=[dict(request_id=row['request_id'], state=row['state'], started_at=row['started_at'])
                                 for row in rows[:8]], simulated=True, physical_execution=False)
