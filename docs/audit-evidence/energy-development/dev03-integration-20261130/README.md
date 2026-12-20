# DEV-03 – valódi Energy/P1 integrációs labor

2026-11-30. [PROD-LOG-021](../../../../HC_PRODUCT_READINESS_AUDIT.md#prod-log-021).

**49 valódi PostgreSQL-teszt, 7 Flask-route teszt, 561 Node-teszt és a Vite-build sikeres.** A forrásadatbázis törlése után új klaszterbe végzett szintetikus pg_dump/pg_restore próba is sikeres. Ebben a körben nincs élesítés, éles DB-hozzáférés vagy eszközparancs; a Growatt utóellenőrzése a felhasználó kérésére december 1-jére marad.

| Profil | Eredmény / bizonyíték |
|---|---|
| P1 eredetmegőrzés, valódi SQL | [13 sikeres](energy-pg-final/test_energy_provenance_postgres.json) |
| Site/mérleg/legújabb minta, valódi SQL | [20 sikeres](energy-pg-final/test_energy_site_postgres.json) |
| Órás aggregáció és olvasók, valódi SQL | [12 sikeres](energy-pg-final/test_energy_site_aggregate_postgres.json) |
| Ingest psycopg2 forrásváltás/zárolás/rollback | [4 sikeres](p1-source-final/test_p1_source_postgres.json) |
| Valódi Flask test client, szintetikus szolgáltatások | [7 sikeres](http-results/http-summary.json) |
| Teljes kiválasztott frontend Node-suite | [561 sikeres, 0 failure/cancel/skip](frontend-results/frontend-summary.json) |
| React-renderpróbák | A fenti 561-ben a 6 site + 6 power + 4 readiness eset is lefutott |
| Frontend build | Vite sikeres; [önálló dist-archívum](frontend-dist.tar.gz), [fájlonkénti hash-ek](frontend-dist-sha256.json) |
| Szintetikus dump/restore új klaszterbe | [Sikeres, teljes sorhash és jogok egyeznek](restore-results/restore-summary.json) |

[Összesítő és nyitott kapuk](integration-summary.json), [rögzített image-ek](image-lock.json), [kapacitás és függőségek](dependency-preflight.json).

## Izoláció és a futás hatóköre

A labor csak helyben meglévő image-ekből épült, letöltés és pip-telepítés nélkül. A régi `/app` törlődött a két új **teszt-image-ből**, majd az explicit 860 fájlos candidate forrás került `/src` alá. Régi production kódra/importokra nincs visszaesés. A backend Python 3.12 + psycopg 3.2.1, az ingest Python 3.11 + psycopg2-binary 2.9.13; az ABI-k külön maradnak. Nem futott és nem kap PASS-t a mindkét drivert egyetlen image-ben megkövetelő általános runner vagy a teljes 20 PostgreSQL-modul.

A PG16 klaszterek modulonként külön, véletlen nevű konténerekben indultak, `--network none`, publikált port és host-mount nélkül, kizárólag tmpfs adattárral. A kliens csak a saját adatbáziskonténerének névterét osztotta. A konténerek read-only rootfs, cap-drop ALL, no-new-privileges és CPU/RAM/PID korlátokkal futottak. A takarítás kizárólag az adott run-ID-hoz és auditlabelhez tartozó konténert törölte. Éles credential, Docker-socket vagy production volume nem került a laborba.

A frontend a Dockerfile-ban rögzített Node24 image-en, hálózat nélkül futott. A megtalált helyi nyilvános npm-cache melletti package-lock hash-e egyezik a jelöltével; `npm ci --offline --ignore-scripts` a jelölt lockját használta. A forrás és cache read-only mount, az npm/node_modules/build kizárólag saját tmpfs munkatérben, az export külön labor-output könyvtárban volt. Az esbuild miatt a saját tmpfs exec jogosultsága szükséges.

A 7 HTTP-eset valódi Flask-route/szerializáció/header ellenőrzés szintetikus szolgáltatás-válaszokkal. Nem állít teljes backend processz + valódi DB + HTTP végpontláncot vagy auth/worker átvételt. A PG-tesztek külön a valódi recorder/storage/readerek SQL-jét futtatták. A fizikailag közös PV-idő/eredet továbbra sincs bizonyítva.

## Feltárt és javított tesztfixtúrák

**Négy tesztfájl változott, alkalmazáskód nem.**

1. A három új PG-tesztosztályon a `dict_row` plain függvényként osztályattribútumba került, ezért példányról olvasva Python `self`-et kötött hozzá. `staticmethod` megőrzi az eredeti psycopg callbacket. Az első 13-as próbában 9 siker/4 hiba volt; a hibás kimenet [megőrizve](provenance-initial/test_energy_provenance_postgres.log).
2. A tárolós „rossz legújabb minta” teszt a szolgáltatás milliszekundumra kerekített as-of pillanatával azonos másodpercre, de későbbi mikroszekundumra tette a mintát. A lekérdezés helyesen kizárta mint jövőbeli rekordot. A teszt most egy másodperccel a rossz rekord után olvas; a jövőbeli minták tiltása és minden eredeti értékállítás megmarad. A köztes [19/20 eredmény](energy-pg-v2/test_energy_site_postgres.json) megőrizve. Ez meglévő tárolós regresszió ellenőrzése, nem új akkumulátoros fejlesztés.
3. A kézi közműtörténet harness az Energy/P1 gyermekeket már helyettesítette, a külön tesztelt Growatt tile-t még nem. Ugyanabba a gyermekizolációba került; a gáz/villany megőrzési állítások és a Growatt saját tesztjei változatlanok. A [558/561 köztes eredmény](frontend-before-harness-fix/frontend-summary.json) megőrizve.

A frontend legelső próbájában a Docker tmpfs alapértelmezett noexec viselkedése megakadályozta az esbuild indítását. Ez környezeti hiba volt, nem alkalmazásregresszió; [első kimenet](frontend-initial-noexec/frontend-summary.json) megőrizve. A végleges offline futás exec tmpfs-en sikeres.

## Valódi mentésből visszaállítás

A szintetikus forrásban 1 measured, 1 simulated és 1 sidecar nélküli unknown rekord készült. Custom pg_dump után a forráskonténer megsemmisült; új PG16-klaszterben, a két ismert tesztszerep létrehozása után pg_restore történt. Mindhárom teljes parent/evidence rekord összesített SHA-256-ja azonos, az unknown nem kapott utólag eredetet. `hc_app`: SELECT/INSERT igen, UPDATE/DELETE nem; `hc_lab`: SELECT igen, INSERT nem. [22 KB-os szintetikus dump](restore-results/synthetic-provenance.dump), [hash és eredmény](restore-results/restore-summary.json). Ez nem éles adatmentés vagy production restore-bizonyíték.

## Forrás és reprodukálás

A [négyfájlos patch](changes.patch) a [korábbi PV-wire jelöltre](../dev06-pv-wire-20261130/README.md) épül. A restore helper a teljes hash-ellenőrzött szülőláncot automatikusan visszaállítja; kézzel nem kell a szülőpatcheket alkalmazni.

```bash
cd /srv/docker/homecontrol/docs/audit-evidence/energy-development/dev03-integration-20261130
sha256sum --quiet -c SHA256SUMS
python3 -B restore_candidate.py --output /tmp/hc-energy-integration-next
```

Végleges visszaállítás: `/tmp/hc-energy-integration-release-20261130`, mind a 860 forráshash ellenőrizve. A Python image-ek az utolsó frontend-only harness javítás előtt épültek: valamennyi Python/SQL bemenetük byte-azonos a végleges jelölttel, az egyetlen eltérő fájl `infra/frontend/tests/utility-history-state.test.mjs`. Ezt a [buildkori teljes hash-térkép](baked-python-source-sha256.json) és az összesítő külön jelzi; a Node-próba már a végleges frontendforrást használta.

A mellékelt `run_selected.py`, `run_restore.py`, `run_http.py` és `run_frontend.py` a dokumentált, rögzített image-ekkel való tényleges futások forrásai. A Python/SQL-profil például friss, nem létező output könyvtárral ismételhető:

```bash
python3 -B run_selected.py --module test_energy_provenance_postgres --module test_energy_site_postgres --module test_energy_site_aggregate_postgres --output /tmp/hc-energy-pg-recheck
```

A restore/HTTP/frontend segédprogramok saját `HERE` alatti, új eredménykönyvtárat használnak; ismétléshez a teljes bizonyítékcsomag ellenőrzött `/tmp` másolatát használd, a lezárt bizonyítékot ne írd felül. A frontend replayhez a `frontend-input.json` szerinti ideiglenes forrás- és cache-útvonal kell; ezek szükség esetén a visszaállított jelöltből és a rögzített, lockkal egyező nyilvános cache-ből újra előállítandók. Új image-build új image-ID-t adhat, ilyenkor külön image-lock és új ellenőrzési nyugta szükséges; nincs csendes production fallback.

## Következő kapuk

Teljes backendprocessz/worker/DB/HTTP integráció, további érintett regressziós profilok, migrációs zárolás/konkurencia és index-/kapacitásmérés nagyobb adatmennyiségen, production-szerű restore/vegyes verzió és kiadási csomag. A tényleges PV-eredet/fizikai idő és operátori topológia továbbra is szükséges a hiteles mérleghez. Az új Energy-funkciók nem élesek; a már éles Growatt kis kiadás változatlan.
