"""Isolated lifecycle protocol; only exact routes augment the five login routes."""
import hmac
from flask import jsonify, request

from identity_http import COOKIE, set_session_cookie
from identity_login_http import LOGIN_COOKIE, LoginProtocol
from identity_login_store import AuthFailure, session_csrf, valid_token
from identity_store import IssuedSession, StoreUnavailable

LIFECYCLE_METHODS={
 '/api/auth/sessions':{'GET'},
 '/api/auth/sessions/revoke':{'POST'},
 '/api/auth/password':{'POST'},
 '/api/auth/invitations':{'GET','POST'},
 '/api/auth/invitations/revoke':{'POST'},
 '/api/auth/invitations/accept':{'POST'},
 '/api/auth/users/disable':{'POST'},
}


class LifecycleProtocol(LoginProtocol):
    def register(self,app):
        super().register(app)
        for i,(path,methods) in enumerate(LIFECYCLE_METHODS.items()):
            app.add_url_rule(path,'identity_lifecycle_'+str(i),lambda:('identity_hook_missing',503),
                             methods=sorted(methods),provide_automatic_options=False)

    def dispatch(self):
        if request.path not in LIFECYCLE_METHODS:return super().dispatch()
        def error(status,reason):
            response=jsonify(ok=False,error=reason)
            response.status_code=status
            if status==429:response.headers['Retry-After']='1' if reason in ('authentication_busy','identity_busy') else '300'
            return response
        if request.headers.get('Authorization'):return error(401,'browser_session_required')
        if request.method not in LIFECYCLE_METHODS[request.path]:return error(403,'auth_route_not_authorized')
        if request.method=='GET':
            if (request.headers.get('Origin') not in (None,self.origin)
                or request.headers.get('Sec-Fetch-Site') in ('same-site','cross-site')):return error(403,'origin_required')
            body={}
        else:
            if request.headers.get('Origin')!=self.origin:return error(403,'origin_required')
            if not request.is_json:return error(415,'json_required')
            if request.content_length is None or request.content_length>4096:return error(413,'auth_body_too_large')
            if len(request.get_data(cache=True))>4096:return error(413,'auth_body_too_large')
            try:body=request.get_json(silent=True)
            except (ValueError,RecursionError):return error(400,'invalid_auth_request')
            if type(body) is not dict:return error(400,'invalid_auth_request')
        token=request.cookies.get(COOKIE)
        csrf=request.headers.get('X-HC-CSRF','')
        source=request.remote_addr or 'unknown'
        try:
            if request.path=='/api/auth/invitations/accept':
                if token:return error(409,'logout_before_enrollment')
                if set(body)!={'token','username','password'}:return error(400,'invalid_auth_request')
                result=self.store.accept_invitation(body['token'],body['username'],body['password'],
                    request.cookies.get(LOGIN_COOKIE),request.headers.get('X-HC-Login-CSRF'),source)
                if isinstance(result,AuthFailure):response=error(result.status,result.error)
                else:
                    response=jsonify(result)
                    response.status_code=201
                response.delete_cookie(LOGIN_COOKIE,path='/',secure=True,httponly=True,samesite='Strict')
                return response
            actor=self.store.resolve(token)
            if actor is None or actor.kind!='human':return error(401,'authentication_required')
            if request.method!='GET' and (not valid_token(csrf,'hcc_') or not hmac.compare_digest(csrf,session_csrf(token))):
                return error(403,'csrf_required')
            path=request.path
            if path=='/api/auth/sessions':result=self.store.list_sessions(token)
            elif path=='/api/auth/sessions/revoke':
                if set(body)=={'session_id'}:
                    result=self.store.revoke_sessions(token,csrf,session_id=body['session_id'])
                elif set(body)=={'others'} and body['others'] is True:
                    result=self.store.revoke_sessions(token,csrf,others=True)
                else:return error(400,'invalid_auth_request')
            elif path=='/api/auth/password':
                if set(body)!={'current_password','new_password'}:return error(400,'invalid_auth_request')
                result=self.store.change_password(token,csrf,body['current_password'],body['new_password'],source)
            elif path=='/api/auth/invitations' and request.method=='GET':result=self.store.list_invitations(token)
            elif path=='/api/auth/invitations':
                if set(body)!={'role','scope','actions','duration_seconds'}:return error(400,'invalid_auth_request')
                result=self.store.create_invitation(token,csrf,body['role'],body['scope'],body['actions'],body['duration_seconds'])
            elif path=='/api/auth/invitations/revoke':
                if set(body)!={'invitation_id'}:return error(400,'invalid_auth_request')
                result=self.store.revoke_invitation(token,csrf,body['invitation_id'])
            else:
                if set(body)!={'principal_id'}:return error(400,'invalid_auth_request')
                result=self.store.disable_user(token,csrf,body['principal_id'])
            if isinstance(result,AuthFailure):return error(result.status,result.error)
            if isinstance(result,IssuedSession):
                response=jsonify(ok=True,csrf=result.csrf)
                set_session_cookie(response,result)
                return response
            from identity_lifecycle_store import InvitationIssued
            if isinstance(result,InvitationIssued):
                response=jsonify(ok=True,id=result.id,token=result.token)
                response.status_code=201
                return response
            if isinstance(result,list):return jsonify(ok=True,items=result)
            response=jsonify(result)
            if result.get('current_revoked'):
                response.delete_cookie(COOKIE,path='/',secure=True,httponly=True,samesite='Strict')
            return response
        except StoreUnavailable:return error(503,'identity_store_unavailable')
