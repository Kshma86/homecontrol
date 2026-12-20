# Site-alap – teljes preflight nyugta, 2026-12-01

A felhasználó a saját szervertermináljából bemásolta a teljes root preflight sikeres JSON-kimenetét; ez felhasználótól kapott bizonyíték, nem az agent saját root futtatása. Az eredeti JSON a [nyugtában](root-preflight-success.json), az aktuális kiadási állapot a [státuszban](release-status.json) található.

A [kiadási csomag](../site-foundation-20261130/README.md) manifest-hash-e pontosan egyezik a nyugtával. Mind a 79 kiadási és 121 éves fejlesztési fájl sealje ellenőrzött, a Compose az előkészített alapállapottal egyezik. A lezárt csomagok és bennük az előzetes státusz változatlanok; az új eredmény itt él.

A nyugta szerint `release_ready=true`, `protected_env_resolved=true`, `can_deploy_now=true`, mind a négy vezérlési darabszám 0. PostgreSQL16, 079/P1 eredetoldaltábla és nézet jelen, parent append-only, site-táblák még nincsenek. P1: 102 195 minta, 114 155 520 byte.

Ez az ellenőrzés időpontjának állapota. Élesítés nem történt, erre új engedély sem érkezett. Következő a külön engedélyezett karbantartási ablakban végzett deploy, amely friss teljes preflightot és nyugalmi ellenőrzést futtat. A backend/ingest várható megszakítása kb. 3 perc, hiba/visszaállás hosszabbíthatja; nem pufferelt P1-minták kimaradhatnak.

Ez a lépcső három image és az üres additív 080/081 séma kiadása. Site/power/aggregáció/storage kikapcsolva marad; az operátori konfiguráció, valódi PV-idő/eredet és a teljes funkció aktiválása külön feladat.
