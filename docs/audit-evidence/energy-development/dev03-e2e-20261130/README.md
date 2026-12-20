# DEV-03 – teljes Energy/P1 folyamatlánc laborban

2026-11-30. [PROD-LOG-022](../../../../HC_PRODUCT_READINESS_AUDIT.md#prod-log-022).

**A valódi MQTT → ingest → PostgreSQL → Gunicorn/Flask → TCP HTTP lánc sikeres.** A végleges futás 12 forgatókönyvet és 131 HTTP-kérést tartalmazott, ebből 24 kérés nyolc párhuzamos klienssel. A backend és az ingest szabályos leállítása és újraindítása is sikeres; hat energiatábla teljes sorhash-e változatlan. **319 érintett backend-regressziós teszt sikeres, 0 failure/error/skip.**

Nincs alkalmazásforrás-javítás vagy élesítés ebben a körben. Ugyanaz a [860 fájlos integrációs jelölt](../dev03-integration-20261130/README.md) futott; az új backend teszt-image már a teljes szükséges függőségkészletet tartalmazza. A korábbi 49 SQL-, 7 Flask-route-, 561 Node-teszt/build és szintetikus restore eredménye történeti bizonyíték, ebben a körben nem futott újra.

## Eredmény és hatókör

| Ellenőrzés | Bizonyíték |
|---|---|
| 12 folyamatközi forgatókönyv, 131 TCP HTTP-kérés | [Végleges futás](acceptance-v3/summary.json), [esetenkénti eredmény](acceptance-v3/acceptance.log) |
| Indulás, bootstrap, valódi kötelező háttérfolyamatok, DB/MQTT health | A fenti futás `bootstrap_and_workers` esete; `/health/ready=200`, nincs hiányzó vagy hibás worker |
| P1 MQTT → legacy parent/sidecar + site ledger → HTTP | Négy P1 diagnosztikai stream measured, publisher identity unknown marad |
| HA PV MQTT → site ledger → HTTP | Két PV stream unknown, measured_at NULL; nincs hiteles házmérleg |
| Napi/havi/éves tényleges API | Insufficient evidence marad; havi/éves valós rollup olvasás, a nyitott aktuális óra nincs teljes órának feltüntetve |
| Szimuláció és hibás JSON utáni folytatás | Szimuláció eredete megmarad, mérlegből kizárt; a hibás csomag nem állítja le a következő helyes feldolgozását |
| Pozitív pillanatnyi mérleg | Külön, szintetikus normalizált háromcsatornás input, tényleges hc_app íróval: 2800 W ház, −400 W hálózati mérleg |
| Rossz legújabb minta és query-felülírás | A korábbi jó PV-mintához nincs visszaesés; `origin=measured` query nem ad bizonyítékot |
| Párhuzamos olvasás | 24 kérés, 8 kliens; sikeres válaszok és utána ready=200; ez rövid smoke, nem kapacitástanúsítás |
| SIGTERM, szabályos leállás | Backend és ingest exit=0, OOM=false |
| Ugyanezen konténerek újraindítása, DB megtartásával | [Újraindítás](acceptance-v3/restart.log), [előtte](acceptance-v3/snapshot-before.log), [utána](acceptance-v3/snapshot-after.log); hat tábla teljes sorhash-e egyezik |
| 319 érintett unit/regressziós teszt | [Összesítő és pontos tesztazonosítók](targeted-unit-summary.json), [napló](targeted-unit.log) |

[Rövid összesítő és nyitott kapuk](integration-summary.json), [image-lock](image-lock.json), [valós backendcsomagok és importútvonalak](dependency-lock.json), [forráshivatkozás és mind a 860 hash](source-reference.json), [integritás](final-integrity.json).

A pozitív 2800 W-os eset közvetlenül normalizált **szintetikus** mintákat ír a tényleges alkalmazásszereppel és tárolófüggvénnyel. Nem a HA-adaptert tanítja measured eredetre. A valódi adapteren végigment HA-fixtúra változatlanul unknown, fizikai idő nélkül. Még a szintetikus jó bemenet sem állítja igazra a physical_acceptance_verified/release_verified jelzőket. A havi/éves folyamatközi eset negatív, aktuális órás kimenet; teljes pozitív lezárt órát az előző kör 12 valódi aggregációs PG-esete vizsgált, ez a rövid próba nem állít új éves adatmennyiségű bizonyítékot.

## Izoláció és bemenetek

A PostgreSQL16 horgonykonténer `network none`, tmpfs-only, read-only rootfs, nincs host-mount vagy publikált port. A Mosquitto2.0.22, backend és ingest csak ennek a saját névterének loopbackjét használja. Nincs külső hálózat, Docker-/hostops-socket, production volume, production env, credential vagy eszköz. A kliens és alkalmazások read-only rootfs, cap-drop ALL, no-new-privileges, 512 MB / 1 CPU / 128 PID korláttal futottak. Kizárólag saját `/tmp` laborsegédek read-only bindja volt megengedett; az alkalmazásforrás image-be sütött `/src`, nincs régi `/app`.

A DB a rögzített HC-38 baseline-ból, explicit HC-07 059/060/kezdeti seed, HC-39 szerepprovision és 062–081 migrációból épült. A 063 régi radiátoros migráció konyhai kontaktot igényel: a labor ezt explicit **szintetikus** fixture-rel adta. A két regisztrált radiátoros kötés aktív marad a visszajelzés-lekérdező ellenőrzéséhez; nincs eszköz, élő adat vagy függő parancs. A többi eszköz és minden ütemezés inaktív. Ez nem általános, háztartási adatok nélküli új telepítési bizonyíték; a 063 környezeti függése fennmarad.

A backend és ingest ténylegesen a korlátozott `hc_app` szereppel futott, az admin kizárólag a labor séma/fixtúra-kliensében szerepelt. A trust DB-auth és az anonim MQTT kizárólag ebben a külső hálózat nélküli laborban él. Ez nem authentication/TLS átvétel. Gunicorn: valódi konfiguráció, egy nem preloadolt worker, nyolc HTTP-szál; a safety/scheduler és kötelező háttérfolyamatok nincsenek mockolva vagy megkerülve. A normál, kikapcsolt context-refresh funkció nem kap külön elfogadást.

A backend új alapja már tartalmazza a requests és hálózati monitor függőségeit, csomaglistája külön rögzített. A teljes backend 860 végleges forráshash-e ellenőrzött. Az ingest korábbi rögzített image-e a végleges jelölt mind az 528 Python/SQL bemenetével egyezik; az eltérő régi frontend-harness nem érinti. A sikeres image-build klasszikus Docker builderrel, helyi image-ID-ból, letöltés vagy pip nélkül történt. A BuildKit első próbája a csupasz image-ID-t registry-névként próbálta feloldani és sikertelen volt; nem ez építette a végleges image-et.

A cleanup csak pontosan létrehozott ID és saját label alapján állította le/törölte a labor konténereit, a DB a kliensek után szűnt meg. A végén egyetlen saját integrációs vagy regressziós konténer sem maradt. A 785 eredeti alkalmazás-/tesztforrás és a már éles Growatt-Compose hash-e változatlan. A Growatt tényleges runtime-ját a kérésnek megfelelően nem vizsgáltuk újra; december 1-jén következik.

## Megőrzött köztes hibák

- [initial](initial/summary.json): a teljes SQL-sor a 063 valódi kontaktelőfeltételén megállt. A séma vagy a migráció védelme nem változott.
- [startup-v2](startup-v2/summary.json): a Docker a névtér célját teljes konténer-ID-ra oldja fel; a laborguard ezt is explicit ellenőrzi.
- [startup-v3](startup-v3/summary.json): a korábbi célzott teszt-image-ből hiányzott a teljes backend requests függősége. Új, rögzített alapból teljes teszt-image épült.
- [startup-v4](startup-v4/summary.json): a minden eszközt inaktiváló fixture eltörte a regisztrált radiátoros feedback worker kötésellenőrzését. A két laborfixtúra aktív marad, parancs nélkül.
- [startup-v5](startup-v5/summary.json): az első teljes indulás és szabályos leállás sikeres.
- [acceptance-v1](acceptance-v1/summary.json): az első P1 egész másodperces ideje az aktiválás mikroszekunduma elé esett, helyesen before_revision lett. A fixture aktiválása egész másodpercre került.
- [acceptance-v2](acceptance-v2/summary.json): a hiányos szimulációs fixture eredeti meter source/CRC-jét a parser helyesen elutasította. A fixture most az eredeti szerződés szerinti simulator + CRC=false jelölést használja.
- [acceptance-v3](acceptance-v3/summary.json): valamennyi eset és az újraindítás sikeres; alkalmazáskód nem változott.

## Reprodukálás

A lezárt bizonyítékot ne írd felül: először ellenőrizd, majd a teljes csomagot másold új, közvetlen `/tmp` munkakönyvtárba. Az új outputkönyvtár nem létezhet.

```bash
cd /srv/docker/homecontrol/docs/audit-evidence/energy-development/dev03-e2e-20261130
sha256sum --quiet -c SHA256SUMS
cp -a . /tmp/hc-energy-e2e-replay
python3 -B /tmp/hc-energy-e2e-replay/run_e2e.py --output /tmp/hc-energy-e2e-replay-results
python3 -B /tmp/hc-energy-e2e-replay/run_regression.py --output /tmp/hc-energy-e2e-regression-results
```

Ehhez a négy rögzített lokális image és Docker-hozzáférés kell, az újrafuttatás nem tölt le. A replay az eredeti teljes backend és ingest image-ID-t használja. Ha valamelyik hiányzik, nincs csendes production fallback. Az alkalmazásjelölt a szülőcsomag restore helperével új `/tmp` könyvtárba visszaállítható. A `stage_backend.py` kizárólag annak hash-ellenőrzött 860 fájlját másolja új buildkontextusba, a mellékelt Dockerfile-lal. Új buildhez `DOCKER_BUILDKIT=0 docker build --network none --pull=false` és új saját iidfile/nyugta kell; új image-ID-t külön image-lockban kell átvenni. A jelen lezárt eredmény az itt rögzített image-ID-hoz tartozik.

## Következő kapuk

Nagyobb adatmennyiségű index-/zárolás-/kapacitás- és migrációs konkurenciapróba; teljes 20 PG-modulos és további termékregresszió; production-szerű restore/vegyes verzió; valódi PV-eredet/fizikai idő és operátori topológia; külön kiadási csomag. A teljes DEV-03, G20/EN-01/EN-02 és a kiadás kapui ettől még nem lezártak. Akkumulátoros fejlesztés nem része ennek a körnek.
