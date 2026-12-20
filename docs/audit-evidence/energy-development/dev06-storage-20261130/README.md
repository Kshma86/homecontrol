# DEV-06 – külön AC-tároló pillanatnyi mérlege és főoldali megjelenítése

Dátum: 2026-11-30. Felelős: Codex. Nyilvántartás: [PROD-LOG-011](../../../../HC_PRODUCT_READINESS_AUDIT.md#prod-log-011). Előzmény: [közös fizikai idejű pillanatnyi mérleg](../dev06-instant-20261130/README.md), változatlanul megőrizve.

**Állapot: az izolált jelöltben bekötve a külön AC-oldali akkumulátor konfigurációja, ötcsatornás pillanatnyi mérlege, ledger-olvasója és főoldali megjelenítése.** A pozitív fizikai mérések szintetikusak. Nincs éles forrás-/konfiguráció-/DB-/konténer-/MQTT-/firmware-módosítás, feature-aktiválás vagy eszközparancs. DEV-06/EN-02 teljes átvétele továbbra is nyitott.

## Elkészült

- **Verziózott AC-tárolómodell:** külön `hc.energy.power.input.v2` / `balance.v2`, öt bemenet: PV, import, export, töltés, kisütés. Ház = PV + import + kisütés − export − töltés. Külön AC-konverter és AC-oldali mérés szükséges; hibrid/DC inverter összesített kimenete, SOC-becslés és több tároló aggregálása nem elfogadott bemenet. A háromcsatornás v1 és a storage konfiguráció nélküli korábbi tiltás megmarad.
- **Fizikai kötések:** opcionális `storage` objektum a site-revízióban, explicit charge/discharge W/kW metrikákkal, ugyanazon kétirányú porton. A tároló forrása/eszköze/pontja különbözik a PV-től és gridtől. Konfiguráció nem bizonyít eredetet, hardverazonosságot vagy szinkront; csak új, jövőbeli operátori revízióval vezethető be.
- **Több pont egy HA-csomagban:** azonos Growatt snapshot-topic több külön fizikai kötést kaphat, globálisan külön payload-kulcsokkal és HA-entitykkel. Az adapter minden kötést kiválaszt, a teljes csomag egy tranzakcióban tárolódik. Retry nem dupláz, második pont írási hibájánál rollback szükséges. **A HA-adatok origin=unknown és measured_at=null maradnak**, publisher authentication sem változik.
- **Szigorú ötcsatornás ellenőrzés:** megmarad az eredet, konfiguráció, mérési pont, eszköz, irány, CRC/flags és 40 s fizikai frissesség ellenőrzése. Öt pontosan közös measured_at kell a házhoz. Egyetlen tárolóporton két pozitív irány konfliktus, nem elrejtett nettósítás. Két mért nulla idle; hiány nem nulla. A tároló és a grid saját, külön érvényes mérési párja teljes házmérleg nélkül is használható.
- **Olvasó és kapcsoló:** ugyanazon no-store GET API három vagy öt fix lateral indexprobe-ot használ, régi jó mintára visszaesés nélkül. Új migráció/backfill nincs. Tárolóhoz külön `ENERGY_SITE_STORAGE_ENABLED` kell a két korábbi feature-flag mellett, alapból kikapcsolt. Tiltott storage esetén nincs mintalekérdezés vagy háromcsatornás tárolós házszámítás.
- **Főoldal:** konfigurált tároló automatikusan látszik, töltés/kisütés külön iránnyal. A browser-checkbox csak mérés nélküli megjelenítést kérhet. Konfliktus/hiány/elévülés nem animál tárolóáramlást. Frissítési hiba vagy kikapcsolt storage mellett is megmarad a tárolós topológia kizárási jelzése: a főoldal nem mutat korábbi tároló nélküli napi házösszeget. A napi grid külön megmaradhat.

A visszaállított forrásban a részletes szerződés: `docs/energy-storage-ac-v1.md`.

## Végleges visszaállítás ellenőrzése

| Ellenőrzés | Eredmény | Hatókör |
|---|---|---|
| [Offline Python](checks-release/offline-test-summary.json) | **367 teszt, 0 failure/error/skip** | Korábbi 349 + 18 storage/config/fanout/reader eset; socket/DNS és gyermekfolyamat tiltva |
| [V8 modellek](model-v8-release.json) | **261 eset, 0 failure/error/skip** | Korábbi 182 + 72 közös storage-referencia + 7 új fogyasztói/hibahatár eset |
| [Python/JS egyezés](python-js-parity-release.json) | **72 storage-, 79 power-, 38 kWh-referencia** | Mind a 19 storage-, 12 power- és 10 kWh-eredménymező egyező |
| [Storage service-payloadok](storage-service-fixtures.json) | **16 payload a tényleges frontendmodellben egyező** | Töltés/kisütés, nulla, unknown eredet/idő, eltérő idő/pont, stale/invalid/missing, konfliktus, független grid/storage, böngészős elévülés, flag, szerveróra és aktuális HA-fanout |
| Korábbi [power](power-service-fixtures.json) / [történeti](site-service-fixtures.json) payloadok | **14 + 13 egyező** | V1 és órás/nyers út regressziója |
| [Visszaállítás/staging](restoration-and-staging-release.json) | **851 fájl hash-e egyezik** | Deployed pontos; standard csak a két korábbi policy-eltérés |
| [Ingest import](ingest-import-release.json) | **8 tükörmodul egyező és importálható** | Önálló ingest context; nem teljes app/MQTT/image |
| [Éves algoritmikus referencia](capacity-reference.json) | **26277 derived sor, 0 nyers sor betöltése** | Korábbi nem tárolós, szintetikus memóriabeli referencia újrafuttatva; nem DB-benchmark vagy storage éves átvétel |

A [V8 harness](v8_harness.js) ESM/JSON/test/assert és JSON-wire clone adapterrel fut. **Nem Node/HTTP/JSX/React/DOM/Vite build.** A [storage fixture-generátor](build_storage_fixtures.py) és a [power](build_power_fixtures.py)/[site](build_pipeline_fixtures.py) generátor a tényleges visszaállított service-t használja. A HA/ESP adatút valódi adapter/recorder kód, memóriaalapú SQL-határfake; nem PostgreSQL-végrehajtás. A második pont hibájára készített offline fake visszaállítja a korábbi ledgerállapotot; a valódi tranzakciós állítást külön PG-tesztnek kell igazolnia.

## Nyitott határ

**Ez pillanatnyi AC-tárolómodell.** Tárolós napi/havi/éves házenergia és önfogyasztási/önellátási arány még nincs bekötve. Külön charge/discharge kWh számlálófolytonosság, közös időmetszet és tárolón átvezetett energiaszármazás szükséges; W/SOC adatokból nincs kitalált napi energia. A történeti storage topológia továbbra is tiltja a háromtagú ház-/arányképletet.

A jelenlegi HA PV és tároló eredete/fizikai ideje unknown. A külön konvertert elnevező konfiguráció és azonos timestamp önmagában nem hardveres bekötési/szinkronbizonyíték. Valódi provider/protokoll, AC-mérési határ és fizikai átvétel szükséges. Szigetüzem/hibrid/DC és automatikus tárolóvezérlés nincs bevezetve.

[Előkészítve, nem futott](integration-tests-prepared.json): **42 provenance/site/aggregációs PG-próba** (13 + 17 + 12; 4 új storage/fanout/rollback eset), **5 HTTP- és 12 site/power rendereset** (3 új storage-render). A szigorú runner 20 PG-modult ismer. Valódi 079/080/081 migráció, app-jog/atomikusság/konkurencia, ötcsatornás indexterv/terhelés, új storage/config és közös HA-topic vegyesverzió/rollback/restore, API/Node/React/build, image-lock és kapacitás még nyitott. A [helyi függőségpróba](environment-limitations.json) nem talál Flask/psycopg3/Node/npm/PostgreSQL/esbuild környezetet; új Docker-próba nem történt.

DEV-06/EN-02/G20/EN-01 és DEV-08/09 nincs lezárva. Következő független fejlesztés a tároló energiaszámláló- és származásmodellje; mellette valódi PV/tároló/szinkron bekötés és a DEV-03 integrációs kapuk szükségesek.

## Visszaállítás

[Manifest](candidate-manifest.json), [kumulatív patch](changes.patch): **851 jelölt fájl, 93 érintett fájl az eredeti 785 fájlos archívumra**. Korábbi patchek nem alkalmazandók elé. A 785 eredeti munkatéri alkalmazás-/tesztbemenet hash-e változatlan, közös inode nincs; mind a hét korábbi bizonyítékcsomag megőrizve.

```bash
cd /srv/docker/homecontrol/docs/audit-evidence/energy-development/dev06-storage-20261130
sha256sum --quiet -c SHA256SUMS
python3 -B restore_candidate.py --output /tmp/hc-energy-storage-next
python3 -B verify_candidate.py --source /tmp/hc-energy-storage-next --output /tmp/hc-energy-storage-next-checks
python3 -I -B verify_ingest_import.py --source /tmp/hc-energy-storage-next --output /tmp/hc-energy-storage-next-import.json
python3 -B build_storage_fixtures.py /tmp/hc-energy-storage-next /tmp/hc-energy-storage-next-payloads.json
```

Fejlesztési példány: `/tmp/hc-energy-dev06-storage-20261130`; végleges visszaállítás: `/tmp/hc-energy-dev06-storage-release-20261130`. Az ideiglenes példányok eldobhatók, a tartós csomagból újraépíthetők.
