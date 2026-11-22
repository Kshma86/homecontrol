"""P1 recording switch; test thresholds are fixed and default OFF in migration."""
from datetime import datetime, timezone
from p1_policy import POLICY_VERSION, RULES


class RecordingError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


class P1RecordingService:
    def __init__(self, connection):
        self.connection = connection

    def snapshot(self):
        with self.connection() as conn, conn.cursor() as cur:
            cur.execute("select * from hc.utility_p1_recording_policy where adapter_key='ada-1'")
            policy = cur.fetchone()
            if not policy or policy['policy_version'] != POLICY_VERSION:
                raise RecordingError('A P1 mentési szabály még nem érhető el.', 503)
            cur.execute('''select received_at,recording_mode,policy_revision from hc.utility_p1_sample
                           where adapter_key='ada-1' order by received_at desc,sample_id desc limit 1''')
            latest = cur.fetchone()
        active = latest is not None and latest['recording_mode'] != 'full'
        applied = latest is not None and latest['policy_revision'] == policy['revision'] and active == policy['thinning_enabled']
        return dict(ok=True, thinning_enabled=policy['thinning_enabled'], revision=policy['revision'],
                    policy_version=policy['policy_version'], updated_at=policy['updated_at'].isoformat(),
                    applied=applied, applied_thinning_enabled=active if latest else None,
                    last_sample_at=latest['received_at'].isoformat() if latest else None,
                    rules=RULES, comparison='last_stored_field_value',
                    unlisted_fields='on_change', quarter_boundaries_preserved=True,
                    state_and_quality_changes_preserved=True)

    def update(self, payload):
        if not isinstance(payload, dict) or set(payload) != {'thinning_enabled','revision'} or type(payload['thinning_enabled']) is not bool or type(payload['revision']) is not int or payload['revision'] <= 0:
            raise RecordingError('A kapcsoló logikai értékét és az aktuális szabályverziót add meg.')
        with self.connection() as conn, conn.cursor() as cur:
            cur.execute('''update hc.utility_p1_recording_policy
                           set thinning_enabled=%s,revision=revision+1,updated_at=now()
                           where adapter_key='ada-1' and revision=%s and policy_version=%s returning revision''',
                        (payload['thinning_enabled'],payload['revision'],POLICY_VERSION))
            if not cur.fetchone():
                raise RecordingError('A mentési mód közben megváltozott. Frissítsd az adatokat.', 409)
            conn.commit()
        return self.snapshot()


def register_p1_recording_routes(app, *, get_service):
    from flask import jsonify, request

    def respond(action):
        try:
            response = jsonify(action())
            response.headers['Cache-Control'] = 'no-store'
            return response
        except RecordingError as exc:
            return jsonify(ok=False,error=str(exc)),exc.status
        except Exception:
            # Never include DB driver messages or credentials in the response.
            return jsonify(ok=False,error='A P1 mentési beállítás most nem érhető el.'),503

    @app.get('/api/utility/p1/recording')
    def p1_recording_status():
        return respond(lambda: get_service().snapshot())

    @app.put('/api/utility/p1/recording')
    def p1_recording_update():
        return respond(lambda: get_service().update(request.get_json(silent=True)))
