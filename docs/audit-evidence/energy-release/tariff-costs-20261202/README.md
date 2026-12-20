# EN-03 – tarifa, költségbecslés és archívum kiadási csomag

2026-12-02, PROD-LOG-080. **Két image és a migráció/kiadási/visszaállítási eljárás elkészült; élesítés nem történt.** A védett Compose-env fájlokat feloldó root preflight még külön szükséges. A forrás a lezárt [PROD-LOG-079 jelölt](../../energy-development/tariff-archive-ui-20261202/README.md).

A Utility fülön használhatóvá válik a verziózott tarifaeditor, a nyers P1-ből vagy kiválasztott napiadat-változatokból költségbecslés, valamint a napi pinekhez kötött eredményarchívum mentése, lapozása és visszaellenőrzése. Hiányzó díj vagy mérés nem lesz nulla; nincs kitalált tényleges tarifa, szerződési időszak vagy bruttóváltási dátum. Az előnézet és az archívum külön marad, minden összeg becslés/nem szolgáltatói számla. A szaldós/nettó és rövid bruttó modellek korlátai megmaradnak; hosszú bruttó és fagyasztott bemenet nélküli raw-archívum nem támogatott.

## Image-ek és változtatási határ

- Backend: `sha256:45b265689ceddf0bc94bc8d46d17a7ff4a34984a28e77763241e8d96c219ace8`, a ténylegesen éles `e9763cd3…` image-re épül. **164 runtime-modul/config hash** ellenőrzött; a korábbi bojler-, Zigbee-gomb-, fogyasztóeditor- és Utility-javítások megmaradnak.
- Frontend: `sha256:e844b125c8bebd85a7c3a4669cc5bd22c10dd24911d957ac40827d856d78d2f4`, az éles `a2c27cc3…` image-re épül, az ellenőrzött661tesztes build76fájljával. Korábbi hash-nevű assetek megmaradnak a nyitott kliensekhez.
- Image Config értékek változatlanok, a régi layerek prefixként megmaradnak. A Compose változása csak két image és az alábbi két backendkulcs. Ingest/Growatt és14 másik konténer nem újraindítandó szolgáltatás. Sem fizikai site-aktiválás, sem Energy-eszközparancs nincs.

```text
ENERGY_TARIFF_EDITOR_ENABLED=1
ENERGY_TARIFF_OPERATOR_MODE=legacy_shared
```

A már meglévő közös kezelői modell folytatódik, szerveroldali `hc:shared-operator` aktorral, egyéni hozzárendelés nélkül. Ez nem új bejelentkezési/jogosultsági rendszer. POST: egyező Origin, saját editorheader, Fetch-Site határ; ez böngészős CSRF-védelem, nem közvetlen hálózati kliens hitelesítése. A meglévő nginx `$http_host` továbbítása változatlan és a laboron is ellenőrzött.

**A napi gyűjtő nem indul el ezzel a kiadással.** `collection_enabled=false`; nincs scheduler/backfill, gyűjtő-DSN vagy új materializer-szerep létrehozása. A kézi collector modulja az image-ben van, de későbbi külön, korlátozott materializer-kapcsolat és lezárt UTC-napokra ellenőrzött terv/íráselfogadás kell a futtatásához. Az első éles gyűjtési intervallum ellenőrzése külön következő lépés. Üres napi katalógus nem igazol teljes éves adatot.

## Migráció, mentés, visszaállítás

Egyetlen tranzakció hozza létre a három új táblát és append-only triggerfüggvényt:

- `hc.energy_tariff_snapshot`: árverziók, CAS/idempotens mentés.
- `hc.energy_tariff_p1_day`: tartalom szerinti napi bizonyítékváltozatok.
- `hc.energy_tariff_cost_result`: megőrzött számítás és napi manifest, tarifa-FK-val.

Advisory migrációs zár,3s lock- és10s statement-timeout. Bármely célobjektum korábbi vagy részleges jelenléte preflight-megállás. Nincs meglévő adat UPDATE/DELETE vagy történeti backfill. `hc_app` SELECT/INSERT az ár- és eredménytáblán, **csak SELECT a napi táblán**. Nincs owner/CREATE/UPDATE/DELETE/TRUNCATE jog; publicjogok megvonva. A telepített állapot oszlopait, típusait, null-/defaultértékeit, constraintjeit, indexeit, triggerdefinícióit, függvényhashét és runtime/public védelmeit a laborból rögzített [sémaelvárás](schema-expected.json) alapján ellenőrzi a helper.

Új root-only state: `/srv/docker/homecontrol/maintenance/tariff-costs-20261202-state`.
A deploy friss teljes preflight és aktív vezérlési ciklusok nyugalmi kapuja után elmenti a Compose-ot/jogosultságait, a célobjektumok hiányának nyugtáját és a teljes hc-séma **csak sémát tartalmazó** pg_dump archívumát. A pg_restore-lista ellenőrzött. Ez nem meglévő mérési adatok teljes mentése: a migráció azokhoz nem nyúl. Korábbi próbálkozás mentését nem írja felül.

Új quiet/hash kapu után migrál, ellenőrzi a sémát, és csak backend/frontend frissül. Várható alkalmazásmegszakítás kb.1–2perc, az ingest tovább fut. Health ready/workers,164forráshash, kiszolgált frontendindex, Utility napi/éves szaldó/fázis/P1-history,dinamikus profilleltár/editor, disabled site, új capability és hibás/idegen-originű archiválás elutasítása ellenőrzött. Az éles probe **nem ment díjat vagy költségeredményt**. A numerikus Utility-kapu már preflightban fut.

Hiba esetén a két régi image és Compose visszaállítása megkísérelt, újabb nyugalmi kapuval. Konkurens Compose-módosítást nem ír felül. **A három új tábla és az addig megőrzött adatok megmaradnak**; nincs automatikus DROP vagy adatbázis-visszatöltés. A rollback utáni új migráció/deploy nem vakon újrapróbálható: az objektumok megmaradása miatt ellenőrzött recovery-eljárás szükséges. A laboros reapply a már telepített sémán csak a két image-et kapcsolta vissza; nem második migráció volt.

## Ellenőrzések

- [Build](build-result.json): két immutable image,164 runtimehash/76frontendfájl, változatlan image-config és layerprefix.
- [225 image-teszt](checks-image/result.json): tényleges új backend image, runtime-forrásfelülírás nélkül; csak tesztek mountolva. Valódi PG16, tarifa/P1/napi/archívum/HTTP/gyűjtő és korlátozott hc_app/materializer szerepek.
- [99 kritikus image-regresszió](critical-image-tests.json): Utility/szaldó/óra-/mérőkontextus/history/Power Wall, ellenőrzött tesztforrások,0hiba/skip.
- **661 frontendteszt/build** a változatlan lezárt fejlesztési jelöltben, itt átvett bizonyíték.
- [Teljes app.py import](app-import.json): az új image-ből, hálózat nélküli konténerben, éles konfiguráció nélkül; kilenc tarifa-route és engedélyezett adapter regisztrált. Ez nem fizikai termékworkerek indulási próbája.
- [21 helperteszt](checks-helper/result.json): preflight/quiet/Utility blokkolás, migration/startup/semantic hiba miatti rollback, megtartott séma, mentésvédelem, konkurens Compose-edit, envdrift titokmentessége, pontos séma és napi INSERT tiltása.
- [Valódi hibás migráció](migration-check.json): COMMIT előtti szándékos SQL-hiba után minden új célobjektum hiányzik; sikeres migráció pontosan egyezik az elvárással; ismételt migráció elutasított, meglévő sentinel-adat változatlan.
- [Tényleges kiadási állapotgép / böngésző / rollback](lab-second/result.json): új image-ek, valódiPG16 és nginx,1440/390px teljes UI-mentés/retry/lapozás/reload/verify. A rollback és image-reapply után mind6árverzió,50archívum és2napiartifact megmaradt; mind50eredmény visszaolvasható. A régi image-en tarifa-route404, a régi index visszaállt. A séma csak egyszer készült, a DB-konténer változatlan. Az első laborindítás hiányzó fixture-szerepe javítva, hibás napló megőrzött.

A kiadási labor valós route- és providerharness, a domain/eszközparancs callbackek tiltottak. **Nem indít teljes fizikai termékworkereket és nem másolja az éles DB-t.** Utility numerikus kapuja szintetikus fixture + külön99image-regresszió; éles adaton a csak olvasó preflight és deploy-utóellenőrzés vizsgálja. A tényleges teljes app-import külön sikeres. A böngésző más GET-kérései csak olvasó élő API-proxyt használnak; az új költség-API/statikus asset nem injektált. A transzporthiba szándékos, ismert AI503/szándékosCAS409 és shutdownHTTP naplózott. Az éles worker-health indítási kapuja a telepítés után kötelező.

Eredeti785forrás,13korábbilezártcsomag és34payload megőrzött: [megőrzés](preservation.json). Laborok eltávolítva. Nincs éles Compose/env/schema/adat/imagecsere vagy eszközművelet.

## Parancsok

Elsőként kizárólag a szerver saját termináljából futtatandó, csak olvasó teljes preflight:

```sh
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/tariff-costs-20261202/release.py preflight
```

A védett env-fájlok feloldásához root szükséges. A strukturális próba önmagában nem élesítési engedély és nem állít release_ready=true értéket. Sikeres friss teljes preflight és külön élesítési utasítás után a reviewable deploy-parancs:

```sh
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/tariff-costs-20261202/release.py deploy --accept-maintenance-window
```

A `verify` csak olvas; a `rollback --accept-maintenance-window` a fenti adatmegőrzéssel visszaállít. Root state és release-lock védett. A teljes csomag SHA256SUMS alapján lezárt. A külön [szerkezeti preflight](../tariff-costs-20261202-structure-preflight/README.md) sikeres, a jelenlegi leltár20profil; a védett env feloldása továbbra is hiányzik.

Következő: a teljes root preflight eredményének ellenőrzése; külön jóváhagyott élesítés és hosszabb megfigyelés, majd első kontrollált napgyűjtés. Konkrét díjak/időszak/bruttóváltási dátum továbbra sincs megadva. EN-03 teljes lezárása nincs, fizikai site off, auth/Grott halasztott.
