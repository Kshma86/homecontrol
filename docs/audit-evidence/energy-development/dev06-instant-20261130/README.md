# DEV-06 – pillanatnyi mérleg közös fizikai mérési idővel

Dátum: 2026-11-30. Felelős: Codex. Nyilvántartás: [PROD-LOG-010](../../../../HC_PRODUCT_READINESS_AUDIT.md#prod-log-010). Előzmény: [órás történeti csomag](../dev06-aggregate-20261130/README.md), változatlanul megőrizve.

**Állapot: az izolált jelöltben bekötve az explicit power-konfiguráció → legújabb ledger-minták → W-mérleg → olvasó API → főoldali modell út.** A fizikai eredet, idő és topológia hiánya továbbra is ismeretlen eredményt ad. Nincs éles forrás-/konfiguráció-/DB-/konténer-/MQTT-/firmware-változás vagy eszközparancs. DEV-06/EN-02 integrációs és fizikai átvétele nyitott.

## Elkészült

- **Külön pillanatnyi szerződés:** `hc.energy.power.input.v1` W egységgel, közös fizikai UTC-időponttal; backend és frontend azonos szabályokkal számol. Ház = PV + import − export; hálózat = export − import. Nincs kWh/W keverés, időtoleranciából feltételezett szinkron vagy negatív eredmény nullára vágása. Valódi nulla megmarad.
- **Explicit kötések:** opcionális, teljes `power_channels` hármas az immutable site-revízióban. Minden szerep ugyanahhoz a fizikai forráshoz/pontjához kötődik, mint a saját számlálója; helyes irányú W/kW metrika kell. Nincs implicit inverter-/plant-összegzés, eredet-/idő-/hitelesítés-felülírás. A régi konfiguráció digestje és működése megmarad. Új binding csak új, jövőbeli operátori revízióval; a régi parser az új mezőt nem ismeri, vegyesverziós/rollback átvétel szükséges.
- **Korlátos legújabb olvasó:** egy statement/snapshot, három lateral `LIMIT 1` indexprobe a 080 indexén. Legutóbbi fogadási sor, stabil UUID tie-break; rossz/unknown legújabb helyett nem keres régebbi jót. Régi revízió nem keveredik. A query tervét és valós DB-terhelését még mérni kell. Új migráció/backfill nincs.
- **Szigorú minőség és idő:** konfigurált forrás/device/adapter/pont/metrika/irány, eredet, flags, CRC, mérőazonosság, revízió és topológia ellenőrzött. A fizikai mérés legfeljebb 40 s; measured ≤ received ≤ generated, observation/upstream nem helyettesíti a mérést. Három pontosan egyező fizikai időpont kell a házhoz. A két grid bemenet külön közös idővel PV-hiba mellett is számolható. Storage külön modellre vár.
- **API és főoldal:** `GET /api/power-wall/energy-power`, no-store, nincs response cache vagy új író API. `ENERGY_SITE_ENABLED` és `ENERGY_SITE_POWER_ENABLED` együtt szükséges, alapból kikapcsolt; disabled állapotban nincs DB-hívás. A főoldal újraszámol, nem a szerver kész balance-értékét mutatja; a HTTP-kérés kezdete óta eltelt monoton idővel helyben elévít. A battery checkbox csak megjelenítés. A szerveróra milliszekundumos közös reprezentációja külön tesztelt, így a JS dátumfeldolgozás nem töri el az envelope-kötést.

A visszaállított forrásban a részletes szerződés: `docs/energy-power-v1.md`.

## Ellenőrzés a végleges visszaállításból

| Ellenőrzés | Eredmény | Hatókör |
|---|---|---|
| [Offline Python](checks-release/offline-test-summary.json) | **349 teszt, 0 failure/error/skip** | Korábbi 328 + 21 power/config/service/wire eset; socket/DNS és gyermekfolyamat tiltva |
| [V8 modellek](model-v8-release.json) | **182 eset, 0 failure/error/skip** | Korábbi 95 + 79 közös power-referencia + 8 új fogyasztói/óra/hibahatár eset |
| [Python/JS egyezés](python-js-parity-release.json) | **79 power- és 38 energy-referencia** | Mind a 12 power-, illetve 10 kWh-eredménymező összevetve |
| [Pillanatnyi service-payloadok](power-service-fixtures.json) | **14 payload a tényleges frontendmodellben egyező** | Közös idő, nulla, unknown PV/idő, eltérő idő, késő/hibás/missing minta, device-csere, storage, böngészős elévülés, kikapcsolt út, mikroszekundumos szerveróra, aktuális ESP/HA → ledger-határfake → service |
| [Korábbi site-payloadok](site-service-fixtures.json) | **13 payload változatlanul egyező** | Nyers és órás történeti regresszió |
| [Visszaállítás/staging](restoration-and-staging-release.json) | **847 fájl hash-e egyezik** | Deployed pontos; standard csak a két korábbi policy-eltérés |
| [Ingest import](ingest-import-release.json) | **8 tükörmodul egyező és importálható** | Önálló ingest context; nem teljes MQTT/app/image |
| [Éves referencia](capacity-reference.json) | **26277 derived sor, 0 nyers sor betöltése** | Korábbi szintetikus memóriabeli algoritmikus referencia újrafuttatva; nem DB-benchmark |

A [V8 harness](v8_harness.js) ESM/JSON/test/assert és JSON-wire clone adapterrel fut. **Nem Node/HTTP/JSX/React/DOM/Vite build.** A [power fixture-generátor](build_power_fixtures.py) és a korábbi [site-generátor](build_pipeline_fixtures.py) a visszaállított jelölt tényleges service-ét használja. A jelenlegi ESP/HA próba valódi adapterkódot és recordingot hív memóriabeli SQL-határfake-kel, nem PostgreSQL-t.

## Nyitott kapuk

A jelenlegi HA Growatt **origin=unknown, measured_at=null marad**. A pozitív PV/közös fizikai esetek szintetikus referenciák. Azonos timestamp önmagában nem bizonyít eszközök közti hardveres szinkront; valódi provider/protokoll és fizikai átvétel szükséges. A 40 s konzervatív jelölt szabály, eszközönkénti jóváhagyása még nyitott. Valóban eltérő mintavétel esetén a modell helyesen nem számol házfogyasztást.

[Előkészítve, nem futott](integration-tests-prepared.json): **38 provenance/site/aggregációs PG-próba** (13 + 13 + 12, ebből 4 új power readereset), **5 HTTP-próba** (2 új) és **9 site/power rendereset** (3 új). A szigorú runner 20 PG-modult ismer. Valódi 079/080/081 migráció, index/lekérdezési terv, app-jog/atomikusság/konkurencia, vegyes verzió és konfiguráció/feature rollback, rebuild/restore, API/Node/React/build, image-lock és DB-/retenciós kapacitás még szükséges. A [helyi függőségpróba](environment-limitations.json) továbbra sem talál Flask/psycopg3/Node/npm/PostgreSQL/esbuild környezetet; új Docker-próba nem történt.

DEV-06, EN-02, G20/EN-01 és DEV-08/09 nincs lezárva. Következő független fejlesztés: valódi PV-bizonyíték és közös mintavételi szemantika bekötési szerződése, külön tárolómodell; DEV-03 integrációs kapuk a megfelelő laborban.

## Visszaállítás

[Manifest](candidate-manifest.json), [kumulatív patch](changes.patch): **847 jelölt fájl, 89 érintett fájl az eredeti 785 fájlos archívumra**. Korábbi patchek nem alkalmazandók elé. A 785 eredeti munkatéri alkalmazás-/tesztbemenet hash-e változatlan, közös inode nincs, az összes korábbi bizonyítékcsomag megőrizve.

```bash
cd /srv/docker/homecontrol/docs/audit-evidence/energy-development/dev06-instant-20261130
sha256sum --quiet -c SHA256SUMS
python3 -B restore_candidate.py --output /tmp/hc-energy-instant-next
python3 -B verify_candidate.py --source /tmp/hc-energy-instant-next --output /tmp/hc-energy-instant-next-checks
python3 -I -B verify_ingest_import.py --source /tmp/hc-energy-instant-next --output /tmp/hc-energy-instant-next-import.json
python3 -B build_power_fixtures.py /tmp/hc-energy-instant-next /tmp/hc-energy-instant-next-payloads.json
```

Fejlesztési példány: `/tmp/hc-energy-dev06-instant-20261130`; végleges visszaállítás: `/tmp/hc-energy-dev06-instant-release-20261130`. Az ideiglenes példányok eldobhatók, a tartós csomagból újraépíthetők.
