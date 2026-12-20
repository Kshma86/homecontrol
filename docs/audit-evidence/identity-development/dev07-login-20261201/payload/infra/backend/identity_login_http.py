"""Five exact auth endpoints, handled inside the first identity hook.

No CORS/public wildcard, proxy header trust, owner creation or bearer-to-cookie.
All endpoints return here, before legacy startup/capacity/domain handlers.
"""
import hmac
from flask import jsonify, request

from identity_http import COOKIE, set_session_cookie
from identity_login_store import AuthFailure, login_name, password_shape, session_csrf, valid_token
from identity_store import StoreUnavailable, digest

LOGIN_COOKIE = '__Host-hc_login'
AUTH_METHODS = {
    '/api/auth/challenge': 'POST',
    '/api/auth/login': 'POST',
    '/api/auth/session': 'GET',
    '/api/auth/reauthenticate': 'POST',
    '/api/auth/logout': 'POST',
}


class LoginProtocol:
    def __init__(self, store, origin):
        self.store = store
        self.origin = origin

    def register(self, app):
        for path,method in AUTH_METHODS.items():
            endpoint='identity_protocol_'+path.rsplit('/',1)[1]
            # The first hook returns the real response; this handler never runs.
            app.add_url_rule(path,endpoint,lambda:('identity_hook_missing',503),methods=[method],provide_automatic_options=False)

    def handles(self):
        # Also intercept unknown auth namespace paths and wrong methods: deny.
        return request.path=='/api/auth' or request.path.startswith('/api/auth/')

    def dispatch(self):
        def error(status,reason):
            response=jsonify(ok=False,error=reason)
            response.status_code=status
            if status==429:response.headers['Retry-After']='1' if reason=='authentication_busy' else '300'
            return response
        if request.headers.get('Authorization'):
            return error(401,'browser_session_required')
        if AUTH_METHODS.get(request.path)!=request.method:
            return error(403,'auth_route_not_authorized')
        # Fixed origin is checked before this dispatcher by the parent hook.
        if request.method=='POST' and request.headers.get('Origin')!=self.origin:
            return error(403,'origin_required')
        if request.method=='GET' and (
            request.headers.get('Origin') not in (None,self.origin)
            or request.headers.get('Sec-Fetch-Site') in ('cross-site','same-site')):
            return error(403,'origin_required')
        if request.method=='POST':
            if not request.is_json:return error(415,'json_required')
            if request.content_length is None or request.content_length>4096:
                return error(413,'auth_body_too_large')
            # Limit actual bytes as well, even if an unusual WSGI server omits length.
            if len(request.get_data(cache=True))>4096:return error(413,'auth_body_too_large')
            body=request.get_json(silent=True)
            if type(body) is not dict:return error(400,'invalid_auth_request')
        else:body={}
        source=request.remote_addr or 'unknown'
        token=request.cookies.get(COOKIE)
        try:
            if request.path=='/api/auth/challenge':
                if body:return error(400,'invalid_auth_request')
                result=self.store.challenge(source)
                if isinstance(result,AuthFailure):return error(result.status,result.error)
                response=jsonify(ok=True,login_csrf=result.csrf,expires_in=300)
                response.set_cookie(LOGIN_COOKIE,result.cookie,secure=True,httponly=True,samesite='Strict',path='/',max_age=300)
                return response
            if request.path=='/api/auth/login':
                if set(body)!={'username','password'} or not password_shape(body.get('password')):
                    return error(400,'invalid_auth_request')
                try:name=login_name(body['username'])
                except ValueError:return error(400,'invalid_auth_request')
                result=self.store.authenticate(name,body['password'],request.cookies.get(LOGIN_COOKIE),
                    request.headers.get('X-HC-Login-CSRF'),source,old_session=token)
                if isinstance(result,AuthFailure):
                    response=jsonify(ok=False,error=result.error)
                    response.status_code=result.status
                    if result.status==429:
                        response.headers['Retry-After']='1' if result.error=='authentication_busy' else '300'
                else:
                    response=jsonify(ok=True,csrf=result.csrf)
                    set_session_cookie(response,result)
                response.delete_cookie(LOGIN_COOKIE,path='/',secure=True,httponly=True,samesite='Strict')
                return response
            actor=self.store.resolve(token)
            if actor is None or actor.kind!='human':return error(401,'authentication_required')
            csrf=session_csrf(token)
            if not hmac.compare_digest(digest('csrf',csrf),actor.csrf_hash):
                return error(401,'session_protocol_upgrade_required')
            if request.path=='/api/auth/session':
                return jsonify(ok=True,principal_id=actor.principal_id,kind=actor.kind,fresh=actor.fresh,csrf=csrf)
            supplied=request.headers.get('X-HC-CSRF','')
            if not valid_token(supplied,'hcc_') or not hmac.compare_digest(supplied,csrf):
                return error(403,'csrf_required')
            if request.path=='/api/auth/reauthenticate':
                if set(body)!={'password'} or not password_shape(body.get('password')):
                    return error(400,'invalid_auth_request')
                result=self.store.reauthenticate(token,csrf,body['password'],source)
                if isinstance(result,AuthFailure):return error(result.status,result.error)
                response=jsonify(ok=True,csrf=result.csrf)
                set_session_cookie(response,result)
                return response
            if body:return error(400,'invalid_auth_request')
            self.store.logout(token,actor)
            response=jsonify(ok=True)
            response.delete_cookie(COOKIE,path='/',secure=True,httponly=True,samesite='Strict')
            return response
        except StoreUnavailable:
            return error(503,'identity_store_unavailable')
