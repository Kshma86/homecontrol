# DEV-05 – eredetmegőrzés az ingesttől az olvasókig

Dátum: 2026-11-29. Felelős: Codex. Nyilvántartás: [PROD-LOG-006](../../../../HC_PRODUCT_READINESS_AUDIT.md#prod-log-006). Előzmény: [adaptercsomag](../dev04-adapters-20261129/README.md), változatlanul megőrizve.

**Állapot: implementálva az izolált kiadásjelöltben; valódi DB/API/Node/build ellenőrzésre vár.** G20/EN-01 és az éles átvétel nincs lezárva. Az élő HC forrása, DB-je, konfigurációja, konténerei, MQTT-je és firmware-e változatlan; a projektben csak ez a bizonyítékcsomag és az audit frissült.

Az eredet a nyers P1-üzenetből, normalizálás előtt kerül ki. A fingerprint és az UUID új, külön verziózott bemenete már a szűrt eredetrekordot is tartalmazza: azonos érték/idő mellett eltérő valódi/szimulált eredet nem ütközik. Jelszó vagy önbevallott payload-hitelesítés nem kerül a tárolt rekordba és nem módosítja a mintát. A publisher azonossága megfelelő fogadó oldali bizonyíték nélkül unknown.

A mérési sorok és eredetsorok egyetlen adatíró CTE-be kerülnek. A végső visszaadott UUID-k az eredettáblából származnak; sikertelen eredetírásnál az egész SQL-utasításnak vissza kell gördülnie, checkpointtal együtt. Ez a kód felépítéséből következő tranzakciós szerződés; a valódi PostgreSQL-hibainjektálás még nem futott. A kiválasztási zár, korábbi üzenetek kizárása és hiba utáni memóriabeli reset megmarad. Az eredetváltozás teljes horgonymintát és folytonosságtörést okoz; a checkpoint a korábbi tényleges csomag saját eredetét viszi.

A 079-es migráció az eredettábla mellé security-invoker LEFT JOIN nézetet ad. A régi írók/olvasók az eredeti táblával tovább működhetnek, a régi sorokhoz nem készül kitalált eredet. Az új ingest preflightja megköveteli az append-only eredetjogokat; az új olvasók explicit migrációt igényelnek, nem hoznak létre sémát induláskor. A 079 ebben a munkamenetben **nem futott le**.

Az energia-history, a szaldó és a fázisstatisztika közös eredetszabályt használ. Szimulált, becsült, retained/replay, explicit CRC-hibás és ismert hibás/jövőbeli mérésidejű sor nem kerül az összesítésekbe. Az ismeretlen eredetű korábbi számadatok megmaradnak, külön minőségjelzéssel; a régi `SIMULATED-METER` szűrés is megmarad. Az eredet-, forrás- és konfigurációváltás megtöri a számítási folytonosságot. A szaldó minőségjelzése a lekérdezett mintákra/végpontokra korlátozott, nem állít ellenőrzést a teljes év minden soráról. Az ismeretlen fizikai mérésidő külön jelzés; a korábbi receipt-alapú szaldó/fázis módszer nem lesz átnevezve fizikai mérésidőnek. A teljes közös mérleg/lefedettség DEV-06 feladat marad.

Az élő P1 snapshot és minden előzménypont megőrzi az eredetet. A böngésző hideg/delta/fallback adatútja szűrt bizonyítékot visz tovább, nem credentialt. Eredetváltásnál a görbe új szakaszt kezd; a felületek jelzik az ismeretlen/szimulált adatokat és az összesítésekből kizárt mintákat. Az ingest image négy közös, tiszta modult kap; a backend és ingest példányaik bájtra azonosak. Az önálló ingest-környezetből importálás sikeres, a backend alkalmazás importja nélkül. Image-build nem történt.

Ellenőrzések a visszaállított példányon:

| Ellenőrzés | Eredmény | Hatókör |
|---|---|---|
| Python offline tesztek | **207 teszt, 0 failure/error/skip** | 4 workspace + 14 runner/staging + 17 modell + 26 adapter + 9 storage + 13 pipeline + 25 recording/thinning + 14 fázis + 9 élőhistory + 76 korábbi számítás |
| Élőgrafikon modell | **20 eset, 0 failure/error/skip** | V8 tool-evaluator, megőrzött szinkron assert/test kompatibilitási harness; **nem** Node, JSX, React vagy böngészőpróba |
| Visszaállítás és staging | 806 fájl hash-e egyezik | A deployed pontos jelölt; a standard eltérése csak a két korábbi policy-változás |
| Ingest import | Sikeres | Kizárólag a visszaállított ingest build context; nem importál teljes backendet |
| PostgreSQL provenance tesztek | **13 előkészített teszt, nem futott** | Tényleges CTE, rollback, checkpoint, vegyes régi/új írás, nézet, szimuláció és jogosultság |

A Python verifier tiltja a socket connect/bind/DNS és gyermekfolyamat-indítást. Az összes jelölt Python-forrás AST-je érvényes. A V8 harness a meglévő Node-tesztfájl szinkron eseteit futtatta import/export eltávolítással és a használt assert műveletek megfelelőivel. A kanonikus frontendkapu továbbra is az eredeti `node --test` és Vite/React build. Ezek, az API-próbák, a valódi PG-tesztek és az image-átvétel hiányoznak. A helyi PostgreSQL-könyvtárban nincs `postgres`, `initdb` vagy `pg_ctl`; új Docker/runtime-próba nem történt, a korábbi Docker-hozzáférési korlátnak nincs igazolt feloldása.

Megőrzött bizonyíték:

- [candidate-manifest.json](candidate-manifest.json), [changes.patch](changes.patch): **kumulatív** csomag az eredeti 785 fájlos archívumról; 806 jelölt fájl, 40 érintett fájl. Nem a korábbi patchre alkalmazandó.
- [checks-restored/offline-test-summary.json](checks-restored/offline-test-summary.json): a végleges 207 Python-teszt és naplók.
- [live-model-v8-restored.json](live-model-v8-restored.json), [v8_harness.js](v8_harness.js): a végleges 20 modellteszt, forrás- és harness-hash.
- [restoration-and-staging.json](restoration-and-staging.json), [deployed](staging-deployed.json), [standard](staging-standard.json): forrás-, policy- és közösmodul-egyezés.
- [ingest-import-smoke.json](ingest-import-smoke.json): önálló ingest importpróba.
- `checks-initial/`, `checks-complete/`, `live-model-v8-results.json`: fejlesztésközi eredmények; a végleges átvétel a visszaállított csomagon történt.

Visszaállítás új, izolált példányba:

```bash
cd /srv/docker/homecontrol/docs/audit-evidence/energy-development/dev05-pipeline-20261129
sha256sum --quiet -c SHA256SUMS
python3 -B restore_candidate.py --output /tmp/hc-energy-dev-next-pipeline
python3 -B verify_candidate.py --source /tmp/hc-energy-dev-next-pipeline --output /tmp/hc-energy-check-next-pipeline
```

A helper az eredeti bemeneti archívumot a `dev02-04-20261129` csomagból használja, ellenőrzi az archívum/forráslista/helper/patch hashét, majd az új kumulatív patch után az összes jelölt fájlt. Munkapéldány: `/tmp/hc-energy-dev05-pipeline-20261129`; ellenőrzötten visszaállított példány: `/tmp/hc-energy-dev05-pipeline-restored-20261129`. Az eredeti 785 alkalmazás-/tesztbemenet változatlan, nincs közös inode vagy kitalált Git-commit.

Következő kapuk:

1. DEV-03: hozzáférhető és kapacitás alapján elfogadott izolált labor, tényleges candidate image-lock és image-build. A provenance 13, a kiválasztott P1-source és a kapcsolódó PG-tesztek futtatása, különösen sidecar-jog megvonásakor teljes rollback és a checkpoint régi eredetének bizonyítása.
2. API/Node/React/build: a minőségmezők tényleges HTTP-serializációja, szaldó/history/fázis útvonalak, a módosított JSX megjelenítése és az eredeti frontendtesztek. Az offline/V8 eredmény nem helyettesíti ezeket.
3. Vegyes verziók és restore: 079 migráció próba, régi író az új sémán, új író/olvasó, teljes restore/rollback. A bővítő sémát nem kell törölni régi image-re visszaálláskor. Nincs DB-visszatöltés az éles rendszerben.
4. DEV-06 közös fizikai mérleg/lefedettség/topológia referenciaesetei izoláltan folytathatók. G20/EN-01 lezárása és DEV-08/09 élesítés csak a megfelelő teljes kapuk után lehetséges.

A visszaállási út ebben a körben a munkapéldány eldobása és újralétrehozása. Éles rollback nem szükséges, mert nem történt átállás.
