# DEV-06 – hosszú történet órás összesítése és visszaépítése

Dátum: 2026-11-30. Felelős: Codex. Nyilvántartás: [PROD-LOG-009](../../../../HC_PRODUCT_READINESS_AUDIT.md#prod-log-009). Előzmény: [konfigurált mérési adatút](../dev06-site-20261130/README.md), változatlanul megőrizve.

**Állapot: az opcionális órás materializálás, havi/éves olvasó és korlátos visszaépítés forrása bekötve az izolált jelöltben.** A 081-es migráció és feature nincs élesítve. DEV-06/EN-02 továbbra is integrációs/fizikai átvételre vár; az éles alkalmazás, DB, konfiguráció, konténerek és MQTT változatlanok.

## Elkészült

- **Közös számlálóállapotgép:** a nyers és összesített út ugyanazt a sorosítható cursort használja. Eredet, fizikai idő, mérő/forrás/konfiguráció, reset, időrés, CRC, retained/replay és óra-visszalépés szabályai megmaradnak. A state mentés után is azonos folytonossági szakaszt visz tovább.
- **Tranzakciós ingest-összesítés:** a szülőminta, feldolgozási jelölő, cursor és órás hozzájárulás ugyanabban a tranzakcióban íródik. Pontos retry nem adja hozzá még egyszer az energiát. UTC-órákra bontott Decimal energia/másodperc; az utolsó rész a kerekítési maradékot kapja, a számlálókülönbség megőrzésével.
- **081-es additív jelölt:** külön derived cursor/hour táblák, pontos lefedettség és folytonossági token, kevert szakasz jelzése. Az alkalmazás csak a derived táblákat módosíthatja; a forrás-JSON és régi feldolgozási jelölő UPDATE-je nem kap app-jogot. Az SQL nem futott le.
- **Korlátos havi/éves olvasó:** csak teljes, egyetlen folytonossági szakaszhoz tartozó lezárt UTC-órák metszete számolható. Az aktuális óra kimarad, a napi nézet nyers útja megmarad. Szomszédos, eltérő tokenű órák nem olvadnak össze. A ház és hálózat saját külön szakaszt kap; az eredmény továbbra is explicit részidőszak lehet.
- **Régi író/késő minta:** NULL markerű előzményt részleges index jelez. Dirty vagy feldolgozatlan csatorna nem ad korábbi óraszámokat mérlegbemenetként; az ép hálózat PV-hiba mellett külön használható marad. Késő pont nem kerül a régi energiára ráadva, rendezett rebuild szükséges.
- **Visszaépítés:** keyset-lapozás, legfeljebb 5000-es batch és explicit teljes sorbudget, egy tranzakció. Nyers JSON nem változik. A CLI alapból csak tervet készít; végrehajtás kizárólag dedikált loopback tesztadatbázison engedett. Éles rebuild/ütemezés nincs bevezetve.

A bekapcsolás az `ENERGY_SITE_AGGREGATION_ENABLED` és `ENERGY_SITE_ENABLED` operátori kapcsolókkal történhet, a 080/081 séma/jog/image/kapacitás átvétele után. Alapérték kikapcsolt. A visszaállított forrás részletes leírása: `docs/energy-site-aggregation-v1.md`.

## Ellenőrzés a visszaállított jelöltről

| Ellenőrzés | Eredmény | Hatókör |
|---|---|---|
| [Végleges offline Python](checks-release/offline-test-summary.json) | **328 teszt, 0 failure/error/skip** | Korábbi 297 + 31 cursor/óra/reader/rebuild/hibahatár eset; socket/DNS és gyermekfolyamat tiltva |
| [V8 modellek](model-v8-release.json) | **95 eset, 0 failure/error/skip** | Korábbi modellek teljes kiválasztott regressziója; nem JSX/React/build |
| [Payload- és Python/JS egyezés](python-js-parity-release.json) | **13 site-payload és 38 közös mérlegreferencia sikeres** | A 7 korábbi mellett 6 órás/unknown/dirty/feldolgozatlan/kontextus-/lefedettségi eset a tényleges frontendmodellben |
| [Éves algoritmikus referencia](capacity-reference.json) | **26 277 derived sor, 0 nyers forrássor betöltése** | Szintetikus év végi, memóriabeli service-próba; 8759 közös lezárt óra. **Nem PostgreSQL- vagy éles terhelési mérés.** |
| [Visszaállítás/staging](restoration-and-staging-release.json) | **839 fájl hash-e egyezik** | Deployed pontos jelölt, standard csak a két korábbi policy-eltérés |
| [Önálló ingest import](ingest-import-release.json) | **8 közös modul sikeres** | Csak izolált ingest context, mind a nyolc backend/ingest tükör azonos; teljes app/image nem indult |
| [Rebuild-terv](rebuild-plan.json) | **Sikeres offline dry-run** | Socket/child-process tiltás alatt futott; nincs DB-kapcsolat vagy SQL-végrehajtás |

A változó, egymástól eltérő mintaközű három csatorna nyers és órás eredménye egyezik. A 31 új Python-eset ellenőrzi a nullás mérést, resetet/rést/kontextusváltást, tokenhatárt, évváltást, a kétszeres őszi órát különböző DB-időzónával, rollbacket és idempotens, változatlan nyers JSON melletti rebuildet. A SQL-határfake nem állít PostgreSQL-végrehajtást.

A [V8 harness](v8_harness.js) ESM/JSON/test/assert és JSON-wire clone adapterrel fut. **Nem Node, HTTP, JSX, React, DOM vagy Vite build.** A [13 payload](site-service-fixtures.json) szintetikus fizikai PV-referenciákat is tartalmaz; nem valódi PV-bizonyíték. A [fixture-generátor](build_pipeline_fixtures.py) és az [éves referencia generátora](build_capacity_reference.py) újrafuttatható a visszaállított forrásból. A `checks-final/`, `model-v8-final.json` és `ingest-import-final.json` fejlesztésközi állapot; a végleges bizonyíték a fenti `release` fájlokhoz tartozik.

## Pontos korlátok

A lezárt órás havi/éves út legfeljebb 30001 sort kér, 30000 fölött számérték nélkül visszautasít. A naptári éves három csatorna körülbelül 26,4 ezer órasorral reprezentálható; nyers mintaszámkorlát helyett a derived órákból számol. Ez nem bizonyított DB-/retenciós kapacitás. Az aktuális óra, hiányos/kevert óra és konfigurációváltás előtti idő továbbra sem válik teljessé. Csak az aktuális revízió utolsó folyamatos közös szakasza jelenhet meg; több eltérő topológia teljes éves összevonása nincs kitalálva.

A minőségszámlálók az aktuális revízió feldolgozott mintáira vonatkoznak, ezt az API és kártya jelzi. Dirty állapotban a minőségszámlálók tovább frissülnek, az energia nem. A jelenlegi HA Growatt fizikai ideje/eredete továbbra is unknown; valódi PV-bizonyítékszolgáltató, pillanatnyi közös mérési idő és külön tárolómodell még szükséges.

[12 új aggregációs PG-teszt előkészítve, nem futott](integration-tests-prepared.json). A korábbi 13 provenance és 9 site PG-esettel együtt **34 ilyen PG-próba nyitott**, a szigorú runner 20 PG-modult ismer. Az új órás felirat/hibajelzés rendereseteivel **6 site React-render teszt előkészített**, 3 HTTP-próba változatlanul nyitott. Valódi 079/080/081 migráció, app-jog/atomikusság, zárolás és konkurens régi/új írás, rebuild/restore/rollback, API/Node/React/build, image-lock, index-/DB-terhelés és tárolókapacitás még szükséges. A korábbi [helyi környezeti korlátok](environment-limitations.json) feloldása nincs igazolva; ebben a körben nem történt új Docker- vagy éles runtime-próba.

EN-01/G20/EN-02, DEV-03 és DEV-08/09 nincs lezárva. Az additív táblák megtartása mellett a feature kikapcsolható; ilyenkor a korábbi korlátos nyers olvasó tér vissza. Ezt valódi vegyesverziós/restore próbával is igazolni kell. Éles rollbacket ez a munkamenet nem igényel.

## Visszaállítás

[Manifest](candidate-manifest.json), [kumulatív patch](changes.patch): **839 jelölt fájl, 81 érintett fájl**, az eredeti 785 fájlos archívumra. Korábbi patchek nem alkalmazandók előtte. Az eredeti 785 munkatéri alkalmazás-/tesztbemenet változatlan, közös inode nincs; korábbi bizonyítékcsomagok megőrizve.

```bash
cd /srv/docker/homecontrol/docs/audit-evidence/energy-development/dev06-aggregate-20261130
sha256sum --quiet -c SHA256SUMS
python3 -B restore_candidate.py --output /tmp/hc-energy-aggregate-next
python3 -B verify_candidate.py --source /tmp/hc-energy-aggregate-next --output /tmp/hc-energy-aggregate-next-checks
python3 -I -B verify_ingest_import.py --source /tmp/hc-energy-aggregate-next --output /tmp/hc-energy-aggregate-next-import.json
```

Munkapéldány: `/tmp/hc-energy-dev06-aggregate-20261130`; végleges visszaállítás: `/tmp/hc-energy-dev06-aggregate-release-20261130`. Az ideiglenes példányok eldobhatók, a tartós csomagból újraépíthetők.
