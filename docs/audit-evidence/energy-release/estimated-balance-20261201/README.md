# Jelölt, becsült közös energiamérleg – 2026-12-01

A felhasználó döntése: „Jelölt becsült mérleg most; a szigorú fizikai ellenőrzés maradjon meg.” A Grott előtti negyedik pont külön, opt-in megfigyelési mérleget kap. Az első három pont korábbi átvétele: [üzemi bizonyíték](../energy-operations-20261201/README.md). Ez nem zárja le a teljes EN-01/02 termékkövetelményt vagy a teljes nap-/elszámolási időszak átvételét.

## Eredmény

Új, csak GET `/api/power-wall/energy-monitor`, külön `hc.energy.monitor.balance.v1` szerződéssel. A napi legutóbbi folyamatos közös megfigyelési szakasz becsült házfogyasztása, saját felhasználás, arányok és hálózati egyenleg jelenik meg. A kártyán és a grafikon házfogyasztásán is saját időszak és „≈”, „becsült / részleges” jelzés van. A grafikon fogyasztókapcsolói nem változtatják a mérleget. Az igazolt fizikai modell és diagnosztika külön lenyitható részen megmarad.

A konfiguráció külön operátori payload: `payload/energy_monitor_config.json`, a backendimage `/app/energy_monitor_config.json` fájlja. Alapesetben nincs ilyen fájl, a funkció disabled. Az explicit opt-in a meglévő ESP-P1 forrást és egyetlen Growatt invertert köti össze, akkumulátor nélküli topológiával. A termékkód nem tartalmaz háztartásspecifikus entity-ID-t. A helyi beállítás becslési feltevés, nem igazolt fizikai mérési határ. Nincs új HTTP-konfigurálási/írási lehetőség.

## Számítás és korlát

Kizárólag közös időintervallumra: ház = inverter AC-termelés + import − export. P1 kumulatív irányszámlálók és a Growatt `lifetime_energy_kwh` számláló; nincs plant/inverter duplikáció vagy napi nullázási hiba. Mindkét forrásnál egységesen a HC fogadási/megfigyelési idő szolgál becslési alapul. A felhős PV eredete és fizikai mérésideje továbbra is unknown; az API ezt nem nevezi át mért/physical bizonyítéknak.

Lineáris intervallummetszet, ténylegesen lefedett legutóbbi folyamatos szakasz; az eltérő lefedettségű napi részösszegek közvetlen kivonása tilos. P1 full legfeljebb 60 s, thinned/checkpoint legfeljebb 360 s; Growatt legfeljebb 7200 s a meglévő megfigyelési számlálóúttal összhangban. Ismert nulla megmarad; hiányzó irány nem nulla. Rés, reset, forrás/config/azonosságváltás, hibás számláló vagy retained/replay/szimulált minta megszakítja a folytonosságot. P1 measured eredet kell, CRC-hiba és 60 s-nál nagyobb pozitív óraeltérés kizárt. `SIMULATED-METER` külön is kizárt. Sparse P1-mezők és checkpointok támogatottak.

Negatív házérték nem lesz nullára vágva, az ellentmondásos házmérleg nem elérhető. Ellentmondásos önfogyasztásnál nincs kitalált arány; nulla nevezőnél nincs százalék. Az API napi, legfeljebb 100001 sor/forrás olvasással; a limit túllépésekor nincs csonkolt mérleg. A felület 3 percnél régebben generált választ nem mutat számként; a kétóránál régebbi közös szakaszt külön jelzi. A szakasz nem teljes napi, havi, éves vagy elszámolási eredmény.

A szigorú `energy_balance`, `EnergySample`, `energy_counter`, fizikai site/power/aggregáció/storage kapuk változatlanok, mind a négy site-flag off marad. Nincs nyers idő-/eredetátírás, DB-migráció, ingest/poller-módosítás vagy Grott-munka.

## Ellenőrzés

- 317 célzott backendteszt, a tényleges kiadási backendimage moduljaival is; 0 failure/error/skip.
- 575 frontendteszt és production Vite-build; 0 failure/skip.
- 10 helper-/szemantikai átvételi teszt: kétimage-promóció, mentés, rollback, konkurens módosítás megőrzése, rossz HTTP200-adatok visszautasítása, nullaérték.
- Valódi adatokon időkorlátos, csak olvasó DB-tranzakciós jelöltpróba: [eredmény](candidate-real-observation.json). Nyers minták/credentialök nem kerülnek bizonyítékba.
- Asztali 1440 és mobil 390 px Chromium-jelöltpróba, külön becslés/időszak, változatlan kapcsolófüggetlen házmérleg, megmaradó strict diagnosztika, nincs JS-hiba vagy kártyakilógás. A jelölt statikus buildet és valódi adatokból számolt monitorválaszt injektálja; a többi GET a meglévő éles API. **Ez előzetes jelöltpróba, nem éles átvétel.** Az ismert, független `/api/ai/status` 503 szerepel; minden író kérés tiltott.
- Nyolc backendforrás-/config-hash és mind a 76 frontendfájl tényleges image-tartalma egyezik. A két image Config és előzményrétegei változatlanok.
- 867 forráshash, kilenc új/módosult forrás/teszt payload. Az eredeti 785 munkatéri alkalmazás-/tesztfájl változatlan.

## Engedélyezett élesítés

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/estimated-balance-20261201/release.py deploy --accept-maintenance-window
```

A korábban ellenőrzött, checksumolt [Utility engine](../utility-clock-20261201/release.py) mentési/promóciós/rollback műveleteit használja. Friss teljes preflight, védett Compose-env egyezés, baseline konténer/image/forrás/health és nyugalmi kapu szükséges. A helper rootot igényel a védett env és root-only mentés miatt. Csak két Compose-image-mező változik; csak backend/frontend indul újra, no-deps/no-build/pull-never módon. Kb. 1–2 perc backend/felületi megszakítás lehetséges, visszaállás hosszabbíthatja. Az ingest folyamatosan fut.

Az átvétel a működő napi P1-szaldót, fázisadatokat és két P1-görbét is ellenőrzi. Az új monitornál a HTTP200 mellett tényleges véges házérték, egyező számlálóképlet, közös részidőszak és explicit becsült/nem-fizikai jelzés kell. A három strict API disabled marad. A wrapper nem lazítja az engine környezet-/mount-/runtime-összehasonlítását. Indulási/szemantikai hibánál az előző két image és a Compose visszaállítását kísérli meg.

Állapot/mentés: `maintenance/estimated-balance-20261201-state` root-only. Kézi rollback ugyanazzal a helperrel: `rollback --accept-maintenance-window`. A rollback a becsült monitort távolítja el, a korábbi működő Utility számítás/UI javítása megmarad. Vak ismételt deploy tiltott, konkurens Compose-szerkesztést a helper megőriz. A teljes root preflight eredménye és az éles szemantikai átvétel csak a végrehajtási nyugtával igazolható; a [külön execution csomag](../estimated-balance-20261201-execution/README.md) rögzíti az aktuális állapotot.

A forrás visszaállítása: a `source-manifest.json` szerinti korábbi 861 fájlos `utility-clock-ui-20261201` alapra a `payload/infra` ráhelyezése, majd mind a 867 hash ellenőrzése. Az operátori config külön kerül az image-be. A buildhez a két rögzített, már helyben meglévő base image és a tiszta frontend-dist szükséges; a Dockerfile-ok nem töltenek új csomagot.
