"""Manual day collection; use `plan` before explicit `apply --accept-write`.

Apply alone reads ENERGY_TARIFF_COLLECTOR_DSN. Dedicated restricted
hc_energy_materializer role required by the existing DatabaseService guard.
"""
import argparse
import json
import os
import sys
from psycopg.rows import dict_row
from database_service import DatabaseService
from energy_tariff_annual_store import P1DayArtifacts, P1DayCollector
from energy_tariff_collection import DayCollection
from energy_tariff_annual import AnnualError
from energy_tariff_model import TariffError


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['plan','apply'])
    p.add_argument('--source',required=True);p.add_argument('--start',required=True);p.add_argument('--end',required=True)
    p.add_argument('--plan-sha256');p.add_argument('--accept-write',action='store_true')
    a=p.parse_args(argv)
    try:
        collection=DayCollection(None,None)
        planned=collection.plan(a.source,a.start,a.end)
        if a.action=='plan':result=dict(ok=True,**planned)
        else:
            if not a.accept_write or a.plan_sha256!=planned['plan_sha256']:
                raise AnnualError('collection_write_acceptance_and_plan_required')
            dsn=os.environ.get('ENERGY_TARIFF_COLLECTOR_DSN')
            if not dsn:raise AnnualError('collector_dsn_required')
            db=DatabaseService(dsn,expected_role='hc_energy_materializer')
            connection=lambda:db.conn(dict_row)
            result=DayCollection(P1DayCollector(connection),P1DayArtifacts(connection)).apply(
                a.source,a.start,a.end,a.plan_sha256)
    except (AnnualError,TariffError) as error:
        result=dict(ok=False,error=str(error),production_changed=False)
    except Exception:
        result=dict(ok=False,error='collection_unavailable')
    print(json.dumps(result));return 0 if result['ok'] else 1


if __name__=='__main__':sys.exit(main())
