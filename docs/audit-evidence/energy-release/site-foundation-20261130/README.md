# Energy site-alap – kiadási csomag, lezárva: 2026-12-01

Három külön, offline épített image, az új site API/UI és üres 080/081 séma.
**A site-adatgyűjtés, power, aggregáció és tároló aktiválása nem része ennek a
lépcsőnek.** A meglévő P1 eredetmegőrzés tovább működik; a site API/UI kikapcsolt
állapotot jelez. Konfigurációs revízió, régi adat feltöltése, PV measured-besorolás,
akkumulátoros fejlesztés, firmware és fizikai vezérlés nincs benne.

A csomag lokális artifact; nincs registry-publikálás vagy végrehajtott élesítés.
A teljes, védett env-fájlokat feloldó root preflight eredménye még szükséges.
A `release-status.json` a lezáráskori előkészítési pillanatkép; későbbi root
nyugtát külön végrehajtási könyvtárban kell megőrizni, a csomagot ne írd át.

## Artifact és ellenőrzések

- Backend 13 átnézett Energy-modul, ingest 5 modul; a jelenlegi image-ekre épülnek.
  A két nem ide tartozó backupsegéd a már éles változatán marad. Pontos scope és
  hash-ek: `scope-review.json`, `release-image-manifest.json`, `release-manifest.json`.
- Mindhárom image teljes konfigurációja változatlan: parancs, entrypoint, UID,
  env-definíció, working directory, healthcheck. A korábbi alaprétegek megmaradnak.
- Backend/ingest minden `requirements.lock` verziója egyezik, pip 26.2.2 is.
  A wheel hivatalos PyPI-forrásból, a meglévő security-lock SHA256-jával egyezik;
  telepítés csak a saját image-ekben, `--no-index --no-deps` módban történt.
- A már éles P1-frontend forrásnyugtájához képest csak 10 Energy runtime-fájl
  és a hozzájuk tartozó tesztek változtak; package-lock/build/Nginx változatlan.
  Részletek: `frontend-scope-review.json`.
- 561 frontend Node-teszt és Vite-build; a tényleges Nginx HTTP-index és mind a
  76 kiszolgált dist-fájl hash-e egyezik, régi bundle nem maradt. Nincs új browser-e2e.
- Új image-eken 12 teljes MQTT/HTTP és 9 pozitív történeti/replay forgatókönyv;
  saját healthcheckjeik healthy-k, szabályos leállás és restart után hat energiatábla
  teljes sorhash-e egyezik. Külön kikapcsolt profil és régi image-es rollback is
  ellenőrzött, az új 080/081 séma mellett is új P1 parent/sidecar érkezett.
- A kiadási helper 23 hermetikus tranzakció/hiba/rollback tesztje sikeres.
- Az éves app-replay és új klaszteres restore végleges nyugtája:
  `annual-capacity-summary.json`; részletes labor a fejlesztési testvércsomagban.
  Az éves próbában futó nyolc lényegi Energy-modul és a kiadási modulok byte-azonosak.

A teljes 20 PG-modulos/274 tesztes és 323/249 unit átvétel a változatlan
`dev03-runtime-replay-20261130` szülőben marad; most nem futott újra az egész készlet.
A kiadási overlay célzott saját runtime-próbái a tényleges `/app` kódot használják.
A `/src` csak ellenőrzött tesztfixtúra és SQL-mount. A pozitív lezárt órás eset
szintetikus történeti restore-fixtúra, nem PV-fizikai bizonyíték. A 30 s
szervercache megmarad. Külső hálózat nélküli tmpfs-only saját PG/MQTT namespace,
read-only rootfs és erőforráskorlátok; nincs production env/DB/kötet a laborban.

## Következő, csak olvasó lépés

A saját szerverterminálban futtatható, és a végső JSON-t kell visszaadni:

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/site-foundation-20261130/release.py preflight
```

Ez nem élesít, nem módosít adatbázist, nem ír ki jelszót. A védett Compose-env
fájlok feloldásához sudo szükséges; az agent `sudo -n true` próbája jelszóigénnyel
megállt. A jelszót kizárólag a saját terminálodba írd.

A teljes preflight ellenőrzi a csomagot, az aktuális Compose-ot és három konténer
ID/image/health állapotát, image-konfigurációt/alaprétegeket, változatlan env-et,
forráshash-eket, backend readiness-t és a DB-alapot. Követelmény: meglévő 079/P1
sidecar és append-only jog, négy site-tábla még nincs, site-flagek kikapcsolva.
Aktív vagy korábban részben létrehozott site-ra ez az első lépcső nem fut rá.
`release_ready=true` a teljes ellenőrzés sikere; `can_deploy_now` külön nyugalmi
kapu. Az ellenőrzés időhöz és a rögzített alapállapothoz kötött.

## Későbbi, külön engedélyezett élesítés

A tervezett backend/ingest megszakítás kb. 3 perc, hiba/rollback hosszabbíthatja.
Nem pufferelt P1-publikálások kimaradhatnak; automatikus visszajátszást nem állítunk.
Aktív öntözés, solar-pump, scheduler vagy power-session mellett a helper megáll.
Friss teljes preflight és egyeztetett karbantartási ablak után:

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/site-foundation-20261130/release.py deploy --accept-maintenance-window
```

Sorrend: friss preflight/nyugalom → root-only Compose- és `hc.utility_p1_*` mentés,
archive-list ellenőrzés → újabb nyugalom/Compose-hash → csak backend+ingest stop →
080 és 081 explicit additív SQL → kizárólag három image-mező atomi cseréje →
csak backend/ingest/frontend `--no-deps --no-build --pull never --wait` →
image/forrás/config/mount/health/readiness, site disabled és frontend-index →
három új P1 parent/sidecar. Nincs env-módosítás vagy háttérben aktivált site.
A nyugta és mentés `maintenance/site-foundation-20261130-state` alatt root-only.

## Visszaállítás és korlát

Indulási/migrációs/disabled-API/P1-frissességi hiba automatikus rollback-kísérletet
indít. Régi Compose és rögzített régi image-ek állnak vissza; az additív 080/081
séma megmarad. Nincs DROP vagy régi dump visszatöltése az új mintákra.
A régi image-ek együttműködése az új sémával laborban igazolt. Kézi rollback ugyanabban
az elfogadott ablakban `release.py rollback --accept-maintenance-window` paranccsal.
Konkurens Compose-szerkesztést a helper megőrzi és kézi egyeztetést kér.

A P1-dump nem teljes host-mentés. Részleges migráció után az első kiadás preflightja
már nem használható vakon újra; állapot/nyugta alapján külön folytatás kell.
A site későbbi aktiválása külön konfigurációs/kiadási lépcső: valódi mérési határ,
topológia, forráskötések és PV-fizikai idő/eredet szükséges. A Growatt runtime
december 1-jei utóellenőrzése külön következő feladat; ez a csomag nem módosítja a pollert.
