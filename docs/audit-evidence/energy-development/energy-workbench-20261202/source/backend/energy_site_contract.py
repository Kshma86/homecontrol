"""Operator-owned immutable site revisions. A binding never upgrades evidence."""
import hashlib
import json
import re
from dataclasses import dataclass

from energy_adapters import SourceBinding, GrowattMetric, adapt_esp, adapt_ada, adapt_growatt, P1_METRICS
from energy_sample_contract import utc, DataPath, TOPOLOGIES
from p1_contract import TOPIC_SOURCE, ESP_TOPIC

ROLES = {'production': 'generation', 'grid_import': 'import', 'grid_export': 'export'}
STORAGE_ROLES = {'battery_charge': 'charge', 'battery_discharge': 'discharge'}


def exact(value, keys):
    if not isinstance(value, dict) or set(value) != set(keys):
        raise ValueError('Unexpected site configuration fields')


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.:/-]{0,159}', value):
        raise ValueError('Invalid site identifier')
    if value in ('unknown', 'unconfigured'):
        raise ValueError('Explicit configured identifier required')
    return value


@dataclass(frozen=True)
class SiteConfiguration:
    canonical: str

    @classmethod
    def parse(cls, document):
        required = ('schema', 'revision', 'effective_from', 'boundary_id', 'topology', 'sources', 'channels')
        exact(document, required + tuple(k for k in ('power_channels','storage') if isinstance(document,dict) and k in document))
        if document['schema'] != 'hc.energy.site.v1' or not isinstance(document['topology'], str) or document['topology'] not in TOPOLOGIES:
            raise ValueError('Unsupported site configuration')
        for key in ('revision', 'boundary_id'):
            identifier(document[key])
        utc(document['effective_from'])
        if not isinstance(document['sources'], list) or not 1 <= len(document['sources']) <= 8:
            raise ValueError('One to eight explicit sources required')
        sources, topics, metrics_by_source = {}, {}, {}
        topic_metrics = {}
        for source in document['sources']:
            exact(source, ('source_id', 'device_id', 'adapter', 'topic', 'measurement_point', 'data_path', 'metrics'))
            for key in ('source_id', 'device_id', 'measurement_point'):
                identifier(source[key])
            if not isinstance(source['topic'], str) or not 1 <= len(source['topic']) <= 160 or any(c in source['topic'] for c in ('+', '#', '\x00')):
                raise ValueError('An exact receiver topic is required')
            if source['source_id'] in sources:
                raise ValueError('Duplicate source')
            previous_adapter = topics.get(source['topic'])
            if previous_adapter is not None and (previous_adapter != 'growatt' or source['adapter'] != 'growatt'):
                raise ValueError('Only explicit disjoint HA bindings may share one snapshot topic')
            DataPath(source['data_path'])
            adapter = source['adapter']
            if adapter in ('esp', 'ada'):
                if source['topic'] not in TOPIC_SOURCE or (adapter == 'esp') != (source['topic'] == ESP_TOPIC):
                    raise ValueError('P1 adapter/topic mismatch')
                if source['source_id'] != TOPIC_SOURCE[source['topic']] or source['metrics'] != []:
                    raise ValueError('P1 metric and source identity are fixed by the adapter')
                specs = {key: (kind, direction, unit) for key, _, kind, direction, unit in P1_METRICS}
            elif adapter == 'growatt':
                if source['topic'] != 'homecontrol/tele/growatt/cloud' or not isinstance(source['metrics'], list) or not 1 <= len(source['metrics']) <= 16:
                    raise ValueError('Explicit current HA Growatt source and metrics required')
                specs, entities, keys = {}, set(), set()
                claimed = topic_metrics.setdefault(source['topic'], {'keys':set(),'entities':set()})
                for spec in source['metrics']:
                    exact(spec, ('key', 'entity_id', 'metric', 'kind', 'direction', 'unit', 'measurement_point', 'method'))
                    metric = GrowattMetric(**spec)
                    if (metric.metric in specs or metric.key in keys or metric.entity_id in entities
                        or metric.key in claimed['keys'] or metric.entity_id in claimed['entities']):
                        raise ValueError('Duplicate metric, HA entity or payload key')
                    if metric.measurement_point != source['measurement_point']:
                        raise ValueError('One physical point per configured source')
                    specs[metric.metric] = (metric.kind, metric.direction, metric.unit)
                    entities.add(metric.entity_id); keys.add(metric.key)
                    claimed['keys'].add(metric.key); claimed['entities'].add(metric.entity_id)
            else:
                raise ValueError('Unsupported source adapter')
            sources[source['source_id']] = source
            topics[source['topic']] = source['adapter']; metrics_by_source[source['source_id']] = specs
        exact(document['channels'], ROLES)
        for role, channel in document['channels'].items():
            exact(channel, ('source_id', 'metric'))
            identifier(channel['source_id']); identifier(channel['metric'])
            if metrics_by_source.get(channel['source_id'], {}).get(channel['metric']) != ('energy_counter', ROLES[role], 'kWh'):
                raise ValueError('Balance channel must identify one correctly directed kWh counter')
        channels = document['channels']
        if channels['grid_import']['source_id'] != channels['grid_export']['source_id']:
            raise ValueError('Grid exchange must use the same configured physical meter')
        if channels['production']['source_id'] == channels['grid_import']['source_id']:
            raise ValueError('PV and grid require distinct configured measurement points')
        if sources[channels['production']['source_id']]['measurement_point'] == sources[channels['grid_import']['source_id']]['measurement_point']:
            raise ValueError('PV and grid cannot name the same physical measurement point')
        if 'power_channels' in document:
            exact(document['power_channels'], ROLES)
            for role, channel in document['power_channels'].items():
                exact(channel, ('source_id', 'metric'))
                identifier(channel['source_id']); identifier(channel['metric'])
                spec = metrics_by_source.get(channel['source_id'], {}).get(channel['metric'])
                if spec not in (('power', ROLES[role], 'W'), ('power', ROLES[role], 'kW')):
                    raise ValueError('Power channel requires one correctly directed W/kW measurement')
                if channel['source_id'] != channels[role]['source_id']:
                    raise ValueError('Power and energy must bind the same physical source for each role')
        if 'storage' in document:
            storage = document['storage']
            exact(storage, ('schema','model','power_channels'))
            if (document['topology'] != 'storage' or 'power_channels' not in document
                or storage['schema'] != 'hc.energy.storage.ac.v1' or storage['model'] != 'ac_separate_converter'):
                raise ValueError('Storage v1 requires explicit separate AC converter and full power bindings')
            exact(storage['power_channels'], STORAGE_ROLES)
            for role,channel in storage['power_channels'].items():
                exact(channel, ('source_id','metric'))
                identifier(channel['source_id']); identifier(channel['metric'])
                spec = metrics_by_source.get(channel['source_id'], {}).get(channel['metric'])
                if spec not in (('power',STORAGE_ROLES[role],'W'),('power',STORAGE_ROLES[role],'kW')):
                    raise ValueError('Storage requires separate directed AC charge/discharge power')
            charge,discharge = (storage['power_channels'][role] for role in STORAGE_ROLES)
            if charge['source_id'] != discharge['source_id'] or charge['metric'] == discharge['metric']:
                raise ValueError('Charge/discharge must identify one bidirectional physical port')
            battery = sources[charge['source_id']]
            for role in ('production','grid_import'):
                other = sources[channels[role]['source_id']]
                if any(battery[key] == other[key] for key in ('source_id','device_id','measurement_point')):
                    raise ValueError('Separate AC storage must not alias PV or grid converter/point')
        # JSON copy prevents later caller mutation; unknown keys/credentials are rejected.
        return cls(json.dumps(document, sort_keys=True, separators=(',', ':'), allow_nan=False))

    @property
    def document(self):
        return json.loads(self.canonical)

    @property
    def digest(self):
        return hashlib.sha256(self.canonical.encode()).hexdigest()

    def adapt(self, raw, reception):
        doc = self.document
        if reception.received_at < utc(doc['effective_from']):
            raise ValueError('Queued sample predates site revision')
        selected = [source for source in doc['sources'] if source['topic'] == reception.topic]
        samples = []
        for source in selected:
            binding = SourceBinding(source['source_id'], source['device_id'], 'site-'+source['adapter'],
                source['topic'], source['measurement_point'], doc['revision'], doc['topology'], DataPath(source['data_path']))
            if source['adapter'] == 'growatt':
                samples.extend(adapt_growatt(raw, binding=binding, reception=reception,
                    metrics=tuple(GrowattMetric(**m) for m in source['metrics'])))
            else:
                samples.extend((adapt_esp if source['adapter'] == 'esp' else adapt_ada)(raw, binding=binding, reception=reception))
        return tuple(samples)
