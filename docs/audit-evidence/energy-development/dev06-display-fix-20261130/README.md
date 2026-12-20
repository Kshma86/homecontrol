# DEV-06 – megjelenítési kapcsoló és napi házfogyasztás

2026-11-30, Codex. [PROD-LOG-013](../../../../HC_PRODUCT_READINESS_AUDIT.md#prod-log-013).

Az akkumulátor megjelenítésének bekapcsolása eddig letiltotta a főoldali napi házfogyasztást akkor is, ha a fizikai mérési szerződés igazoltan akkumulátor nélküli volt. A javított modell nem használ böngészős megjelenítési beállítást a számításhoz. A valódi storage-topológia és az ismert tárolós aktuális konfiguráció továbbra is letiltja a nem támogatott napi tárolós házmérleget. A mért nulla megmarad.

**Két fájl változott az előző jelölthöz képest**, backend/API/DB változás nincs. [186 kiválasztott V8-eset](model-v8.json) sikeres: 20 home, 87 power, 79 storage; nulla failure. Ez nem Node/React/build. A korábbi 391 Python-tesztet és teljes frontendválasztást nem futtattuk újra; a backend forrása változatlan. Az éles rendszer változatlan, PV-eredet/fizikai idő és integrációs kapuk nyitottak.

**Ez kis, növekményes patch**, az [előző readiness-csomagra](../dev06-readiness-20261130/README.md). A saját restore helper előbb a hash-ellenőrzött teljes szülőjelöltet állítja vissza, aztán ezt a kétfájlos javítást. Mind a 860 visszaállított fájl hash-e ellenőrzött. A korábbi kumulatív patcheket kézzel nem kell összefűzni.

```bash
cd /srv/docker/homecontrol/docs/audit-evidence/energy-development/dev06-display-fix-20261130
sha256sum --quiet -c SHA256SUMS
python3 -B restore_candidate.py --output /tmp/hc-energy-display-next
```

[Manifest](candidate-manifest.json), [patch](changes.patch), [V8 harness](v8_harness.js), [integritás](final-integrity.json). Végleges visszaállítás: `/tmp/hc-energy-display-fix-release-20261130`. Mind a kilenc korábbi csomag, köztük a szülőcsomag megőrizve; eredeti 785 munkatéri alkalmazás-/tesztfájl változatlan.
