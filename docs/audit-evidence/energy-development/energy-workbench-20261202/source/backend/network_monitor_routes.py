"""Debug network diagnostics and write-only local credential setup."""
from urllib.parse import urlsplit
from flask import jsonify, request


def register_network_monitor_routes(app, get_service):
    @app.after_request
    def network_no_store(response):
        if request.path.startswith('/api/debug/network'):
            response.headers['Cache-Control'] = 'no-store'
        return response

    @app.get('/api/debug/network')
    def network_snapshot():
        try:
            return jsonify(get_service().payload())
        except (OSError, ValueError):
            return jsonify(ok=False, error='A helyi hozzáférési fájl nem olvasható. Ellenőrizd a jogosultságát.'), 503

    @app.get('/api/debug/network/history')
    def network_history():
        try:
            hours = int(request.args.get('hours', '24'))
            before = request.args.get('before')
            return jsonify(get_service().history.payload(hours=hours,
                target=request.args.get('target', 'all'), before=int(before) if before is not None else None))
        except (ValueError, TypeError):
            return jsonify(ok=False, error='Érvénytelen időszak, eszköz vagy lapozás.'), 400

    @app.post('/api/debug/network/retry/<target_id>')
    @app.route('/api/debug/network/credentials/<target_id>', methods=['POST', 'DELETE'])
    def network_credentials(target_id):
        try:
            origin = urlsplit(request.headers.get('Origin', ''))
        except ValueError:
            return jsonify(ok=False, error='Érvénytelen kérési eredet.'), 403
        if origin.scheme not in ('http', 'https') or origin.netloc != request.host:
            return jsonify(ok=False, error='A hozzáférést a HC saját felületén add meg.'), 403
        if request.content_length and request.content_length > 4096:
            return jsonify(ok=False, error='Túl nagy kérés.'), 400
        try:
            if request.path.startswith('/api/debug/network/retry/'):
                result = get_service().retry(target_id)
            else:
                result = (get_service().remove_credentials(target_id) if request.method == 'DELETE' else
                          get_service().save_credentials(target_id, request.get_json(silent=True)))
            response = jsonify(result)
            response.headers['Cache-Control'] = 'no-store'
            return response
        except ValueError as exc:
            return jsonify(ok=False, error=str(exc)), 400
        except OSError:
            return jsonify(ok=False, error='A helyi hozzáférés nem menthető. Ellenőrizd a privát könyvtár jogosultságát.'), 503
