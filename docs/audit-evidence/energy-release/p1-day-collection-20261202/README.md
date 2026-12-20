# Első kontrollált P1-napi mentés – 2026-12-02

Előkészített, még nem végrehajtott éles írás. Egyetlen lezárt UTC-nap:
`esp-p1-1`, `[2026-12-01T00:00:00Z, 2026-12-02T00:00:00Z)`.
A napi bizonyíték nem helyi naptári nap vagy teljes éves elszámolás.

A csak olvasó éles próba 8587 sort, 25 folytonos szegmenst és
11191.742344 másodperc igazolt lefedettséget talált. Ez részleges nap;
nincs teljes napi fogyasztásra való kiegészítés. A minőségi hibák megmaradnak
a dokumentumban: 5 kontextushatár, 46 számlálómegfigyelési rés és 99 azonos
fogadási idő. A számítás a már éles, változatlan backend image-ből történik.

## Pontos művelet

`collect.py preflight` csak olvas: ellenőrzi a csomagokat, az éles image-et,
164 backendfájl hashét, a három tarifaséma jogosultságait és a friss számítás
egyezését a felülvizsgált tervvel/adattal. Új adat vagy megváltozott nap esetén
az apply is megáll, még írás előtt.

Az apply root jogosultságot és az alábbi pontos terv elfogadását igényli.
Egy tranzakcióban NOLOGIN, NOINHERIT, nem kiemelt ideiglenes szerepet készít;
csak a `hc` séma használatát és a napi bizonyítéktár SELECT/INSERT jogát adja.
`SET LOCAL ROLE` után egy pontos hashhez rögzített dokumentumot szúr be
`ON CONFLICT DO NOTHING` módon. A tranzakció még commit előtt visszavonja a
jogokat és törli az ideiglenes szerepet. Nem módosít meglévő szerepkört,
jelszó és tartós gyűjtőjogosultság nem keletkezik. Szerepnévütközéskor megáll.

Ez az egyszeri root adapter nem a korábbi LOGIN/DSN gyűjtő-CLI. Az olvasás
a már meglévő `hc_app` kapcsolaton, az írás külön korlátozott szereppel történik.
Az alkalmazás nem kap INSERT jogot a napi bizonyítéktárra.

Írás után a már éles `P1DayArtifacts` olvasó pontos pin alapján ellenőriz.
A Compose és minden futó konténer ID/image/indulás/újraindulásszám egyezése is
kötelező. Nincs alkalmazás-újraindítás, ütemező, automatikus gyűjtés, vezérlés,
tarifaírás, migráció vagy site-aktiválás.

## Futtatás a szerver saját termináljában

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/p1-day-collection-20261202/collect.py apply --accept-write --plan-sha256 22462a2b67d7e7e884c28aafe723cd1f94809a1aacd5737ac117f1836dd82f47
```

Root nélkül a helper még adatbázisművelet előtt `root_required` hibával leáll.
A munkamenetben a sudo jelszót igényel; jelszó csak a saját terminálba kerülhet.
A rövid append művelethez nincs szolgáltatásleállítás.

## Nyugta és helyreállítás

Root-only könyvtár: `maintenance/p1-day-collection-20261202-state` (0700),
nyugták 0600. A lock párhuzamos futást tilt. Az `intent.json` írás előtt készül;
`append-committed.json` a DB-válasz után; `receipt.json` csak teljes visszaellenőrzés
után. Kapcsolatszakadáskor a commit kimenetele ismeretlen lehet. Pontosan ugyanaz
a parancs biztonságosan ismételhető: ugyanahhoz a PK/hashhez nem kerül új sor.
Utóellenőrzési hibánál a mentett bizonyítékot nem töröljük. Az append-only
védelem megmarad; korábbi nyugtát csak sikeres ismételt ellenőrzés írhat felül.

## Ellenőrzés és korlátok

- 17 helperteszt: bemeneti és terveltérés, root/elfogadási kapuk, SQL-idézés,
  írás előtti leállás, tranzakcióhiba és commit utáni hiba nyugtái.
- Valódi, hálózat nélküli PostgreSQL 16: késői hiba teljes rollbackje;
  hat tiltott írás/DDL jogosultsági hibája; korlátozott szerep; szereptörlés;
  idempotens ismétlés; ütközés megőrzése; SQL-injekciós szöveg pontos visszaolvasása.
- A tényleges éles backend image `DatabaseRuntime`/`P1DayArtifacts` olvasója
  sikeresen visszaolvassa a laborban mentett pontos dokumentumot.
- `live-preflight.json`: sikeres éles, csak olvasó ellenőrzés.
- `readonly-preview.json`: teljes felülvizsgált terv és részleges napi dokumentum.
- Eredeti 785 forrásfájl és korábbi lezárt csomagok változatlanok.

Az augusztus 28-i éves szaldóforduló felhasználói tényként rögzítve a
`customer-settlement-facts.json` fájlban. Konkrét év, árak, fix díjak és a későbbi
bruttó váltás dátuma ismeretlen. Ezek nélkül nem keletkezik kitalált tarifa vagy
éves pénzügyi eredmény. A szűk EN-03 kiadás éles, teljes terméklezárása és a
hosszabb megfigyelés továbbra nyitott; Grott/auth halasztott, fizikai site off.
