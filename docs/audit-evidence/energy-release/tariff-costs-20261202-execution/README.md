# EN-03 tarifa-/költségkiadás – éles átvétel

2026-12-02, PROD-LOG-082. **A kiadás éles, kezdeti átvétele sikeres.** A felhasználó a szerver saját termináljában futtatta a jóváhagyott deploy-parancsot; a teljes bemásolt JSON feldolgozva, a kiadási sémaelvárással egyezik. [Felhasználói nyugta](user-deploy.json), [forrásnyugta](receipt-source.json).

Az agent külön lefuttatta a lezárt helper csak olvasó `verify` műveletét. A két jelölt image fut és healthy,164backendhash, ready/workers, új séma/típus/constraint/index/trigger/függvényhash/runtime-public jogok és ténylegesen kiszolgált frontendindex ellenőrzött. Az ár/eredménytábla runtime SELECT/INSERT, napiartifact csak SELECT; nincs runtime owner/mutációs jog. Utility napi/éves szaldó/fázis/P1-history,20profil és fogyasztóeditor, disabled site és új tarifa-/archívum capability rendben. Az utóellenőrzés napi egyenlege4,649kWh, fázislefedettsége61599,432s/6101minta.14 másik konténer, köztük ingest/Growatt változatlan. [Független verify](agent-verify.json), [image-/konténernyugta](containers.json).

A felhasználói deploy-nyugta `production_changed=true`, `database_changed=true`, `phase=semantic_acceptance_passed`, `site_activation=false`. A backup Compose+hc-schema-only,216845byte, SHA048ea1bd…; a root-only mentést az agent nem olvasta ki. A hozzáadott séma és mentések rollback esetén megmaradnak.

## Éles böngészős, csak olvasó ellenőrzés

Valódi1440/390px Chromium, az éles3000port tényleges assetjei és API-ja, nincs statikus/API-injektálás. A panel megnyitható, capability/legacy_shared/archívum elérhető, napi gyűjtés kikapcsolt. Ismeretlen próbaszerződés GET és üzletileg csak olvasó archívum-history POST sikeres, üres díj/időszak mezők és előnézet nélküli letiltott mentés rendben. Más POST/telemetria és külső eredet blokkolt; tarifa-, archívum- vagy eszközírás nem történt. JS-hiba és vízszintes túllógás nincs, mobil megjelenítés vizuálisan is ellenőrzött. [Böngészős jegyzőkönyv](browser.json), [mobil archívum](live-archive-390.png), [script](browser-readonly.cjs).

A tényleges mentés/idempotencia/újratöltés/verify és pénzreferenciák továbbra is a kiadás előtti szintetikus labor bizonyítékai; nem írtunk tesztdíjat vagy teszteredményt az éles adatbázisba. Az agent utóellenőrzése és böngészős próbája csak olvasó.

## Nyitott rész

`longer_observation_complete=false`. Konkrét szerződési díj/időszak/bruttóváltási dátum még nincs megadva. A napi gyűjtő `collection_enabled=false`, külön materializer-provisioning/ellenőrzött lezártUTC-napi terv kell; nem indult automatikus gyűjtés/backfill. Hosszabb megfigyelés és az első kontrollált napgyűjtés következik. EN-03 teljes terméklezárása még nincs, auth/Grott halasztott, fizikai site off.

[Lezárt kiadás](../tariff-costs-20261202/README.md), [teljes preflight](../tariff-costs-20261202-full-preflight/README.md). A korábbi lezárt csomagok változatlanok, ez külön végrehajtási nyugta.
