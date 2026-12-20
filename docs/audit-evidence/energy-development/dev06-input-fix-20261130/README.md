# DEV-06 – offline diagnosztikai bemenetek ellenőrzése

2026-11-30, Codex. [PROD-LOG-015](../../../../HC_PRODUCT_READINESS_AUDIT.md#prod-log-015).

A jelentéskészítő CLI most ugyanazon megnyitott fájlleírón ellenőrzi a fájltípust/méretet és olvassa a JSON-t. Legfeljebb limit+1 bájtot kér; a méretellenőrzés után növő fájl sem kerülhet korlátlanul memóriába. A végső symlink és a nem reguláris fájl tiltott, FIFO megnyitása nem vár íróra. A fájlleíró hibánál is bezárul.

A mintasorok pontos role/kind/sample borítékot, szöveges szerepet/típust és null vagy objektum mintát igényelnek. Hibás JSON, duplikált/hiányos probe, időpont vagy konfiguráció 2-es CLI kilépési kódot és rövid hibát ad; nincs traceback, új jelentés vagy bemeneti tartalom visszaírása. A szabályos boríték hibás mérési mintája továbbra is invalid_sample diagnózisként ellenőrizhető. A normál offline jelentés, mode600 és a nem igazolt fizikai/release státusz megmarad.

**396 kiválasztott offline Python-teszt sikeres, 0 failure/error/skip**, a végleges visszaállításból; socket/DNS és gyermekfolyamat tiltva. Az 5 új eset a növekvő fájlt, nem reguláris inputot, borítékhibákat, kontrollált CLI hibákat és hibás mérés diagnosztizálhatóságát ellenőrzi. [Jelentés](checks-release/offline-test-summary.json).

**Három fájl változott:** offline CLI, Python-teszt és dokumentáció. Az alkalmazás backendje, frontend és DB változatlan; V8/Node/HTTP/React/build/PG nem futott újra. A korábbi frontend- és integrációs bizonyítékok/korlátok megmaradnak. Az éles rendszer változatlan; aktuális scope P1 + PV akkumulátor nélkül. Valódi PV-eredet/fizikai idő és DEV-03 átvételi kapuk nyitottak.

Kis növekményes patch az [előző javításra](../dev06-label-fix-20261130/README.md). A helper automatikusan visszaállítja a hash-ellenőrzött szülőláncot, majd ezt a javítást. Mind a 860 forráshash egyezik, a 11 korábbi csomag és az eredeti 785 alkalmazás-/tesztbemenet változatlan.

```bash
cd /srv/docker/homecontrol/docs/audit-evidence/energy-development/dev06-input-fix-20261130
sha256sum --quiet -c SHA256SUMS
python3 -B restore_candidate.py --output /tmp/hc-energy-input-next
python3 -B verify_candidate.py --source /tmp/hc-energy-input-next --output /tmp/hc-energy-input-next-checks
```

[Manifest](candidate-manifest.json), [patch](changes.patch), [integritás](final-integrity.json). Végleges visszaállítás: `/tmp/hc-energy-input-fix-release-20261130`.
