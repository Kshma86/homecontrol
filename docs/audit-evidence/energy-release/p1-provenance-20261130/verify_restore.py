import hashlib,json
import psycopg
tables=('utility_p1_sample','utility_p1_provenance')
reports=[]
for db in ('hc_energy_e2e_test','hc_p1_restore_test'):
    with psycopg.connect('postgresql://postgres@127.0.0.1/'+db) as conn:
        conn.execute('set transaction isolation level repeatable read,read only')
        rows={}
        for table in tables:
            digest=hashlib.sha256();count=0
            with conn.cursor(name='scan_'+table) as cur:
                cur.execute('select to_jsonb(t)::text from hc.'+table+' t order by sample_id')
                for (row,) in cur:digest.update(row.encode()+b'\n');count+=1
            rows[table]={'rows':count,'sha256':digest.hexdigest()}
        rows['app_append_only']=conn.execute("select has_table_privilege('hc_app','hc.utility_p1_provenance','SELECT,INSERT') and not has_table_privilege('hc_app','hc.utility_p1_provenance','UPDATE,DELETE')").fetchone()[0]
        rows['reader_select_only']=conn.execute("select has_table_privilege('hc_lab','hc.utility_p1_provenance','SELECT') and not has_table_privilege('hc_lab','hc.utility_p1_provenance','INSERT,UPDATE,DELETE')").fetchone()[0]
        rows['unknown_legacy_rows']=conn.execute('select count(*) from hc.utility_p1_sample_with_provenance where provenance_version is null').fetchone()[0]
        reports.append(rows)
assert reports[0]==reports[1],reports
assert reports[0]['app_append_only'] and reports[0]['reader_select_only']
print(json.dumps(dict(ok=True,new_database=True,table_hashes_and_acl=reports[0])))
