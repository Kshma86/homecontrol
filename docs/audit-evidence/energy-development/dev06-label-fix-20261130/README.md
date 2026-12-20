# DEV-06 – ismeretlen diagnosztikai kódok címkézése

2026-11-30, Codex. [PROD-LOG-014](../../../../HC_PRODUCT_READINESS_AUDIT.md#prod-log-014).

A diagnosztikai címkekereső az objektum örökölt neveire (`constructor`, `toString`, `__proto__`) szöveg helyett függvényt/objektumot adhatott vissza. Most kizárólag saját, ismert szöveges kódot fogad el; minden más bemenet a magyar ismeretlen-csatorna/eredmény szöveget kapja. Az ellentmondó házmérleg konkrét magyar magyarázata változatlan.

**Két frontend modell-/tesztfájl módosult. 12 célzott V8-teszt és 16 korábbi diagnosztikai payload sikeres.** V8 kompatibilitási harness, nem Node/React/build. Backend/API/DB változás nincs; a korábbi Python- és teljes frontendválasztás nem futott újra. Az éles rendszer változatlan.

Kis növekményes patch az [előző javításra](../dev06-display-fix-20261130/README.md). A helper automatikusan visszaállítja a hash-ellenőrzött szülőláncot, majd ezt a javítást. Mind a 860 forráshash ellenőrzött; a tíz korábbi bizonyítékcsomag és az eredeti 785 alkalmazás-/tesztbemenet változatlan.

```bash
cd /srv/docker/homecontrol/docs/audit-evidence/energy-development/dev06-label-fix-20261130
sha256sum --quiet -c SHA256SUMS
python3 -B restore_candidate.py --output /tmp/hc-energy-label-next
```

[Manifest](candidate-manifest.json), [patch](changes.patch), [tesztek](model-v8.json), [harness](v8_harness.js), [integritás](final-integrity.json). Végleges visszaállítás: `/tmp/hc-energy-label-fix-release-20261130`. Aktuális scope P1 + PV, akkumulátor nincs; valódi PV-eredet/idő és integrációs kapuk nyitottak.
