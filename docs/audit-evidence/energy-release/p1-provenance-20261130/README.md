# P1 eredetmegőrzés – szűk kiadásjelölt

2026-11-30. [PROD-LOG-023](../../../../HC_PRODUCT_READINESS_AUDIT.md#prod-log-023), [PROD-LOG-024](../../../../HC_PRODUCT_READINESS_AUDIT.md#prod-log-024).

**A kiadási artifactok és a célzott próbák elkészültek. Új élesítés nem történt.** Az első, felhasználó által rootként futtatott preflight `resolved_environment_drift: backend` hibával állt meg. Az ellenőrzőben azóta javítottuk a Compose JSON-kimenetének dollárjel-escape kezelését; a téves eltérés három saját, el nem indított konténerrel reprodukálva és javítva. A valódi értékeltérés továbbra is tiltó hiba, csak a változónevek jelennek meg. A védett env-fájlokat feloldó teljes root preflight **ismétlése szükséges**, sikerét még nem állítjuk. [Javítás és bizonyíték](preflight-environment-fix.json), [első root eredmény](../p1-provenance-20261130-execution/root-preflight-env-failure.json).

## Pontos hatókör

P1 measured/simulated/unknown eredet tárolása a meglévő mintasor mellé, atomikus parent/sidecar írással; eredettudatos energia-/fázis-/szaldóolvasók, élő P1-diagnosztika és UI-jelzések. Régi sidecar nélküli adatok unknown maradnak, nincs visszamenőleges measured-besorolás. Szimuláció nem kerül a mért összesítésekbe; a kiadói azonosság nem lesz automatikusan authenticated. A régi unknown előzmény továbbra is olvasható, ezt a felület jelzi.

A későbbi közös site ledger/mérleg/power/readiness, a 080/081 migráció és flagjeik **nem részei ennek a kiadásnak**. Nincs új PV-kapcsolat vagy fizikai eredetigazolás, akkumulátor, firmware, tarifa vagy vezérlési változtatás. A meglévő Growatt-kis kiadás marad; runtime utóellenőrzése december 1-jére halasztott.

## Kiadási bizonyíték

| Kapu | Eredmény |
|---|---|
| Konkrét backend-image P1 regresszió | **241 teszt**, 0 failure/error/skip |
| Konkrét image-ek + PostgreSQL16.15 | **13 provenance + 4 forrásváltási SQL-teszt**, 0 failure/error/skip |
| Szűk frontend teljes Node-készlete | **315 teszt**, 0 fail/cancel/skip; Vite-build sikeres |
| Tényleges frontend runtime image | nginx HTTP200, új index és mind a **76 dist-fájl** hash-e egyezik |
| Átállító segéd | **18 hermetikus eset**: mentés/stop sorrend, aktív ciklus, hibás preflight/migráció/startup, konkurens Compose-szerkesztés, visszaállítás, seal, env/mount eltérés, ismételt deploy, atomi fájlhiba, dollárjel-dekódolás és titokmentes diagnosztika |
| Compose-env összevetés | Compose **5.7.0**, raw env-fájl / normál env-fájl / inline környezet; három saját, hálózat/mount nélküli, el nem indított konténer tényleges Config.Env értékei egyeznek a javított feloldással; valódi értékeltérés felismerve, takarítás igazolt |
| Méretezett séma | **250 000 parent + 50 000 sidecar**, 683 MB kicsomagolt field JSON, kb. 331 MB parent-tárhely |
| 079 migráció régi írózár mellett | 55P03, kb. **5,01 s**; nincs félkész sidecar. Szabad táblán kb. **8 ms**, idempotens replay, régi minták nem backfillezve |
| Valódi runtime lánc | A kiadási `/app` kód, valódi **wsgi:app**, eredeti Gunicorn-konfiguráció, ingest/MQTT/PG16.15 és korlátozott hc_app szerep |
| HTTP-terhelés ezen a korpuszon | Három első olvasás kb. **2,7–3,5 s**; 12 kérés / 4 kliens, maximum **12,29 s**, a felület 15 s-os GET-timeoutján belül |
| Új adatbázisba dump/restore | **250 001 parent + 50 001 sidecar** teljes sorhash-e és ACL-je egyezik, 200 000 unknown legacy sor megmarad |
| Tényleges régi image-ek visszaindítása | Új séma megmarad, régi backend és ingest healthy/ready, olvasók és új legacy írás működik; korábbi evidence megmarad |
| Éles szerkezeti preflight | Sikeres; 96 192 aktuális parent, kb. 109 MB, szerepek és 079 előtti séma jó; minden vizsgált aktív vezérlési ciklus 0 |
| Teljes production preflight | Első root futás backend-eltérést jelzett; az összehasonlító javítva, **teljes root ismétlésre vár** |

[Összesített kapustátusz](release-status.json), [pontos kiadási manifest](release-manifest.json), [image-bemenetek](runtime-files.json), [valós terhelés/migráció/restore/rollback](lab-v2/summary.json), [backend/SQL](tests-v2/summary.json), [Node/build](frontend-results/frontend-summary.json), [frontend runtime](frontend-image-check.json), [helpertesztek](helper-tests.log).

A terhelési eredmény korlátozott, szintetikus, lokális laborra érvényes, nem teljes host-SLA. PG16.15, saját tmpfs adatbázis, egy CPU a komponenseknek; a replay helper 2 GB-os memória- és 1,5 GB-os saját PG-tmpfs korlátot használ a két egyidejű adatbázishoz. Nincs production adatmásolat vagy éles credential. A régi radiátoros SQL-fixtúrák a korábbi laborban dokumentált szintetikus előfeltételeket adják; eszköz nincs, ütemezések inaktívak. A kötelező backend workerek nincsenek mockolva.

Köztes hibák megőrizve: `tests-v1` klienséből hiányzott két ingest-támogató modul (a runtime kód nem hibás); `frontend-initial` a már korábban azonosított Growatt-gyermek harness izolációja nélkül 312/315 lett; `lab-v1` 768 MB PG-tmpfs-e nem fért el a két adatbázissal. Az alkalmazásvédelmek nem gyengültek, a végleges próbák sikeresek. Az első izolált nginx-próba backend névfeloldás nélkül nem indult; a végleges smoke saját loopback-névvel futott, proxy- vagy hálózati konfiguráció módosítása nélkül.

## Artifactok és forrás

Mindhárom helyi image a tényleges futó alapra **egyetlen COPY-réteggel** épült. Image-konfiguráció, függőségek, Cmd/Entrypoint/User/healthcheck változatlan; nincs RUN/pip/letöltés. Backend: 9 P1-fájl; ingest: 6 P1-fájl; frontend: a szűk jelölt buildje. Pontos régi/új image-ID, régi Compose-ref és konténerazonosító a manifestben. A régi és új image-eket meg kell őrizni; image-prune kiadás közben nem végezhető.

A runtime a DEV-05 csomag felülvizsgált szűk részhalmaza. Hat frontend alkalmazásfájl és egy meglévő tesztfájl változik; további egy meglévő tesztharness javul. [Forrásjegyzék](source-reference.json), [payload](payload/), [frontend bemenetek](frontend-source-sha256.json), [76 fájlos önálló frontend dist](frontend-dist.tar.gz). A buildkörnyezet mind a 198 frontendfájlja az eredeti nyilvános whitelistből származik; nincs átvett rejtett env vagy credential. A root munkatér eredeti 785 alkalmazás-/tesztfájlja és az éles Compose változatlan.

## Utolsó, csak olvasó kapu

A szerver saját termináljában:

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/p1-provenance-20261130/release.py preflight
```

Nem élesít, nem készít mentést és nem módosít production fájlt/DB-t; titkokat nem ír ki. Ellenőrzi a sealt, eredeti Compose-/konténer-/forrásazonosságot, teljes feloldott env egyezést, régi és új image-eket, health/workereket, migráció előtti sémát és a laborhoz igazított DB-méretet. A `compose config` által a JSON-ba írt `$$` sorozatot egyszer dekódolja `$`-ra, majd pontos értékegyezést követel. Hiba esetén az összes érintett szolgáltatás hozzáadott/hiányzó/eltérő változóneveit adja vissza, értékek és értékhash-ek nélkül. `release_ready=true` a teljes kapu, `can_deploy_now=true` az éppen ellenőrzött vezérlési nyugalom. A `--structure-only` eredmény egyikre sem jogosít. Sikeres kimenet külön execution nyugtába rögzítendő; új kiadás előtt a helper mindig frissen ellenőriz, a bemásolt régi siker önmagában nem elég.

A javítás [patch-e](helper-env-fix.patch), [18 tesztje](helper-tests.log), [tényleges Compose-próbája](compose-environment-check.json) és annak [önálló szintetikus replay segédje](check_compose_environment.py) megőrizve. A replay a csomag `/tmp` másolatából futtatható, Docker-hozzáféréssel; meglévő saját projektet nem ír felül, image-et nem tölt le, konténert nem indít, csak saját tesztkonténereit törli. A korábbi 13 tesztes log és az eredeti csomag SHA256SUMS-a megmaradt. Az image-ek, alkalmazáskód, éles Compose és env-fájlok nem változtak; a korábbi alkalmazás-/DB-/frontendpróbák bizonyítékai változatlanok.

## Későbbi átállás – külön engedélyezett karbantartási ablakban

Ez a szakasz **végrehajtható eljárás, még nem végrehajtott élesítés**. A felhasználó eddig az élesíthető előkészítést kérte. Külön elfogadandó a tervezett kb. 3 perces backend/ingest megszakítás; hiba és rollback ezt meghosszabbíthatja. Nem garantált a nulla adatvesztés: a leállított ingest alatt nem pufferelt P1-publikálások kimaradhatnak, nincs állított automatikus visszajátszás. Backendcsere alatt nincs második éles vezérlő. Aktív öntözés, solar-pump, scheduler vagy power-session mellett a helper elutasít; a közeli ütemezett indulásokat az operátornak a karbantartási ablak kijelölésekor figyelembe kell vennie.

Az engedélyezett ablakban a konkrét művelet:

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/p1-provenance-20261130/release.py deploy --accept-maintenance-window
```

Sorrend: friss teljes preflight → vezérlési nyugalom → root-only Compose és `hc.utility_p1_*` custom pg_dump, archive-list ellenőrzés → ismételt nyugalom/Compose-hash → csak backend és ingest stop → explicit 079 SQL → kizárólag három image-mező atomi cseréje → csak backend/ingest/frontend `--no-deps --no-build --pull never --wait` → image/forrás/config/mount/health/workerek és kiszolgált frontend index → három új, tényleges P1 parent/sidecar érkezés. Nem indul broker/PG/Growatt vagy más függőségfrissítés. Az átállás tényleges idő-/eredményadata a root-only `maintenance/p1-provenance-20261130-state/transaction.json` fájlba kerül; nem tartalmaz jelszót. A mentett fájlok ugyanitt, 0700 állapotkönyvtárban/0600 fájlokban maradnak.

További átvétel: P1 UI eredetjelzései, adatfrissesség és összesítések ellenőrzése, hibák/readiness/erőforrás követése legalább három mintacikluson túl, majd másnap. A program kezdeti siker esetén sem állít be hosszabb megfigyelésből PASS-t. A halasztott Growatt-utóellenőrzés külön feladat.

## Visszaállítás

Indulási/migrációs/forrás-/config-/health-hiba vagy három új P1-sidecar hiánya automatikus visszaállítási kísérletet vált ki. A helper visszaállítja a mentett Compose-ot és a rögzített régi image-eket; a bővítő 079 séma és a már mentett eredetsorok **megmaradnak**. A régi kód együttműködését ezzel a sémával a valódi rollback-labor igazolja. Nem törlünk evidence-t és nem töltünk automatikusan régi DB-mentést az új mérések fölé.

Külön későbbi rollback ugyanebben az elfogadott ablakban:

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/p1-provenance-20261130/release.py rollback --accept-maintenance-window
```

Konkurens Compose-szerkesztést és megváltozott régi image-taget a helper nem ír felül; ilyenkor kézi egyeztetés szükséges. Megőrzött korábbi próbára a deploy nem indul újra vakon. A végső rollback nyugtáját és health/P1-frissességet külön ellenőrizni kell. A P1-dump külön vészhelyzeti referencia; teljes host-restore vagy fizikai állapot-visszaállítás nem része ennek a kiadásnak.

## Labor újrafuttatása

A `run_release_lab.py`, `run_tests.py`, `check_frontend_image.py`, `run_frontend.py` az itt megőrzött futások segédjei. Másold a teljes lezárt csomagot friss `/tmp` könyvtárba; `run_release_lab.py` és `run_tests.py` az image-ID fájlokat olvassák, production fallback és image-pull nincs. A `test-input.tar.gz` minden fájlja szintetikus/nyilvános, hash-ei a `test-input-sha256.json` fájlban; visszaállítás az explicit `/tmp/hc-p1-tests-20261130` inputhelyre kell, a csomag szerinti hash-ellenőrzéssel. Már létező tesztinputot ne írj felül ellenőrzés nélkül. Az outputnak új könyvtár kell (`--output /tmp/uj-eredmeny`). Frontend replayhez a `frontend-input.json` source/cache útvonalai és a lockkal egyező nyilvános offline cache szükségesek; eredeti bemenet a változatlan whitelist + frontend payload + dokumentált harness fix. A szintetikus 16 MB dump a futási `/tmp` kimenetben maradt; hash/restore eredménye tartós, nyers dump nincs a csomagba másolva.

A három image a konkrét szerveren érhető el; nincs registry-publikálás vagy hordozható image-archívum. Más hostra ez külön kiadási/telepítési feladat.
