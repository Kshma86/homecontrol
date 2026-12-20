# Site-alap – teljes preflight nyugta, 2026-12-01

A felhasználó a saját szervertermináljából bemásolta a teljes root preflight sikeres JSON-kimenetét; ez felhasználótól kapott bizonyíték, nem az agent saját root futtatása. Az eredeti JSON a [nyugtában](root-preflight-success.json), az aktuális kiadási állapot a [státuszban](release-status.json) található.

A [kiadási csomag](../site-foundation-20261130/README.md) manifest-hash-e pontosan egyezik a nyugtával. Mind a 79 kiadási és 121 éves fejlesztési fájl sealje ellenőrzött, a Compose az előkészített alapállapottal egyezik. A lezárt csomagok és bennük az előzetes státusz változatlanok; az új eredmény itt él.

A nyugta szerint `release_ready=true`, `protected_env_resolved=true`, `can_deploy_now=true`, mind a négy vezérlési darabszám 0. PostgreSQL16, 079/P1 eredetoldaltábla és nézet jelen, parent append-only, site-táblák még nincsenek. P1: 102 195 minta, 114 155 520 byte.

Ez az ellenőrzés időpontjának állapota. A felhasználó az élesítést és a jelzett karbantartási ablakot engedélyezte („rendben, mehet azélesítés”). Az agent a jóváhagyott deploy-parancsot elindította, de a sudo `a password is required` hibával, exit=1 eredménnyel megállt. A helper nem indult el, élesítés és production módosítás nincs. Ez szerveroldali sudo-hitelesítési akadály, nem automatikus engedélyezési felülvizsgálati elutasítás. A már engedélyezett parancsot a saját szerverterminálból kell futtatni; új élesítési engedély nem szükséges. A helper friss teljes preflightot és nyugalmi ellenőrzést futtat. A backend/ingest várható megszakítása kb. 3 perc, hiba/visszaállás hosszabbíthatja; nem pufferelt P1-minták kimaradhatnak.

Ez a lépcső három image és az üres additív 080/081 séma kiadása. Site/power/aggregáció/storage kikapcsolva marad; az operátori konfiguráció, valódi PV-idő/eredet és a teljes funkció aktiválása külön feladat.

## Engedélyezett indítás a saját szerverterminálban

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/site-foundation-20261130/release.py deploy --accept-maintenance-window
```

Ez ténylegesen élesít. A végső JSON-kimenetet kell visszaadni; a jelszót kizárólag a saját terminálodba írd. Az indítási kísérlet nyugtája: [engedély és hozzáférés](deployment-authorization-and-access.json). A korábbi preflight-állapot és seal `pre-deploy-authorization-*` fájlokban megmaradt.
