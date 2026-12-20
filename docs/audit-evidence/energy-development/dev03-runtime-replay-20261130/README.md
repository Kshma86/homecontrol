# DEV-03 – Friss beépített runtime-jelölt és teljes PG-profil

2026-11-30, PROD-LOG-031. Az előző replay-optimalizálás **változatlan 860 fájlos
jelöltje** két új helyi image-be került. Nincs alkalmazásforrás-javítás vagy élesítés.
Az izolált MQTT → ingest → PostgreSQL → WSGI/Gunicorn → TCP HTTP lánc, a pozitív
lezárt órás replay-adatút és a teljes 20 PG-tesztmodul sikeres.

| Átvétel | Eredmény |
|---|---|
| Friss backend/ingest image | mindkettőben mind a 860 hash egyezik; nincs `/app` fallback |
| Backend Energy/P1/health/startup regresszió | 323 sikeres |
| Ingest közös Energy-regresszió | 249 sikeres, a backendkészlettel átfed |
| Teljes felfedezett PostgreSQL-készlet | 20 modul, 274 egyedi tesztazonosító, 0 failure/error/skip |
| Szokásos MQTT/HTTP folyamatlánc | 12 forgatókönyv, 127 HTTP-kérés |
| Lezárt órás történet/replay/HTTP | 9 forgatókönyv, 399 HTTP-kérés |
| Mindkét profil leállása/újraindítása | backend+ingest exit=0, OOM=false; hat energiatábla teljes hash-e egyezik |
| Végső takarítás | mind a 16 létrehozott E2E konténer-ID hiányzik, mind a hat saját label üres |

Az 526 kérés a két végső acceptance-szakaszé; restart/readiness kérések külön
vannak. A PG-készlet tényleges SQL-esetei mellett néhány séma-/szerződés-unit is
ugyanazon modulok része. Ez nem 274 külön fizikai eszközpróba.

## Új bizonyíték

A korábbi negatív eredet-/PV-idő-, szimuláció-, hibás csomag-, pozitív szintetikus
power-, rossz legújabb minta- és párhuzamos HTTP-próbák a friss image-ekkel is
sikeresek. A backend most a tényleges `wsgi:app` parancsról indul, egy nem
preloadolt workerrel és nyolc szállal; kötelező háttérfolyamatai aktívak.

A történeti profil külön klaszteren, **szintetikus restore-fixtúrából** indul.
A laboradmin egyetlen tranzakcióban importálja a történeti konfigurációt a
név szerint kikapcsolt, majd commit előtt visszakapcsolt insert guard mellett.
Közvetlenül utána ellenőrzi, hogy a normál visszadátumozás újra tiltott.
Ez nem konfigurációs onboarding vagy valódi, korábban mért történet bizonyítása.
A 363 normalizált történeti mintát a korlátozott `hc_app` író tárolja.

A tényleges API először `aggregate_incomplete`, házmérleg nélkül. Operátori lock
alatt a valódi P1 MQTT-csomag nyers sora és sidecarja kb. 0,07 s alatt commitol.
A friss replay 365 kiválasztott számlálómintát dolgoz fel; HTTP commit előtt nem
látja az új órákat. Utána nap/hó/év: **7200 s lefedettség, 5 kWh házfogyasztás,
−1 kWh hálózati mérleg, 0,75/0,6 arány**. Row-budget hiba minden sor/marker/óra/
kurzor állapotát megőrzi. Késői nyers minta után a régi rollup helyett hiányos
válasz érkezik; 366 soros replay helyreállítja a mérleget. 24 párhuzamos pozitív
lekérés és restart után is helyes. Fizikai/release hitelesítési flag végig false.

A **30 s szerveroldali cache** nincs megkerülve: a pending/available/pending/
available váltások kb. 30 s alatt jelentek meg. A `Cache-Control: no-store`
böngészőoldali fejléc ettől megmarad. A próba nem állít azonnali állapotváltást.

## Környezet és megőrzött eltérések

Az image-ek helyi immutable alapból, klasszikus builderrel, `--network none`,
`--pull=false`, pip/letöltés nélkül épültek. Kizárólag az explicit hash-lista
másolódott be; a régi `/src` és `/app` törölve. [Image-lock](image-lock.json),
[parancsok, importok, csomagok](candidate-image-verification.json).
Backend Python3.12/psycopg3.2.1, ingest Python3.11/psycopg2-binary2.9.13.
A tényleges runtime-könyvtárak egyeznek a lockkal; **pip 26.3** van az alapban
a lock 26.2.2 helyett. Ezek integrációs jelölt image-ek, nem végleges, minden
buildeszköz-verziójában egyező kiadási artifactok. Frontend-build most nem futott;
a frontend forrás változatlan, korábbi bizonyítéka a szülőláncban marad.

Minden PG-klaszter saját tmpfs-only, network none, publikált port nélkül. A broker,
alkalmazások és kliensek csak saját PG loopback névterét használják. Read-only
rootfs, cap-drop ALL, no-new-privileges, 512 MB/1 CPU/128 PID korlátok. Nincs éles
env/DB/credential, hostops-/Docker-socket, eszköz vagy fizikai parancs.
A PG-modulok külön-külön saját DB-t kaptak; P1-source a valódi ingest ABI-ban,
a többi a backendben futott. Nem követelünk két drivert egy image-ben.
A 063 kontakt- és radiátorkötési feltételeit explicit szintetikus fixture adja.
Ez nem háztartási kötésektől független friss telepítési vagy auth/TLS-átvétel.

- Az első WSGI-próba a korábbi harness túl szűk `reason=starting` elvárásán állt
  meg. A WSGI már létrehozta a bootstrap-szolgáltatást, ezért a helyes 503 válasz
  `bootstrap_ready=false` volt. A harness ezt is elfogadja; a hiányzó worker és a
  végső readiness ellenőrzése megmarad. Alkalmazáskód nem változott.
- A HC39 történeti fixture a 061-es sémánál megállt, miközben a mai read-only
  validator a 075 `scheduler_mode` oszlopát is kéri. Kizárólag a labor bootstrapja
  kapta meg a létező 075 migrációt; mind a 21 jogosultsági teszt újra sikeres.
  A végső 20 modulos összesítő a 19 eredeti PASS-t és ezt az új 21-es PASS-t egyesíti.
- Két globális cleanup-probe false lett, mert egy párhuzamos saját próba azonos
  labelje még aktív volt. A saját ID-hoz kötött takarítás lefutott. A végső külön
  ellenőrzés minden ID és label hiányát igazolja; a replay-helperben már
  profilfüggő labelek vannak. A köztes kimenetek változatlanul megőrzöttek.

## Visszaállítás és ismétlés

```bash
python3 -B docs/audit-evidence/energy-development/dev03-runtime-replay-20261130/restore_candidate.py --output /tmp/hc-runtime-review
```

A helper a szülő manifest/helper hash-ét és a teljes 860 fájlt ellenőrzi. Saját új
visszaállítás és build-context staging egyezése is bizonyított. Új futáshoz a teljes
lezárt csomag ellenőrzött másolatát használd új közvetlen `/tmp` könyvtárban,
új outputkönyvtárakkal. A négy helyi image és Docker-hozzáférés szükséges.

```bash
python3 -B /tmp/hc-runtime-lab/run_e2e.py --output /tmp/hc-runtime-full-results
python3 -B /tmp/hc-runtime-lab/run_e2e.py --profile history --output /tmp/hc-runtime-history-results
python3 -B /tmp/hc-runtime-lab/run_product_pg.py --source /tmp/hc-runtime-review --output /tmp/hc-runtime-pg-results
```

A történeti próba két, az aktuális helyi napba és hónapba eső lezárt órát igényel;
fix valós órás laborkörnyezet, nem időfüggetlen CI-fixture. Új image-hez
`stage_candidate.py --source ... --role backend|ingest --output /tmp/uj-context`,
majd a mellékelt Dockerfile, offline build és új iidfile/image-lock szükséges.
Az eredmény a most rögzített image-ID-kra vonatkozik.

## Következő kapu

A teljes éves app-replay kapacitáspróbája még hiányzik. Külön végleges image/
függőséglock, kiadási/rollback csomag és valódi PV-eredet/fizikai idő/operátori
konfiguráció szükséges. A mostani izolált siker nem site-élesítés vagy teljes
DEV-03/EN-02 terméklezárás. A P1 éles konténerei változatlanok, healthy/restart 0.
P1 hosszabb megfigyelés/UI-átvétel nyitott; Growatt runtime december 1-jén.
