# DEV-06 – akkumulátor nélküli P1 + PV mérési diagnosztika

Dátum: 2026-11-30. Felelős: Codex. Nyilvántartás: [PROD-LOG-012](../../../../HC_PRODUCT_READINESS_AUDIT.md#prod-log-012). Előzmény: [megőrzött tárolós jelölt](../dev06-storage-20261130/README.md).

**Felhasználói pontosítás: akkumulátor jelenleg nincs; a tárolós bővítés későbbi feladat.** A korábbi kód/csomag megmarad, feature-aktiválás nincs. Az aktuális munka a P1 + PV adatút ellenőrizhetőségét fejleszti.

**Állapot: az izolált jelöltben bekötve a csatornánkénti mérési diagnosztika, olvasó API, igény szerint megnyitható felület és offline operátori ellenőrző CLI.** Nincs éles app/config/DB/konténer/MQTT/firmware-változás vagy eszközparancs. A diagnosztika nem oldja fel az ismeretlen PV-eredetet/fizikai időt, és nem helyettesíti az integrációs vagy fizikai átvételt.

## Elkészült

- **Hat mérési csatorna ellenőrzése:** PV/import/export számláló és teljesítmény külön. Eredet, fizikai idő, forrás/device/adapter/pont/metrika/irány, revízió/topológia/egység, érték, CRC, flags és óra-problémák külön blokkoló kódot kapnak. A jelenlegi HA PV egyszerre jelzi az unknown eredetet és a hiányzó fizikai mérésidőt. Fogadási hitelesítés külön tengely marad.
- **Korlátos legújabb olvasás:** egy SQL-statement/snapshot három vagy hat fix lateral LIMIT 1 probe-bal; nincs történeti nyers scan vagy rossz legújabb helyett korábbi jó kiválasztás. A régi, power binding nélküli konfiguráció három valós probe-ot és három explicit unconfigured power-jelzést ad. Storage profilnál nincs mintalekérdezés; most nem erre készül az ellenőrzés.
- **A meglévő számítás kapuja:** a power-ellenőrzés a tényleges power_balance modellt is használja. Három külön-külön jó minta nem jelent közös fizikai időt vagy ellentmondásmentes házmérleget. A számlálóminták frissessége sem igazol folytonosságot vagy teljes napi lefedettséget. A jelentés nem közöl mérési értéket, nyers packetet, HA-entity/raw meta-adatot, topicot, principal/channel hivatkozást vagy titkot.
- **Olvasó API:** GET `/api/power-wall/energy-readiness`, no-store, nincs cache, írás, új jog vagy migráció. ENERGY_SITE_ENABLED nélkül nincs DB-hívás; a power-feature állapota külön szerepel az adat használhatóságától. A historical_coverage_checked, physical_acceptance_verified és release_verified mező mindig false.
- **Felület:** a Közös energiamérleg kártyán csak a „Mérési ellenőrzés” megnyitásakor indul a 20 s-os lekérdezés. A teljes jelentés 30 s után elévül; az egyes fizikai minták ennél korábban is lejárhatnak. Monoton HTTP-receipt idő, hibás/klónozott payload és receipt-újrafelhasználás ellenőrzött. A JS milliszekundumos dátumkezelése nem olvaszt össze különböző mikroszekundumos fizikai időket.
- **Offline CLI:** `scripts/inspect_energy_readiness.py` felülvizsgált configból és legfeljebb hat normalizált mintasorból mode600 jelentést ír új közvetlen /tmp fájlba. Nincs DB/MQTT/backend-app import vagy SQL. Az offline jelentés nem állít tényleges featureállapotot; runtime_features_checked=false, features és power_api_enabled null. Nem küldi vissza a bemeneti értékeket.

A visszaállított forrásban a részletes szerződés: `docs/energy-readiness-v1.md`.

## Végleges visszaállítás ellenőrzése

| Ellenőrzés | Eredmény | Hatókör |
|---|---|---|
| [Offline Python](checks-release/offline-test-summary.json) | **391 teszt, 0 failure/error/skip** | Korábbi 367 + 24 diagnosztika/óra/IO-határ eset; socket/DNS és gyermekfolyamat tiltva |
| [V8 modellek](model-v8-release.json) | **272 eset, 0 failure/error/skip** | Korábbi 261 + 11 frontenddiagnosztikai eset |
| [Diagnosztikai service-payloadok](readiness-service-fixtures.json) | **16 payload a tényleges frontendmodellben ellenőrizve** | Aktuális ESP/HA unknown PV, szintetikus jó/nullás minta, idő- és eredethibák, stale/retained/source/missing, mikroszekundumos idő, konfiguráció/feature/profil állapot |
| Korábbi [Python/JS modellek](python-js-parity-release.json) | **38 kWh-, 79 power-, 72 storage-referencia egyező** | Megőrzött 10/12/19 eredménymezős regresszió; storage későbbi bővítés |
| Korábbi [történeti](site-service-fixtures.json)/[power](power-service-fixtures.json)/[storage](storage-service-fixtures.json) payloadok | **13 + 14 + 16 egyező** | Korábbi működés megőrzése, nem új fizikai bizonyíték |
| [Visszaállítás/staging](restoration-and-staging-release.json) | **860 fájl hash-e egyezik** | Deployed pontos; standard csak a két korábbi policy-eltérés |
| [Ingest import](ingest-import-release.json) | **8 tükörmodul egyező és importálható** | Önálló ingest context, nem teljes app/image |
| [CLI végrehajtás](offline-cli-execution.json) és [jelentés](offline-cli-report.json) | **Sikeres, mode600, hálózat/child-process tiltva** | Tényleges jelölt CLI, szintetikus aktuális ESP/HA útból normalizált másolat; unknown PV megmarad |
| [Éves referencia](capacity-reference.json) | **26277 derived sor, 0 betöltött nyers sor** | Korábbi szintetikus memóriabeli algoritmikus regresszió; nem DB-terhelési mérés |

A [V8 harness](v8_harness.js) ESM/JSON/test/assert és JSON-wire clone adapterrel fut. **Nem Node/HTTP/JSX/React/DOM/Vite build.** A [diagnosztikai fixture-generátor](build_readiness_fixtures.py) tényleges candidate service-t hív; az eredmény bájtra egyezik a forrásban rögzített frontendfixture-rel. A service SQL-határfake-et használ, nem PostgreSQL-t. A többi fixture-generátor is a végleges visszaállításból futott.

## Nyitott kapuk és környezet

A jelenlegi HA-adatút nem ad igazolt PV-eredetet vagy fizikai mérésidőt. A diagnosztika ezt láthatóvá teszi, nem minősíti át. A számláló- és power-minta használhatósága nem jelenti a fizikai bekötés, közös eszköz-mintavétel, teljes történeti lefedettség vagy kiadás átvételét.

[Előkészítve, nem futott](integration-tests-prepared.json): **45 provenance/site/aggregációs PG-próba** (13 + 20 + 12, ebből 3 új readiness olvasó/latest/readonly eset), **7 HTTP- és 16 site/power/readiness rendereset** (2 új HTTP, 4 új render). Runner 20 PG-modul. Valódi 079/080/081 migráció, jog/atomikusság/konkurencia, indexterv/kapacitás, image/Node/React/build, vegyes verzió és restore még szükséges.

Új helyi olvasó felmérés: Flask/psycopg3 és Node/npm/PostgreSQL-server/esbuild nincs a vizsgált Python/PATH környezetben. A `/usr/lib/postgresql/14` könyvtárban **klienseszközök** találhatók, nem postgres/initdb/pg_ctl szerverbinárisok; ettől nem jött létre futtatható eldobható DB-labor. Új Docker-kapcsolati próba, telepítés, csomagletöltés vagy production szolgáltatásindítás nem történt. [Korlátok](environment-limitations.json).

Az akkumulátoros kWh/származás fejlesztése most későbbre tett bővítés. Következő a P1/PV valós eredet-/idő-bizonyítékát szolgáltató adapter/bekötési szerződés és a megfelelő DEV-03 integrációs labor. DEV-06/EN-02/G20/EN-01, DEV-08/09 nincs lezárva.

## Visszaállítás

[Manifest](candidate-manifest.json), [kumulatív patch](changes.patch): **860 jelölt fájl, 102 érintett fájl az eredeti 785 fájlos archívumra**. Korábbi patchek nem alkalmazandók elé. A 785 eredeti alkalmazás-/tesztbemenet hash-e változatlan, közös inode nincs; nyolc korábbi bizonyítékcsomag megőrizve.

```bash
cd /srv/docker/homecontrol/docs/audit-evidence/energy-development/dev06-readiness-20261130
sha256sum --quiet -c SHA256SUMS
python3 -B restore_candidate.py --output /tmp/hc-energy-readiness-next
python3 -B verify_candidate.py --source /tmp/hc-energy-readiness-next --output /tmp/hc-energy-readiness-next-checks
python3 -I -B verify_ingest_import.py --source /tmp/hc-energy-readiness-next --output /tmp/hc-energy-readiness-next-import.json
python3 -B build_readiness_fixtures.py /tmp/hc-energy-readiness-next /tmp/hc-energy-readiness-next-payloads.json
```

Fejlesztési példány: `/tmp/hc-energy-dev06-readiness-20261130`; végleges visszaállítás: `/tmp/hc-energy-dev06-readiness-release-20261130`. Ideiglenes példányok eldobhatók, a tartós csomagból újraépíthetők.
