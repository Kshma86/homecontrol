"""Opt-in Flask API factory. No app import/registration, schema or auth changes.

authorize(contract_id_or_None, action) is a mandatory existing server boundary;
returns a trusted nonempty actor string or None, and must enforce access/CSRF.
Caller data never supplies actor, energy values, price choice defaults or results.
"""
import json
from datetime import datetime,timezone
from flask import Blueprint,jsonify,request
from werkzeug.exceptions import HTTPException
import psycopg
from energy_tariff_model import TariffError
from energy_tariff_store import TariffStoreError,_text,_int
from energy_tariff_p1 import P1TariffError,MAX_ROWS,MAX_PERIOD_SECONDS
from energy_tariff_annual import AnnualError
from energy_tariff_service import fields

MAX_BODY=1_000_000


def cost_workflow(service,catalogue,authorize,*,archives=None):
    if not callable(authorize):raise TypeError('trusted_authorizer_required')
    bp=Blueprint('energy_tariff_cost',__name__)

    @bp.after_request
    def no_store(response):
        response.headers['Cache-Control']='no-store'
        return response

    def actor(contract_id,action):
        if contract_id is not None:_text(contract_id,'contract_id')
        value=authorize(contract_id,action)
        if type(value) is not str or not value.strip():raise TariffStoreError('operator_required',403)
        return value

    def body():
        if request.mimetype!='application/json':raise TariffStoreError('json_content_type_required',415)
        if request.content_length is None or request.content_length>MAX_BODY:raise TariffStoreError('request_size',413)
        def unique(pairs):
            result={}
            for k,v in pairs:
                if k in result:raise ValueError('duplicate_json_key')
                result[k]=v
            return result
        def nonfinite(_):raise ValueError('nonfinite_json')
        try:
            raw=request.stream.read(MAX_BODY+1)
            if len(raw)>MAX_BODY:raise TariffStoreError('request_size',413)
            result=json.loads(raw,object_pairs_hook=unique,parse_constant=nonfinite)
        except (ValueError,UnicodeError,RecursionError):raise TariffStoreError('invalid_json') from None
        if type(result) is not dict:raise TariffStoreError('request_fields')
        return result

    @bp.errorhandler(TariffStoreError)
    def store_error(error):return jsonify(ok=False,error=error.code),error.status

    @bp.errorhandler(TariffError)
    @bp.errorhandler(P1TariffError)
    @bp.errorhandler(AnnualError)
    def model_error(error):
        code=str(error)
        status=409 if code in ('pinned_day_missing','day_reference_mismatch','overlapping_daily_evidence') else 422
        if code=='stored_artifact_integrity_failed':status=500
        return jsonify(ok=False,error=code),status

    @bp.errorhandler(psycopg.Error)
    def database_error(error):
        # Never echo exception/DSN/query text to a browser.
        response=jsonify(ok=False,error='cost_database_unavailable')
        response.status_code=503;response.headers['Retry-After']='1';return response

    @bp.errorhandler(Exception)
    def unexpected(error):
        if isinstance(error,HTTPException):return jsonify(ok=False,error='http_request_error'),error.code
        return jsonify(ok=False,error='cost_internal_error'),500

    @bp.get('/api/utility/energy-cost/capabilities')
    def capabilities():
        actor(None,'read')
        return jsonify(ok=True,schema='hc.energy.cost.capability.v1',available=True,
            input_modes=['raw_p1','daily_artifacts'],raw_max_days=MAX_PERIOD_SECONDS//86400,raw_max_rows=MAX_ROWS,
            daily_max_period_days=366,daily_max_references=367,collection_enabled=False,
            preview_persisted=False,can_issue_energy_commands=False,
            archive_enabled=archives is not None,archive_modes=['daily_artifacts'] if archives is not None else [])

    @bp.get('/api/utility/energy-cost/contracts/<contract_id>')
    def history(contract_id):
        actor(contract_id,'read')
        if set(request.args)-{'limit','before_revision'} or any(len(request.args.getlist(k))!=1 for k in request.args):raise TariffStoreError('query_fields')
        def integer(key,default):
            value=request.args.get(key)
            if value is None:return default
            if not value.isascii() or not value.isdecimal() or len(value)>10:raise TariffStoreError('query_integer')
            return int(value)
        data=service.tariffs.history(contract_id,limit=integer('limit',20),before_revision=integer('before_revision',None))
        return jsonify(ok=True,schema='hc.energy.cost.contract.v1',contract_id=contract_id,history=data,
                       latest=data['snapshots'][0] if data['snapshots'] and 'before_revision' not in request.args else None,
                       is_history_page='before_revision' in request.args,latest_is_automatic_price_selection=False)

    @bp.post('/api/utility/energy-cost/contracts/<contract_id>')
    def save(contract_id):
        trusted_actor=actor(contract_id,'write');data=body()
        fields(data,'expected_revision document reason request_id')
        if type(data['document']) is not dict or data['document'].get('contract_id')!=contract_id:raise TariffStoreError('contract_id_mismatch')
        record=service.tariffs.save(data['expected_revision'],data['document'],actor=trusted_actor,
                                  reason=data['reason'],request_id=data['request_id'])
        return jsonify(ok=True,schema='hc.energy.cost.contract.v1',contract_id=contract_id,snapshot=record)

    @bp.post('/api/utility/energy-cost/contracts/<contract_id>/estimate')
    def estimate(contract_id):
        actor(contract_id,'estimate');data=body()
        preview=service.preview(contract_id,data)
        if archives is not None:
            from energy_tariff_archive import preview_fingerprint
            preview['archive_fingerprint']=preview_fingerprint(preview)
            preview['archive_supported']=preview['mode']=='daily_artifacts'
        return jsonify(ok=True,preview=preview)

    @bp.post('/api/utility/energy-cost/p1-days/catalogue')
    def days():
        actor(None,'catalogue');data=body()
        return jsonify(ok=True,catalogue=catalogue.list(data))

    if archives is not None:
        @bp.post('/api/utility/energy-cost/contracts/<contract_id>/archives')
        def save_archive(contract_id):
            trusted=actor(contract_id,'write')
            return jsonify(ok=True,archive=archives.save(contract_id,body(),actor=trusted))

        @bp.post('/api/utility/energy-cost/contracts/<contract_id>/archives/history')
        def archive_history(contract_id):
            actor(contract_id,'catalogue');data=body();fields(data,'limit before')
            return jsonify(ok=True,history=archives.archives.history(contract_id,limit=data['limit'],before=data['before']))

        @bp.get('/api/utility/energy-cost/contracts/<contract_id>/archives/<result_id>')
        def get_archive(contract_id,result_id):
            actor(contract_id,'read')
            if request.args:raise TariffStoreError('query_fields')
            return jsonify(ok=True,archive=archives.archives.get(contract_id,result_id))

        @bp.post('/api/utility/energy-cost/contracts/<contract_id>/archives/<result_id>/verify')
        def verify_archive(contract_id,result_id):
            actor(contract_id,'estimate');fields(body(),'')
            return jsonify(ok=True,verification=archives.verify(contract_id,result_id))

    return bp
