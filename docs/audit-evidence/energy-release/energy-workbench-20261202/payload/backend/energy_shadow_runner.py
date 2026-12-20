"""Local shadow sessions share the existing supervised power-wall worker."""
from datetime import datetime,timezone
from uuid import uuid4
from energy_consumer_simulation import instant,fingerprint
from energy_manager import advance
from energy_workbench_store import Conflict


class ShadowRunner:
    def __init__(self,connection,drafts,contexts,forecast,events,clock=None):
        self.connection=connection;self.drafts=drafts;self.contexts=contexts;self.forecast=forecast;self.events=events
        self.clock=clock or (lambda:datetime.now(timezone.utc).isoformat())

    def tick(self):
        with self.connection() as conn:
            conn.execute('set transaction read only')
            conn.execute("set local statement_timeout='3s'")
            rows=conn.execute("select distinct on(entity_id) entity_id,document from hc.energy_workbench_event where kind='session' order by entity_id,revision desc limit 1001").fetchall()
        if len(rows)>1000:raise ValueError('shadow_inventory_limit')
        for row in rows:
            session=row['document'];entity=row['entity_id'];now=self.clock()
            if session.get('mode')!='shadow' or session['state'] not in ('planned','shadow_running'):continue
            if session['state']=='planned' and instant(now)<instant(session['start']):continue
            ctx=self.contexts(entity);drafts=self.drafts.history(entity,limit=1)['revisions'];fc=self.forecast()
            profile=ctx.get('profile') or {}
            result=advance(session,ctx,now=now,profile_sha256=fingerprint(drafts[0]['document']) if drafts else None,
                domain_ok=not profile.get('existing_automation') and fingerprint(profile.get('existing_policy',{}))==session['policy_sha256'],
                forecast_valid=not fc['stale'] and instant(fc['valid_until'])>instant(now) and fc['input_sha256']==session['forecast_input_sha256'])
            if result['state']==session['state']:continue
            latest=self.events.history(entity,limit=100)
            head=next((event for event in latest if event['kind']=='session'),None)
            if not head or fingerprint(head['document'])!=fingerprint(session):continue
            try:self.events.append(entity,latest[0]['revision'],'session',result,actor='hc:shadow-worker',request_id=str(uuid4()))
            except Conflict:pass  # Another request advanced the stream; next tick reconciles.
