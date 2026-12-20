# EN-03 – eredményarchívum és ellenőrzött napi gyűjtés

2026-12-02, PROD-LOG-078. Izolált szerveroldali fejlesztési jelölt. Elkészült az eredmény és a kiválasztott napiadat-manifest összekapcsolt megőrzése, valamint a kézzel indítható, korlátos napgyűjtés. Az éles rendszer nem változott; nincs telepített séma, gyűjtő vagy új image.

## Eredmény megőrzése

Az új `hc.energy_tariff_cost_result` hozzáfűzhető tábla tárolja a szerver számítását, pontos kérését, árverzió-/hash-hivatkozását, a konkrét napi hash-eket tartalmazó manifestet, a megfigyelt lefedettséget/hiányjelzéseket, aktort és indokot. A tarifarevízióhoz adatbázis-idegenkulcs tartozik. A napiartifactok már meglévő append-only táblában maradnak; nincs több tíz megabájtos nyersmásolat az eredményben. Tulajdonosi UPDATE/DELETE/TRUNCATE is tiltott triggerrel. Runtime SELECT/INSERT, nyilvános jogok megvonva; a materializer nem írhat eredményt.

Csak a `daily_artifacts` út menthető, jelenleg a támogatott nettó/szaldós számítással. A nyers P1-előnézethez még nincs rögzített bemeneti pillanatkép, ezért az archiválása explicit422. Hosszú bruttó allokáció továbbra sincs kitalálva. Részleges eredmény is menthető, de hiányos összeg marad, nem nulla vagy teljes költség. Minden megőrzött modell becslés, nem szolgáltatói számla vagy igazolt teljes házmérleg.

Az előnézethez a szerver stabil `archive_fingerprint` értéket ad. Ez az eredményt, tarifát, inputot, manifestet és bizonyítékot tartalmazza; az új HTTP-válasz ideje nem része. A mentés csak számítási kérést, az elvárt fingerprintet, indokot és UUID-t fogad el. Újraszámol szerveroldalon, eltérésnél409; a kliens nem küldhet kész költséget vagy aktort. Elveszett válasz esetén azonos UUID és kérés az eredeti rekordot adja vissza, újraszámolás nélkül. Eltérő kérés/aktor/indok ugyanazzal az UUID-val409. Párhuzamos mentés tranzakciós zárral és unique kulccsal egy rekord.

Olvasáskor a dokumentum hash-e és belső referenciái ellenőrzöttek, legfeljebb2MB-os dokumentum menthető. A külön verify újraszámol az eredeti napi/árpinekkel, és `matches` értéket ad; eltérés nem írja felül az archívumot. Ez a jelenlegi számítási implementációval való egyezést ellenőrzi, nem régi futtatható programverzió archiválása. A listázás legfeljebb100 metaadatrekordot lapoz `(created_at,result_id)` kulccsal; nem olvas100 nagy dokumentumot és nem választ automatikusan eredményt.

### Új API az `/api/utility/energy-cost` alatt

| Módszer | Útvonal | Hatás |
|---|---|---|
| POST | `/contracts/<id>/archives` | Explicit archiválás, szerveroldali újraszámítással |
| POST | `/contracts/<id>/archives/history` | Csak olvasó metaadatlista, `{limit,before}` |
| GET | `/contracts/<id>/archives/<uuid>` | A megőrzött rekord visszaolvasása |
| POST | `/contracts/<id>/archives/<uuid>/verify` | Csak olvasó újraszámítás, üres JSON-objektummal |

A mentés törzse: `{preview_request,expected_fingerprint,request_id,reason}`. A `preview_request` az eddigi explicit napi estimate-kérés. A már meglévő authorizer, no-store, strictJSON, méretkorlát, szerveraktor és Origin/header/Fetch-Site határ változatlan. Az új archívum-útvonalak az opt-in appadapterhez bekötöttek. A capability `archive_enabled` és `archive_modes` mezőket ad; az estimate továbbra is `persisted=false`, és külön `archive_supported` értéket jelez. A collector nem érhető el böngészős route-on.

**A frontend ebben a körben változatlan:** nincs még Mentés az archívumba / előzmény / verify kezelőfelület. A jelenlegi kártya helyesen továbbra is nem archivált előnézetet mutat. Az új API-t valódi HTTP-vel teszteltük; ez nem új archívumgomb böngészős átvétele.

## Ellenőrzött napgyűjtés

A `DayCollection.plan` DB-kapcsolat nélkül konkrét source/start/end és SHA alapján tervet készít. Az intervallum UTC-éjféltől UTC-éjfélig, jobb oldalon kizáró határral értendő. Legfeljebb31 nap, csak már lezárt UTC-nap. Az alkalmazáskor újra ellenőrzött tervhash kötelező. Az órát UTC-re normalizálja, így egy helyi éjfél nem minősíti késznek az éppen folyó UTC-napot.

Az apply minden napot külön, a meglévő korlátos read-only P1-olvasóval gyűjt és a hozzáfűzhető napiartifacttárba ment. Ugyanaz a tartalom idempotens. Késői új adat külön hash-t kap, a korábbi pin és archivált eredmény megmarad. Hiba esetén leáll, visszaadja a már elkészült napokat és a hibás napot; nem állít teljes batch-atomikusságot. Újrapróbálható. Üres/hiányos nap is hiányos bizonyíték, nem teljes mérés.

A kézi `energy_tariff_collect_cli.py` csak `apply --accept-write --plan-sha256 ...` esetén olvassa az `ENERGY_TARIFF_COLLECTOR_DSN` változót. A meglévő DatabaseService szerepellenőrzője külön `hc_energy_materializer` szerepet követel: nem owner/CREATE/tagsággal rendelkező runtime, csak P1-view SELECT és napiartifact SELECT/INSERT. A szokásos hc_app nem kap napiartifact-írásjogot. DSN vagy nyers kivétel nem kerül a JSON-ba. Nincs scheduler, automatikus backfill, production gyűjtés, hálózati átállítás vagy eszközparancs.

## Ellenőrzés

**225 teszt / 0 hiba / 0 kihagyás**, mind újra lefuttatva az aktuális backendimage környezetében, külön PG16/tmpfs laborban:189 korábbi és36 új. [Eredmény](checks-final2/result.json), [napló](checks-final2/tests.log). A valódi DatabaseRuntime/hc_app és külön HC-39-kompatibilis materializer szerep is ellenőrzött.

Mentés/visszaolvasás/verifikáció, idempotens/párhuzamos retry, kérés- és aktorütközés, új ár/napi változat utáni régi eredmény, algoritmuskimenet eltérésének jelzése, hashhiba, scope, részleges/nemnullázott összeg, tilos raw archívum, lapozás, no-store és authorizer; tulajdonosi mutációk és FK-védelem; collector aktuális/future/rossz UTC-határ/31napkorlát, tiszta plan, részleges előrehaladás, valódi gyűjtés/idempotencia/késői változat, CLI elfogadás/terv/DSN/szerep és titokmentesség sikeres. A korábbi366napos raw-P1-jog nélküli éves próba is megmaradt.

Az első futásban az új idegenkulcs a régi törlésvédelmi tesztben a trigger előtt utasította el a sima TRUNCATE-ot. Az eredeti bizonyíték változatlan; ebben a jelöltben a korábbi teszt már `TRUNCATE ... CASCADE` mellett igazolja a trigger tiltását, és új próba ellenőrzi a sima TRUNCATE FK-tiltását. Az első napló megőrzött. Egy sikeres223tesztes kör után az UTC-cutoff és lapozó-időbélyeg két további határesete került a végleges225-be.

**Valódi Chromium1440/390 px és HTTP/SQL:** a változatlan teljes frontend regressziós próbája és ugyanabból a böngészős munkamenetből az új archívum-API mentés/retry/read/verify/history lánca sikeres. Az eredmény szintetikus nettó70,00, a bruttó75,00 előnézet is működik. [Jegyzőkönyv](browser-final/browser.json), [SQL/konténer](browser-final/result.json). A tényleges app tarifa-hookjának AST-csomópontjai, valós DatabaseRuntime/hc_app, új API és izolált PG működtek; nem teljes termékworkerindítás vagy új kiadásiimage-átvétel. A többi GET csak olvasó élő API-proxy, más írás tiltott. A szándékos CAS409/ismert AI503 és a tesztlezárási háttérHTTP-k külön rögzítettek.

Eredeti785 forrás és11 korábbi lezárt csomag változatlan: [megőrzés](preservation.json). A szülő20 payloadfájljából17 változatlan; módosult az API, az adapter és a fent leírt régi teszt. Hat új fájl, összesen26payload. Az app.py és frontend változatlan a korábbi jelölthöz képest. A640 frontendteszt/build korábbi bizonyítéka átvett, nem újrafuttatott. Négy éles alkalmazáskonténer a laborok előtt/után egyezik; minden labor eltávolítva.

## Ismétlés

```sh
python3 -B docs/audit-evidence/energy-development/tariff-archive-20261202/restore.py --output /tmp/hc-tariff-archive-new
python3 -B docs/audit-evidence/energy-development/tariff-archive-20261202/run_checks.py --payload /tmp/hc-tariff-archive-new --output /abs/path/to/new-checks
python3 -B docs/audit-evidence/energy-development/tariff-archive-20261202/run_browser_lab.py --dist /srv/docker/homecontrol/docs/audit-evidence/energy-development/tariff-ui-20261202/checks-frontend/dist --output /abs/path/to/new-browser-output
```

Új célkönyvtárak, rögzített helyi image-ek és Docker-hozzáférés szükséges. A kézi collector `plan --source esp-p1-1 --start <lezárt-UTC-nap> --end <kizáró-UTC-nap>` formát használ. Éles apply-parancs/DSN/beállítás ebben a csomagban nincs előkészítve vagy futtatva. A teljes bizonyíték SHA256SUMS alapján lezárt.

Következő: a megőrzött eredmények kezelőfelülete, majd aktuális forrásokra épített kiadásiimage/migráció/jogosultság/preflight/rollback és teljes startup-átvétel; az első éles napgyűjtési intervallum külön ellenőrzése. A tényleges díjak/szerződési időszak/bruttóváltási dátum még hiányzik. EN-03 nincs teljesen lezárva, auth/Grott halasztott, fizikai site off.
