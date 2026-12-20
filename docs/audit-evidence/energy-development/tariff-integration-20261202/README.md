# EN-03 – bekötés az aktuális HC backendbe

2026-12-02, PROD-LOG-077. A tarifaeditor alkalmazás- és kezelői adaptere elkészült az izolált jelöltben. **Nem éles kiadás:** nincs production DB-, image-, konfiguráció- vagy konténerváltozás.

## Változás

Az aktuálisan futó backend `e9763cd3…` image-éhez tartozó app.py az alap (SHA `482380bc…`). A Zigbee-gomb és korábbi módosítások megmaradtak. Kizárólag két új top-level sor került a meglévő fogyasztótervezet-bekötés után: tarifaadapter import és install. A kiinduló forrás és a két sor eltávolítása utáni hash pontos egyezése ellenőrzött: [alap](app-base.json), [megőrzés](preservation.json).

Az új `energy_tariff_integration.py` a meglévő `DB_RUNTIME.conn(dict_row)` kapcsolatait adja a változatlan tarifa-, P1-, napiadat- és API-moduloknak. Nincs induláskori DB-kérés, DDL, automatikus díjválasztás, napi gyűjtő, backfill, fizikai site-aktiválás vagy eszközparancs. A régi17 backend/SQL/teszt payloadfájl bájtra változatlan; az új adapter, teszt és app.py összesen20 payloadfájlt ad.

A feature alapból kikapcsolt. Ekkor csak a no-store capability válasz érhető el `available=false` értékkel; a mentési/számítási útvonalak nincsenek regisztrálva. A meglévő frontend ezt elérhetetlenségként mutatja, nem nulla költségként.

A későbbi kiadásban explicit konfiguráció kell:

| Változó | Érték / jelentés |
|---|---|
| `ENERGY_TARIFF_EDITOR_ENABLED` | `0` alapállapot; kizárólag `0` vagy `1` |
| `ENERGY_TARIFF_OPERATOR_MODE` | Bekapcsolva kötelező explicit `legacy_shared` a jelenlegi telepítéshez |
| `ENERGY_TARIFF_PUBLIC_ORIGIN` | Opcionális explicit böngészős origin; hiányában a kérés host originje, a meglévő fogyasztóeditor mintájára |

A `legacy_shared` a már meglévő közös kezelői modell: **nem bejelentkezés és nem személyhez rendelhető jogosultság**. Az aktor kizárólag szerveroldali `hc:shared-operator`. A POST-okhoz egyező Origin, `X-HC-Cost-Editor: 1` és nem cross-site Fetch-Site kell. Ez böngészős CSRF-határ, közvetlen hálózati kliens ellen nem hitelesítés. Nincs új authrendszer vagy tulajdonosi jóváhagyás. Programozott integrációhoz explicit `trusted_callback` is használható; ez környezeti változóval önmagában nem kapcsolható be, callback nélkül elutasított.

A capability visszaadja a kezelői módot és `individually_attributed=false` értéket. A meglévő API no-store és nem számla/becslési korlátai megmaradnak. Hibás flag, bekapcsolt implicit mód, kétértelmű authorizer, hibás publikus origin vagy kétszeri telepítés indítási hiba. Az adapter önmagában nem végez sémakészenléti ellenőrzést; az élesítés előtti migráció/preflight külön szükséges.

## Átvétel

**189 teszt, 0 hiba / 0 kihagyás**, mind újra lefuttatva az aktuális backend image környezetében:175 korábbi és14 új integrációs próba. [Eredmény](checks-final/result.json), [napló](checks-final/tests.log). A kezdeti futás egy új tesztfixture rossz paraméterezése miatt hibás volt; megőrzött [első napló](checks-first/tests.log), a végleges visszaállított payload teljesen sikeres.

Valódi PG16/tmpfs labor és az aktuális image tényleges `DatabaseRuntime`/`DatabaseService` osztályai. A laborban létrehozott `hc_app` LOGIN NOINHERIT, nem owner, nincs szereptagsága/CREATE joga; tarifa SELECT/INSERT, napiartifact/P1-view SELECT. Ez átmegy a meglévő HC-39 szerepellenőrzésen. A szolgáltatás friss, tranzakcionális dict_row kapcsolataival működik. Szerveraktor, valódi mentés/history/P1-költségszámítás/katalógus, tiltott kérésnél nulla DB-kapcsolat, alapból kikapcsolt útvonalak, hibás konfiguráció, explicit callback és Origin/header/Fetch-Site határ ellenőrzött. A korábbi366napos, nyers P1-jog nélküli olvasási próba is sikeres.

**Chromium 1440 és390 px:** az előző csomag változatlan teljes frontendbuildje a jelenlegi app.py tényleges tarifaimport/install AST-csomópontjait végrehajtó laborhoz kapcsolódott. A már meglévő valódi DatabaseRuntime és korlátozott hc_app szerep dolgozik; nincs labor-authorizer helyettesítés. Árverziómentés, CAS409/helyi értékmegőrzés, újratöltés elvetése/elfogadása, elveszett válasz idempotens újrapróbálása, szintetikus bruttó75,00/nettó70,00, explicit napi hash/hiány, korábbi verzió és preview-lejárat sikeres. Pontosan3 SQL-revízió/szerződés. Nincs JS-hiba vagy vízszintes túllógás. [Böngészős jegyzőkönyv](browser-first/browser.json), [SQL/konténer](browser-first/result.json), [mobil eredmény](browser-first/net-daily-390.png).

Ez az aktuális app tarifa-hookjának végrehajtási átvétele, **nem teljes app-import/workerindítás vagy új immutable kiadási image tesztje**. A labor fixture csak induláskor ír szintetikus P1-t és napiartifactot a saját adatbázisába; a runtime hc_app nem kap napiartifact-írásjogot. A költség-API és statikus frontend nem injektált. A többi GET csak olvasó proxyval a helyi élő API-hoz ment, más írás tiltott. Ismert AI-status503 és szándékos CAS409 rögzített; a route-ok tesztvégi lezárásából származó háttérHTTP-k külön shutdown naplóban szerepelnek.

A korábbi640 frontendteszt/build bizonyítéka átvett, nem futott újra változatlan frontend mellett. Eredeti785 forrás, tíz korábbi lezárt bizonyítékcsomag és17 átvett backendpayload egyezik. Négy éles alkalmazáskonténer a labor előtt/után változatlan; mindkét labor eltávolítva. Nincs éles konfiguráció olvasása/mentése, production DB-írás vagy eszközkapcsolás.

## Ismétlés

```sh
python3 -B docs/audit-evidence/energy-development/tariff-integration-20261202/restore.py --output /tmp/hc-tariff-integration-new
python3 -B docs/audit-evidence/energy-development/tariff-integration-20261202/run_checks.py --payload /tmp/hc-tariff-integration-new --output /abs/path/to/new-checks
python3 -B docs/audit-evidence/energy-development/tariff-integration-20261202/run_browser_lab.py --dist /srv/docker/homecontrol/docs/audit-evidence/energy-development/tariff-ui-20261202/checks-frontend/dist --output /abs/path/to/new-browser-output
```

Új célkönyvtárak, a rögzített helyi image-ek és Docker-hozzáférés szükséges. A böngészős próba helyi csak olvasó élő API-t is használ. A csomag SHA256SUMS alapján lezárt.

Következő: a kiválasztott napiadat-manifest és számítási eredmény összekapcsolt megőrzése, explicit ellenőrzött napgyűjtés/backfill, majd aktuális forrásokra épített kiadási image-ek és teljes indulási/migráció/preflight/rollback átvétel. A tényleges szerződési díjak/időszak és bruttóra váltási dátum még hiányzik. EN-03 nincs teljesen lezárva, auth és Grott halasztott, fizikai site off.
