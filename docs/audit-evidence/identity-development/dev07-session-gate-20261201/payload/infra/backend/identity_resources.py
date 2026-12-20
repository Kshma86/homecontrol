"""Server-owned registry adapter for the first isolated slice.

Production wiring must load these bindings from authoritative domain stores.
No discovery, request-supplied installation, automatic job ownership or DB writes.
"""
from identity_http import Resource, RULES


class SliceResources:
    def __init__(self, installation_id, *, containers, network_targets, devices,
                 season_domains, radiator, jobs):
        self.installation = Resource(installation_id, 'installation')
        self.containers = dict(containers)
        self.network_targets = dict(network_targets)
        self.devices = dict(devices)
        self.season_domains = dict(season_domains)
        self.radiator = radiator
        # job id -> (Resource, owner principal id). Legacy ownerless jobs deny.
        self.jobs = dict(jobs)

    def __call__(self, rule, args, action, actor):
        if rule not in RULES or action not in {v['action'] for v in RULES[rule].values()}:
            return None
        if 'container_key' in args:
            return self.containers.get(args['container_key'])
        if 'target_id' in args:
            return self.network_targets.get(args['target_id'])
        if 'device_id' in args:
            return self.devices.get(args['device_id'])
        if 'domain' in args:
            return self.season_domains.get(args['domain'])
        if 'job_id' in args:
            job = self.jobs.get(args['job_id'])
            return job[0] if job and job[1] == actor.principal_id else None
        if rule.endswith('/radiator-monitor/command'):
            return self.radiator
        return self.installation
