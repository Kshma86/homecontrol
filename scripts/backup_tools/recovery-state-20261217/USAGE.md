# Recovery journal backup release – 2026-12-17

Installed destination: `scripts/backup_tools/recovery-state-20261217`.
The canonical launcher uses this new runtime; old releases remain immutable.
With infra coverage selected, the six external backup/AI journal surfaces are required,
encrypted to the existing native age recipient, and declared by `include_recovery_state`.
Failure to capture/validate any selected state prevents publication.

Restore with `runtime/scripts/recovery_state.py stage-archive ARCHIVE --identity KEY --output PRIVATE_NEW_DIRECTORY --require`.
Only quarantine restoration is implemented: original JSON bytes, absent vs empty surfaces,
failed and pending evidence preserved; 0700 directories and 0600 files. Lease lock files
are counted as auxiliary evidence, never restored or claimed as active locks.
This command verifies the whole archive and component bindings; never writes live queues.
The bootstrap and weekly restore paths stage the component too. Old archives remain legacy
and cannot claim this coverage. DB/config/physical intent reconciliation remains mandatory.
No automatic stack start or journal replay is enabled.

The following is inherited historical rc7 documentation; old release IDs and activation
instructions below are historical and do not activate this release:

# Detached AI plug policy: rc7

Release: `hc-backup-detached-20261214-rc7`. Parent rc6 is unchanged.
The deployed mandatory backend policy is carried byte-for-byte: AI stays offline, the former plug is explicitly detached, router-ftp behavior is retained.
This package is not activated. New destination: `scripts/backup_tools/runtime-detached-20261214`.
The prior activation plan/checks do not authorize this release. Fresh root/idle/recovery checks are required.
Restored DB must contain exactly one explicit NULL `ai_node_power_plug` binding; a missing row may trigger legacy fallback and does not prove detachment.
Use the new handoff policy guard before application workers; no automatic start or DB repair.

The following inherited rc6 behavior remains unchanged:

# Encrypted runtime and volume configurations with MQTT cold-start: rc6

Release: `hc-backup-host-state-20261213-rc6`. Candidate only; no activation is performed by building or verifying this directory. The parent is the checksum-pinned `hc-runtime-configs-locks-20261213-rc4` runtime. Existing schedules, bounded backup locking, retention and deployment restrictions are retained. The host-state CLI binds Docker calls explicitly to the local Unix socket and strips ambient Docker configuration, because the volume mountpoint paths it reads/writes belong to that local engine. Remote contexts are unsupported by this tool.

When `include_docker_volumes=true`, `include_infra=true` is required. After the runtime profile component, the worker verifies the JSON Compose/runtime named-volume bindings, selected configuration path overrides, local Docker volume names/driver/mountpoints and engine/container guards. It captures the independent atomic `config.json` (AI, may contain credentials) and optional `buzzer.json` (Gree), including explicit absence and original file/directory UID/GID/mode. Unknown entries, invalid JSON/preference, links, oversize or drift abort publication. The additional `host-state` component is age encrypted, checksum verified before seal and explicitly covered in the archive and completion receipt. Both raw Restic branches exclude these two volume directories so they cannot become an unreviewed alternate restore source.

The host-state component binds the same selected archive's installation UUID/profile hash/source engine, and a fixed `fresh-empty-v1` MQTT policy. The weekly proof decrypts both configuration components before its existing database probe. Full bootstrap apply requires the host-state component and checks a different target engine, no running containers, local registered empty target volumes and an empty/nonexistent MQTT data directory before image loading or stopping stacks. It never clears a populated target. Apply creates missing named volumes, restores files through the existing journalled engine, applies original file/directory ownership and mode, and prepares empty broker persistence. Raw retained messages, durable sessions and queued commands are not restored. Config/ACL/credentials remain separate required restores; only fresh trusted state/discovery should be republished. DB/client/actuator intents still require reconciliation, so automatic full `--start` is disabled before target mutation.

The host-state resource journal binds the target engine and exact paths, records directory preimages before changing them, and supports explicit `recover-stage`. A separate target lock serializes the whole apply/recovery, including volume creation. File publication loss, directory metadata failure or partial volume creation requires recovery; no automatic replay. Rollback restores file and directory preimages and removes a newly created empty MQTT directory. Empty named volumes and lock scaffolding remain; no volume deletion is performed. A used staging transaction is not reused for another apply: create a fresh validated stage after recovery.

```bash
python3 -B runtime/scripts/host_state.py stage-archive /path/to/selected.tar.gz \
  --identity /separate/operator.agekey --output /private-0700-parent/host-state --require
python3 -B runtime/scripts/host_state.py check-target --plan /private-0700-parent/host-state/plan.json
# Only on the distinct, stopped, empty target, as root:
python3 -B runtime/scripts/host_state.py apply-stage --plan /private-0700-parent/host-state/plan.json
# For an interrupted/failed apply, on that same target:
python3 -B runtime/scripts/host_state.py recover-stage --plan /private-0700-parent/host-state/plan.json
```

The new component has its own coverage; a legacy or volumes-disabled archive can be inspected without claiming it, but cannot satisfy this full apply path. The current host's active backup has not been changed. Separate offhost key custody/recovery, an actual production backup acceptance, current image export, DB/client intent reconciliation and other-host full restoration remain unverified.

Weekly jobs now wait up to 300 seconds for the existing AI/common backup locks, in that order. Queued `--drain` jobs also use a bounded 300-second wait; other direct modes remain nonblocking by default. `--lock-wait-seconds` or `HC_BACKUP_LOCK_WAIT_SECONDS` selects an integer budget from 0 to 900 seconds, shared across both locks. CLI takes precedence. Expiry returns 75 and writes a failed per-run journal with `backup_lock_timeout` (or `backup_lock_busy` for zero budget). SIGINT/SIGTERM while waiting records cancellation and returns 130/143. A waiter never changes the active job's global state or starts a worker/AI action before both locks are held. No worker is replayed after it has started. A per-run lease prevents duplicate deliveries from changing the live journal; abandoned running/waiting identities require reconciliation. Per-run `.lock` files remain as inert lock inodes after completion and must never be removed while a process may hold them.

When `include_infra=true`, the archive worker reconciles the selected mounted configuration paths with the JSON Compose model, captures the shared installation profile, optional radiator binding and Shelly credential, and age-encrypts a dedicated `runtime-configs` component. Missing sources, unknown maintenance mounts, runtime drift, an invalid recipient or failed encryption abort publication. The component has explicit coverage in both archive and completion receipt. `include_infra=false` archives do not claim this coverage and cannot be used for full apply with this candidate.

The source public recipient is `secrets/age-recipient.txt`; only a single native age recipient is supported. Preserve the matching private identity separately. `infra/ssh/homecontrol-secrets-age-key.txt` is excluded from the local archive and both raw Restic source lists. This extension encrypts the new configuration component; it does not claim that every legacy archive member is encrypted.

The weekly selected-archive proof decrypts and validates configurations before its existing DB probe. Its identity defaults to `/srv/docker/homecontrol/infra/ssh/homecontrol-secrets-age-key.txt`, with an explicit `HC_RUNTIME_CONFIG_IDENTITY` override available. A missing/wrong identity fails the proof for newly covered archives. Legacy archive staging may report configuration coverage unavailable; full apply requires the new component.

The packaged bootstrap stages configurations from the exact selected archive, verifies UUID/profile/binding consistency and rejects the source Docker engine or any running target container before loading recovery images or stopping stacks. After project/secrets apply and before DB preparation, it restores the staged configuration files through the journalled restore engine. The file contents, UID/GID and modes are applied together. Recovery restores earlier owners, permissions and contents, or removes newly created files. A separate fresh target and administrative privileges are prerequisites for canonical apply; this candidate is not a full-host acceptance certificate.

Standalone staging, against a selected verified backup:

```bash
mkdir -m 700 /tmp/hc-config-review
python3 -B runtime/scripts/runtime_configs.py stage-archive /path/to/selected.tar.gz \
  --identity /separate/operator.agekey --output /tmp/hc-config-review/files --require
python3 -B runtime/scripts/runtime_configs.py check-target --plan /tmp/hc-config-review/files/plan.json
```

The staged tar contains decrypted credentials: keep the private work tree protected. SHA256 integrity is not a publisher signature. Do not mix unrelated archive/plan files or treat the existing image supplement as proof of DB version compatibility.

Canonical activation has not occurred. The accompanying activation plan pins the existing launcher and the candidate launcher; package installation, idle-job/lock checks, recipient/identity recovery checks and a reviewed activation/rollback procedure are still required. No systemd schedule change is needed for this extension.

Current acceptance covers synthetic configurations, the real packaged Bash/age/tar/checksum pipeline, private file apply/recovery and a socket-free UID/GID laboratory. Docker metadata, remote repository and DB calls are fixture adapters in the corresponding orchestration tests. Full live archive creation, remote production writes, the complete 16-service restore, volume/MQTT state, an empty Docker store and another host remain unverified.
