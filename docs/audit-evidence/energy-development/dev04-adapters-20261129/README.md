# DEV-04 adapterek és DEV-05 tárolási előkészítés

Dátum: 2026-11-29. Felelős: Codex. Nyilvántartás: [PROD-LOG-005](../../../../HC_PRODUCT_READINESS_AUDIT.md#prod-log-005). Előzmény: [PROD-LOG-004 csomagja](../dev02-04-20261129/README.md), változatlanul megőrizve.

A három adapter leképezése elkészült és izoláltan ellenőrzött. Az eredetadatok külön táblájának migrációja és író/olvasó segédfüggvénye is előkészített, de még nincs az ingesthez és a history/szaldó olvasókhoz kötve. Éles alkalmazáskód, konfiguráció, DB, firmware vagy szolgáltatás nem változott.

| Feladat | Eredmény | Állapot |
|---|---|---|
| DEV-04 | P1/ADA/Growatt → közös mintamodell; fogadó oldali kontextus; 26 új adapterteszt | Ellenőrzött az izolált adat-/adapterkontraktus hatókörében |
| DEV-05 | Külön eredettábla, append-only író, tranzakciókövetelmény, idempotencia/ütközés, legacy unknown olvasási szabály; 9 helyi teszt és 6 előkészített PG-teszt | Folyamatban; DB-próba és teljes adatút-bekötés szükséges |
| DEV-03 | Az új eredetmegőrzési PG-modul a szigorú runnerbe felvéve | Továbbra is integrációs ellenőrzésre vár; valódi candidate image és teljes DB/API/frontend futás nincs |

Az új `energy_adapters.py` csak tiszta függvényeket használ. A forráskötés adja az eszközt, adaptert, topicot, topológiát, adatútat, mérési pontot és konfigurációverziót. A `Reception` adja a fogadási időt, retained/replay jelzést, csatornát és az esetleges igazolt publisher-principalt. Ezeket a JSON nem írhatja felül. A subscriber brokerbejelentkezése önmagában **nem bizonyítja a publisher eszközazonosságát**; megfelelő külön bizonyíték nélkül a hitelesítés unknown marad.

P1-nél csak a teljes jelenlegi firmware-eredettuple jelölhet mért eredetet; a CRC továbbra is a reader állítása, külön `crc_evidence` mezővel. Az eredeti OBIS-első szabály és decimális pontosság megmarad; hibás OBIS nem esik vissza egy hihető metrikára. Régi ADA eredete és CRC-je ismeretlen marad. A `SIMULATED-METER` és a szimulációs jelzések kizárnak a mért felhasználásból. A DSMR W/S jelzés UTC-re váltása a megismételt DST-órát külön kezeli; hiányzó mérésidőt nem pótol fogadási idő vagy uptime.

Growattnál a `sample_time` és `meta.observed_at` megfigyelés, a `meta.last_updated` upstream frissítés; egyik sem fizikai mérésidő. Utóbbi külön `upstream_updated_at` mezőben megmarad. A fizikai mérésidő és eredet a jelenlegi payloadból nem bizonyítható. Csak explicit metrika/entity/egység/mérési pont köthető be; nincs plant + inverter összeadás, SOC → energia átalakítás vagy tárolós/ismeretlen topológián inverter output → bizonyított PV átnevezés. Az új referenciaadatok kizárólag szintetikusak.

A `079_energy_p1_provenance.sql` jelölt egy UUID-alapú külön táblát ad az eredeti minták mellé, nem írja át a régi sorokat. Régi ingest továbbra is beszúrhat mérési sort; hiányzó sidecar eredete unknown. Az író ellenőrzi az aktív tranzakciót, nem commitol, azonos ismétlésnél nem duplikál, eltérő bizonyítékkal ütköző UUID-nál hibát ad. Ez **nem bizonyítja önmagában**, hogy a szülősor ugyanabban a tranzakcióban került be: ezt a későbbi ingest-bekötésnek kell biztosítania. Nincs alkalmazásszintű provenance UPDATE/DELETE jog; az FK tiltja az árva eredetsort.

Visszaállított csomagon: **146 teszt, 0 failure, 0 error, 0 skip**. Bontás: 4 forrás-visszaállítási, 14 runner/staging, 17 mintakontraktus, 26 adapter, 9 tárolási határ és 76 meglévő számítási teszt. A verifier tiltja a socket connect/bind/DNS és gyermekfolyamat-indítást. A hat PG-teszt nincs a helyi kiválasztásban: nem PASS, és nem elhallgatott skip. A teljes PG/API/frontend/laborátvétel továbbra is hiányzik. Új Docker/runtime-próba ebben a körben nem történt; a korábbi hozzáférési korlátnak nincs igazolt feloldása.

Megőrzött bizonyíték:

- [candidate-manifest.json](candidate-manifest.json): a 799 jelölt fájl hash-e, a 785 eredeti fájl változatlansága, szülőcsomag és firmware-forrásmegfigyelés.
- [changes.patch](changes.patch): **kumulatív** változás az eredeti 785 fájlos bemenetről, 16 érintett fájllal. A korábbi patchre nem alkalmazandó másodszor.
- [checks-restored/offline-test-summary.json](checks-restored/offline-test-summary.json): végleges 146 teszt és naplók.
- [restoration-and-staging.json](restoration-and-staging.json), [deployed](staging-deployed.json) és [standard](staging-standard.json) staging: visszaállítás/hash-egyezés, SQL-input és kizárólagos policy-eltérés.
- `checks-adapters/` és `checks-storage/`: fejlesztésközi, külön megőrzött futások; a végleges bizonyíték a `checks-restored/`.

Az eredeti, felülvizsgált bemeneti archívum továbbra is a szülőcsomagban van. Új munkapéldány, kizárólag új `/tmp` célba:

```bash
cd /srv/docker/homecontrol/docs/audit-evidence/energy-development/dev04-adapters-20261129
sha256sum --quiet -c SHA256SUMS
python3 -B restore_candidate.py --output /tmp/hc-energy-dev-next-adapters
python3 -B verify_candidate.py --source /tmp/hc-energy-dev-next-adapters --output /tmp/hc-energy-check-next-adapters
```

A restore helper ellenőrzi az eredeti archívum, forráslista, eredeti workspace-helper és az új kumulatív patch hashét. Az eredeti archívumból indul, majd az új patch után mind a 799 jelölt fájl hashét ismét ellenőrzi. A munkapéldány: `/tmp/hc-energy-dev04-adapters-20261129`; a ténylegesen visszaállított és tesztelt példány: `/tmp/hc-energy-dev04-adapters-restored-20261129`. A régi csomaghoz nem nyúltunk.

Következő DEV-05 feladatok, az elkészült jelöltből:

1. A nyers P1-metaadatot normalizálás előtt kell kinyerni. Az új mintafingerprint/UUID-szabálynak az eredetkülönbséget is hordoznia kell: a jelenlegi fingerprint kizárólag érték/invalid mezőkből készül, így azonos érték/idő mellett eredetütközés lehetséges. Ezt ez a leválasztott storage-helper még nem javítja.
2. A provenance-only változás teljes horgonymintát és folytonosságtörést igényelhet; a thinning nem nyelheti el. A pre-transition checkpoint a korábbi csomag eredetét vigye, ne az újét. A szülőminták és sidecarok együtt kerüljenek a meglévő kiválasztási zárral védett tranzakcióba.
3. Az ingest-image-ben elérhető közös, tiszta modulokat és a régi/új ingest közti kompatibilitást ki kell dolgozni; nem importálható hozzá a teljes backend alkalmazás.
4. Az összes history/szaldó olvasó kapjon egységes provenance- és minőségszabályt. Régi unknown adatok esetén a megjelenítés/összesítés minőségjelzése legyen explicit; ne legyen csendes hitelessé emelés vagy történetvesztés.
5. A hat új PG-tesztet és a szükséges meglévő P1 thinning/source/rollback teszteket a DEV-03 izolált laborban ténylegesen futtatni kell. E nélkül nincs G20/EN-01 lezárás vagy migráció/deploy.

A DEV-04 ellenőrzése kizárólag az adat-/adapterkontraktusra vonatkozik; fizikai mérőeredetet, broker-publisherazonosságot vagy üzemi átvételt nem igazol. A rollback ebben a körben a munkapéldány eldobása és újraállítása, mert éles átállás nem történt.
