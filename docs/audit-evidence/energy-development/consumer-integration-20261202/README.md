# EN-04 – Korlátszerkesztő bekötése az aktuális HC alkalmazásba

2026-12-02, PROD-LOG-064. **Integrált forrásjelölt, nincs élesítve.**
A PROD-LOG-063 szerkesztési folyamatához elkészült az aktuális app/route
bekötés, a valódi HC adatbázissémát olvasó provider, a meglévő folyamatkötések
feloldása és az explicit engedélyezéshez kötött frontend.

## Elkészült

- A jelenleg éles image-ből hat nyilvános forrásmodul hash-ellenőrzött másolata
  a `parent-backend` könyvtárban. A payload `app.py` és `api_route_modules.py`
  erre épül; a szaldó/Utility és a többi aktuális modul nincs felülírva.
- Az app induláskor meghívja az integráció telepítőjét. Alapállapotban nincs
  új író route és induláskori adatbázis-lekérdezés. A profillista válasza
  `constraint_editor` capability-t ad; a frontend csak ismert sémájú,
  engedélyezett szervermódnál mutat szerkesztőt. Régi backend mellett rejtett.
- Az engedélyezett folyamat a korábbi versioned-draft store-t és szimulátort
  használja; nincs parancspublikálás, approval- vagy site-aktiválás.
- A provider egy **REPEATABLE READ, READ ONLY** tranzakcióból olvassa a
  leltárt, engedélyezett kapcsolási metrikát, presence-t, aktuális állapotot,
  legfeljebb 1001 hétnapon belüli történeti sort, Play-kötéseket/override-ot
  és aktív Power Wall sessiont. Lekérdezésenként 3s timeout.
- A meglévő `ProcessBindingService.binding(..., fetch_one=...)` feloldót
  használja ugyanabban a snapshotban. Érvényes és érvénytelen tárolt kötés,
  valamint a tényleges legacy fallback is foglalást jelent az érintett
  entitáson. Explicit null kötésnél nem éleszti újra a fallbackot.
- A Play-be rendelt eszköz és planned/running session foglalt. A kézi `false`
  érték is felülbírálás, nem csak a true; a határidő nélküli override aktív,
  a lejárt nem aktív. Az override-basis kifejezetten a HC jelenlegi
  `play_light_channel` mechanizmusa; általános Energy override még nincs.
- Kikapcsolt switch-metrika nem ad támogatott kapcsolási képességet.
  Offline/degraded/hibás jelenlét vagy nem igazolt/retained állapot nem ad
  használható megfigyelést. A szimulátor külön ellenőrzi a 30s frissességet.

## Kapcsolási idő és bizonytalanság

A `hc.entity_state.ts` utolsó fogadási idő. Azonos reléállapot ismételt
jelentése is frissíti, ezért **nem használható utolsó kapcsolási időként**.
A provider a történetben megkeresi a legutóbbi ellentétes megfigyelést és az
azt követő első, a jelenlegi állapottal azonos megfigyelést. A két fogadási idő
egy intervallumot ad; pontos fizikai kapcsolási időt nem állít.

Hiányzó ellentétes adat, retained/hibás/eltérő forrású rekord, azonos időponthoz
tartozó ellentmondás vagy az aktuális állapotnál újabb történet megszakítja az
igazolást. Az `observed_at` és a kapcsolási intervallum külön mezőkben marad.
A `retained=false`, típusos bool, `topic_base` és a fogadási `recv_ts` ellenőrzött.
Az ingest egész másodperces recv_ts mezője miatt az időegyezés tűrése 1,1s.

A szimulátor a lehetséges legrövidebb és leghosszabb állásidőt számítja:
biztos korlátsértés tiltott, a korlátot átfedő időbizonytalanság adathiányos.
Egy friss állapotfrissítés nem nullázza az állásidőt. Hiányzó kapcsolási
előzmény mellett az ismert aktív kézi override elutasítása továbbra is látható.

## Kezelői mód és engedélyezés

A jogosultsági fejlesztés a felhasználó döntése alapján félretett marad.
A jelölt a jelenlegi közös HC-kezelési modellhez kínál explicit adaptert:

```text
ENERGY_CONSUMER_DRAFTS_ENABLED=1
ENERGY_CONSUMER_OPERATOR_MODE=legacy_shared
```

Alapértékük `0` és `disabled`. Hibás flag vagy engedélyezés explicit mód nélkül
indulási konfigurációhiba. Proxy mögötti HTTPS-nél megadható a pontos nyilvános
origin: `ENERGY_CONSUMER_PUBLIC_ORIGIN=https://hc.example.test` (példa).
Enélkül a request host/scheme az alap. Nem bízik caller által küldött
X-Forwarded-User/Host/Proto fejlécekben.

A `legacy_shared` **nem egyéni hitelesítés vagy tulajdonosi jóváhagyás**.
Minden mentés aktora `hc:shared-operator`, `individually_attributed=false`.
A felület ezt kiírja. Origin-egyezés, saját editor fejléc és Fetch-Site
ellenőrzés védi a böngészős írást; ezek nem hitelesítenek közvetlen klienst.
A mód az alkalmazás jelenlegi közös kezelői elérési modelljét használja.
A jelölt nem emel be login-/szerepkör-csomagot és nem használ mower-azonosítót.
Későbbi integrációhoz a kötelező engedélyező callback megmarad külön
`trusted_callback` módban; a környezeti telepítő ezt nem kapcsolja be magától.

Az explicit SQL-grant külön payload: az új táblán `hc_app` csak SELECT/INSERT
jogot kap, UPDATE/DELETE/TRUNCATE nélkül. A hozzáfűzési trigger is megmarad.
Az SQL-tábla és grant nincs regisztrálva automatikus startup-migrációként;
kiadáskor a migrációs tulajdonosnak kell egy tranzakcióban alkalmaznia.
**Ezeket a változókat és SQL-fájlokat most nem alkalmaztuk az éles rendszeren.**

## Ellenőrzés

- **85 backend/domain/HTTP/PostgreSQL teszt**, 0 hiba/kihagyás, hash alapján
  külön könyvtárba visszaállított végleges payloadból:
  [runtime/grant eredmény](checks-runtime-final/result.json).
  Ebből 61 korábbi és 24 új eset. Valódi binding resolver/fallback, explicit
  null, megfigyelési intervallum, read-only snapshot, tiltott callback-írás,
  Play/session foglalás, override, origin/proxy, capability, app-hook és
  ténylegesen korlátozott `hc_app` szerepkör szerepel a próbákban.
- **616 frontendteszt**, 0 hiba/kihagyás, teljes Vite build:
  [eredmény](checks-frontend/result.json). A korábbi 614 mellé 2 capability/
  közös kezelői mód SSR-teszt került. Teljes frontend 231 fájl, külön
  hash-ellenőrzött rekonstrukciója sikeres.
- **1440/390 px valódi Chromium**, az aktuális HC route-regisztrátor,
  meglévő PowerWallService és ProcessBindingService, új provider és szimulátor,
  tényleges Flask/Gunicorn/PostgreSQL, korlátozott SELECT/INSERT laborrole:
  [böngésző](browser-integrated/browser.json), [SQL/takarítás](browser-integrated/result.json).
  Négy szintetikus eszköz és rögzített idő; nincs API/statikus válasz injektálva.
  Mentés/ütközés/helyi érték megtartása/elveszett válasz idempotens újraküldése,
  csak mérő tiltása és 30s elévülés sikeres; sötét/világos képernyők, nincs
  JS-hiba vagy kilógás. A teljes app workerindulása helyett külön laborshell
  és valós route/service réteg futott; az app-hook AST-ellenőrzött.
- Az első két tesztharness importútja előbb régi route-modult, majd hiányos
  támogatói modulkörnyezetet eredményezett. A végleges sorrend `/candidate:/app`,
  a munkakönyvtár `/candidate`; a regresszió javítva, előzmények megmaradtak.
- **Csak olvasó éles providerpróba 19 profilon**:
  [végleges jelentés](live-provider-final.json). Három értelmezhető kapcsolási
  intervallum, 14 nem igazolható előzmény, 2 nem használható reléállapot.
  A meglévő rekord és a 30s frissesség külön jelölt; egyik sem jelent önmagában
  teljesíthető vagy jóváhagyott tervet. A használható előzményű eszközök
  domainfoglalását is megőrzi. Nem importálta az appot/workereket, nem olvasta
  vagy írta az új tervezettáblát, nem adott ki parancsot vagy titkot.
- **785 eredeti forrás**, négy éles alkalmazáskonténer és hat korábbi lezárt
  csomag **482 hash-e** változatlan: [megőrzés](preservation.json).
  A tesztlaborok és hálózatok eltávolítva.

## Reprodukció és következő

Új célkönyvtárakkal, a rögzített image-ek és npm-cache mellett:

```sh
python3 -B docs/audit-evidence/energy-development/consumer-integration-20261202/restore.py --output /tmp/hc-consumer-integration-copy
python3 -B docs/audit-evidence/energy-development/consumer-integration-20261202/run_checks.py --payload /tmp/hc-consumer-integration-copy --output /tmp/hc-consumer-integration-checks
python3 -B docs/audit-evidence/energy-development/consumer-integration-20261202/restore_frontend.py --output /tmp/hc-consumer-integration-ui-copy
python3 -B docs/audit-evidence/energy-development/consumer-integration-20261202/check_frontend.py --source /tmp/hc-consumer-integration-ui-copy --output /tmp/hc-consumer-integration-ui-checks
python3 -B docs/audit-evidence/energy-development/consumer-integration-20261202/build_preview.py --source /tmp/hc-consumer-integration-ui-copy --output /tmp/hc-consumer-integration-preview
python3 -B docs/audit-evidence/energy-development/consumer-integration-20261202/run_browser_lab.py --preview /tmp/hc-consumer-integration-preview --output /tmp/hc-consumer-integration-browser
```

Payload: 19 fájl, `payload-manifest.json`; frontend szülő/jelölt hash-ek:
`frontend-manifest.json`. A teljes csomag és bizonyítékai `SHA256SUMS` alatt.
A baseline image szükséges a változatlan támogatói modulokhoz.

Következő a kétimage-es kiadási csomag: új tábla/grant célzott mentése és
migrációja, explicit mód/origin konfiguráció, friss root preflight,
karbantartási ablak, rollback és éles API/UI-átvétel. Új immutable image és
deploy-helper ebben a fejlesztési egységben még nem készült.
Nincs éles route-regisztráció, DB-migráció vagy image-csere.
EN-04 teljes lezárása, tulajdonosi engedély és gépi safety/komfort/általános
override továbbra külön feladat. Fizikai vezérlés/site off; Grott halasztott.
