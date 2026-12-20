import hashlib,json
import psycopg
tables=('energy_site_revision','energy_site_sample','energy_site_counter_rollup','energy_site_hour_rollup','utility_p1_sample','utility_p1_provenance')
result={}
with psycopg.connect('postgresql://postgres@127.0.0.1:5432/hc_energy_e2e_test') as conn:
    conn.execute('set transaction isolation level repeatable read,read only')
    for table in tables:
        rows=conn.execute('select to_jsonb(t)::text from hc.'+table+' t order by to_jsonb(t)::text').fetchall()
        result[table]={'rows':len(rows),'sha256':hashlib.sha256(json.dumps(rows,separators=(',',':')).encode()).hexdigest()}
print(json.dumps(result))
