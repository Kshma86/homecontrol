from flask import jsonify, request
from utility_service import UtilityError


def register_utility_routes(app, *, get_service, json_ready):
    def respond(action, status=200):
        try:
            response = jsonify(json_ready(action()))
            response.headers['Cache-Control'] = 'no-store'
            return response, status
        except UtilityError as exc:
            return jsonify(ok=False, error=str(exc)), exc.status

    @app.get('/api/utility')
    def utility_snapshot():
        return respond(lambda: get_service().snapshot(request.args.get('period', 'year'), request.args.get('anchor')))

    @app.get('/api/utility/reminders')
    def utility_reminders():
        return respond(lambda: get_service().reminders())

    @app.post('/api/utility/meters')
    def utility_create_meter():
        return respond(lambda: get_service().save_meter(request.get_json(silent=True)), 201)

    @app.put('/api/utility/meters/<int:meter_id>')
    def utility_update_meter(meter_id):
        return respond(lambda: get_service().save_meter(request.get_json(silent=True), meter_id))

    @app.post('/api/utility/meters/<int:meter_id>/readings')
    def utility_create_reading(meter_id):
        return respond(lambda: get_service().save_reading(meter_id, request.get_json(silent=True)), 201)

    @app.put('/api/utility/meters/<int:meter_id>/readings/<int:reading_id>')
    def utility_update_reading(meter_id, reading_id):
        return respond(lambda: get_service().save_reading(meter_id, request.get_json(silent=True), reading_id))

    @app.delete('/api/utility/meters/<int:meter_id>/readings/<int:reading_id>')
    def utility_delete_reading(meter_id, reading_id):
        return respond(lambda: get_service().delete_reading(meter_id, reading_id))
