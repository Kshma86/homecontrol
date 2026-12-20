"""Optional independent analytical ledger; no raw packets or credentials stored."""
import json
from uuid import NAMESPACE_URL, uuid5
from datetime import datetime, timezone

from energy_adapters import Reception
from energy_sample_contract import EnergySample
from energy_site_contract import SiteConfiguration
from energy_provenance_storage import require_transaction, ProvenanceConflict


def store_site_samples(cur, configuration, samples, *, aggregate=False):
    require_transaction(cur)
    configuration = SiteConfiguration.parse(configuration.document)
    doc = configuration.document
    busy = False
    if aggregate:
        from energy_site_aggregation import try_aggregation_lock, aggregate_sample
        # A long operator replay must not hold up the MQTT consumer. Preserve
        # the entire packet as raw evidence with NULL processing markers when
        # busy. Readers already reject incomplete streams until ordered replay.
        aggregate = try_aggregation_lock(cur)
        busy = not aggregate
    result = []
    for sample in samples:
        if not isinstance(sample, EnergySample) or sample.configuration_version != doc['revision'] or sample.topology != doc['topology']:
            raise ValueError('Sample/site revision mismatch')
        source = next((s for s in doc['sources'] if s['source_id'] == sample.source_id), None)
        if source is None or sample.device_id != source['device_id'] or sample.measurement_point != source['measurement_point']:
            raise ValueError('Sample is outside the configured measurement point')
        if sample.received_at < datetime.fromisoformat(doc['effective_from'].replace('Z', '+00:00')):
            raise ValueError('Sample predates revision')
        record = sample.as_dict()
        serialized = json.dumps(record, sort_keys=True, separators=(',', ':'), allow_nan=False)
        sample_id = str(uuid5(NAMESPACE_URL, 'hc.energy.site.sample.v1\0'+configuration.digest+'\0'+serialized))
        if busy:
            # Rebuild updates processing markers and holds those row locks until
            # commit. An INSERT conflict on an exact retry could otherwise wait
            # for that unrelated marker update. Immutable evidence can be checked
            # with a plain MVCC read instead; never mark it processed here.
            cur.execute('select sample from hc.energy_site_sample where sample_id=%s::uuid', (sample_id,))
            old = cur.fetchone()
            if old is not None:
                if old[0] != record:
                    raise ProvenanceConflict('Existing site sample differs')
                result.append(sample_id)
                continue
        marker_column = ',rollup_version' if aggregate else ''
        marker_value = ',1' if aggregate else ''
        cur.execute('''insert into hc.energy_site_sample
          (sample_id,revision,configuration_sha256,boundary_id,source_id,metric,received_at,measured_at,sample'''+marker_column+''')
          values(%s::uuid,%s,%s,%s,%s,%s,%s,%s,%s::jsonb'''+marker_value+''')
          on conflict(sample_id) do nothing returning sample_id''',
          (sample_id, doc['revision'], configuration.digest, doc['boundary_id'], sample.source_id,
           sample.metric, sample.received_at, sample.measured_at, serialized))
        inserted = cur.fetchone()
        if inserted is None:
            cur.execute('select sample from hc.energy_site_sample where sample_id=%s::uuid', (sample_id,))
            old = cur.fetchone()
            if old is None or old[0] != record:
                raise ProvenanceConflict('Existing site sample differs')
        if aggregate and inserted is not None:
            aggregate_sample(cur,configuration,sample_id,record)
        result.append(sample_id)
    return result


class EnergySiteRecorder:
    """One short transaction per source packet; no legacy-history dependency.

    Revisions are selected by the original receiver timestamp, not worker time.
    This opt-in stream does not replace the existing P1 thinning/selection path.
    """
    def __init__(self, *, aggregate=False):
        self.aggregate=aggregate

    def persist(self, cur, topic, raw, retained, received_at):
        if retained:
            return 'retained_skipped'
        cur.execute('BEGIN')
        try:
            cur.execute('''select configuration,configuration_sha256 from hc.energy_site_revision
              where effective_from <= %s order by effective_from desc limit 1''',
              (datetime.fromtimestamp(received_at, timezone.utc),))
            row = cur.fetchone()
            if row is None:
                result = 'unconfigured'
            else:
                config = SiteConfiguration.parse(row[0])
                if config.digest != row[1]:
                    raise ValueError('Stored configuration digest mismatch')
                reception = Reception(topic, datetime.fromtimestamp(received_at, timezone.utc), 'energy-site-mqtt-unverified-publisher')
                try:
                    samples = config.adapt(raw, reception)
                except (ValueError, TypeError, UnicodeError, OverflowError):
                    samples = None
                if samples is None:
                    result = 'invalid_skipped'
                elif not samples:
                    result = 'unrelated'
                else:
                    store_site_samples(cur, config, samples, aggregate=self.aggregate)
                    result = 'stored'
            cur.execute('COMMIT')
            return result
        except Exception:
            try:
                cur.execute('ROLLBACK')
            except Exception:
                pass
            raise
