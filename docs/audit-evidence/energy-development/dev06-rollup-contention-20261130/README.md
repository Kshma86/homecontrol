# DEV-06 – újraszámolás melletti adatfogadás

2026-11-30. [PROD-LOG-028](../../../../HC_PRODUCT_READINESS_AUDIT.md#prod-log-028).

**Az elkülönített Energy-jelölt közös zárolási hibája javítva és ellenőrizve. Új élesítés nem történt.** A korábban élesített szűk P1-kiadás változatlanul fut; az itt érintett 080/081 site-aggregáció továbbra sincs élesítve.

## Eredmény

A régi aggregáló író korlátlanul várhatott az operátori újraszámolás advisory lockjára. A [módosítás előtti valódi reprodukció](before/summary.json) saját PG16.15-adatbázisban, másik tranzakció által fogott zárolás mellett 300 ms-os statement_timeout után 57014-re állt meg; a visszagördült próbában a csomag nyers sora sem mentődött. Ez nem éles adatvesztési megfigyelés, hanem laborban reprodukált várakozás.

Az új író `pg_try_advisory_xact_lock` hívást használ. Foglalt zárolás esetén a teljes normalizált csomag egy tranzakcióban, NULL feldolgozási jelölővel mentődik; a cursor és az órás növekmény nem módosul. Az olvasó meglévő `aggregate_incomplete` kapuja kizárja az érintett csatorna korábbi összesítését, rendezett újraszámolásig. A minta eredete, ideje és hitelesítési bizonyítéka nem változik.

Pontos retry esetén az immutable nyers JSON egyszerű MVCC-olvasással ellenőrizhető; így az újraszámolás feldolgozási jelölőt frissítő sorzára miatt sem kell INSERT-konfliktusra várni. A retry nem lépteti megint az energiát és nem jelöl feldolgozottnak egy korábbi NULL sort. Eltérő nyers bizonyíték továbbra is hiba.

Az újraszámoló foglalt advisory locknál még bármilyen derived törlés előtt `AggregationBusy` hibával tér vissza. A lapozási kurzor mögé közben érkező késői minta megmarad NULL jelölővel, és az eredmény hiányos marad a következő rendezett újraszámolásig. Sikertelen újraszámolás rollbackje a másik tranzakcióban már commitolt nyers mintát nem törli.

## Ellenőrzés

| Profil | Eredmény |
|---|---|
| Backend Python3.12.13 Energy-suite | **289 teszt**, 0 failure/error/skip; a meglévő 7 Flask-route esetet is tartalmazza |
| Ingest Python3.11.16 közös modellek/tárolás | **249 teszt**, 0 failure/error/skip; átfed a backend készletével, nem 538 különböző eset |
| Valódi PG16.15 aggregáció | **20 teszt**, a korábbi 12 és 8 új konkurencia/rollback eset |
| Valódi PG16.15 site | **20 regressziós teszt** |
| Valódi PG16.15 P1 provenance | **13 regressziós teszt** |
| Visszaállítás | Új `/tmp` munkapéldányban **860 forráshash egyezik** |
| Éles izoláció | A három P1-konténer ID/image-je változatlan, healthy/restart 0; saját labor takarítva |

[Részletes 289/249/53 eredmény](checks-v1/summary.json), [PG-konkurencia log](checks-v1/test_energy_site_aggregate_postgres.log), [rögzített dependency-image-ek](image-lock.json), [kapacitás](capacity-preflight.json), [éles izoláció](runtime-isolation-check.json).

A nyolc új SQL-eset: foglalt zárolás melletti teljes csomag hc_app joggal; NULL retry-jelölő megőrzése és visszaépítés; marker-sorzár melletti pontos retry; foglalt újraszámoló változatlan derived állapota; hibás fallback-csomag teljes rollbackje; lapozás közben commitolt késői minta hiányossági kapuja; sikertelen rebuild mellett megmaradó párhuzamos raw commit; rollback után felszabaduló aggregációs lock.

A labor három külön, hálózat nélküli, tmpfs-only PG-adatbázist használt, port/host-adatmount nélkül. A kliensek csak a saját PG hálózati névterét osztották, a 860 fájlos nyilvános forrás read-only mount volt, minden hash ellenőrzött. Konténerenként 1 CPU/512 MB/128 PID, PG-adattér 256 MB tmpfs. Nincs production env/DB/credential, fizikai eszköz vagy Docker-socket a laborban. A valódi SQL-próbák psycopg3-mal futottak; a psycopg2 ABI-jú ingest-image-ben a közös modulok unit/regressziós készlete futott, nem külön SQL-driverátvétel. Új alkalmazás-image nem épült.

## Forrás és folytatás

A [manifest](candidate-manifest.json) a korábbi integrációs jelöltre épülő hétfájlos [növekményes patch-et](changes.patch) és mind a 860 végleges hash-t rögzíti. Két modul backend/ingest példánya azonos, két tesztfájl és egy dokumentum változott. Frontend, migráció, Growatt-poller és akkumulátoros feature nem változott; meglévő tárolós regressziók megmaradtak. Az eredeti munkatéri 785 alkalmazás-/tesztfájl érintetlen.

Visszaállítás új, közvetlen `/tmp` alkönyvtárba:

```bash
python3 -B docs/audit-evidence/energy-development/dev06-rollup-contention-20261130/restore_candidate.py --output /tmp/hc-rollup-candidate-new
```

Teljes szülőláncot állít vissza, utána ezt a patch-et alkalmazza. Korábbi patcheket ne alkalmazz elé. [A tényleges visszaállítás logja](restoration.log).

Labor replay, a helyi rögzített dependency-image-ekhez biztosított Docker-hozzáféréssel, új output könyvtárral:

```bash
python3 -B docs/audit-evidence/energy-development/dev06-rollup-contention-20261130/run_verification.py --source /tmp/hc-rollup-candidate-new --output /tmp/hc-rollup-checks-new
```

Nincs új teljes backendfolyamat/worker/MQTT lánc vagy frontend-build; az alkalmazásváltozás két közös modulra korlátozódik. Az előző integrációs és e2e bizonyítékok megmaradnak, az új módosítás teljes termékátvételét nem helyettesítik. Nagy adatmennyiségű site-index/kapacitás, vegyes verzió és restore, teljes 20 PG-modulos profil, külön runtime-image/kiadás és igazolt PV-idő/eredet továbbra is nyitott. Nem keletkezett automatikus éles újraszámolási job. A védelem az aggregációs advisory várakozásra és az ismert retry/jelölő-sorzárra vonatkozik; nem általános SQL-zármentesség vagy adatvesztésmentes broker-SLA.

Következő DEV-06/03 rész: a site/órás ledger nagy adatmennyiségű index-/kapacitás-/migrációs és restore-próbája, majd külön kiadásjelölt. A valós Growatt fizikai idő/eredet és telepítési konfiguráció külön előfeltétel; akkumulátor nincs a jelenlegi fejlesztési scope-ban. Growatt runtime utóellenőrzés december 1-jén, ma nem futott.
