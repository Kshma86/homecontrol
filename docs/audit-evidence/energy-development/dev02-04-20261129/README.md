# DEV-02/03/04 – első izolált fejlesztési csomag

Dátum: 2026-11-29. Felelős: Codex. Nyilvántartás: [PROD-LOG-004](../../../../HC_PRODUCT_READINESS_AUDIT.md#prod-log-004).

Elkészült a visszaállítható forrásmunkapéldány, a tesztfuttató javítása és az Energy-mintakontraktus első változata. Az alkalmazáskód kizárólag `/tmp/hc-energy-dev-20261129-dev02-04` alatt változott. A megőrzött archívumból és patchből újra létrehozott `/tmp/hc-energy-dev-20261129-restored` példány is ellenőrzött. Éles alkalmazásforrás, konfiguráció, DB, broker és firmware nem változott; a projektgyökérben csak ez a bizonyítékcsomag és az auditnyilvántartás készült/frissült.

| Feladat | Eredmény | Állapot |
|---|---|---|
| DEV-02 | 785 explicit kiválasztott bemenet, fájlonkénti SHA-256, 1,6 MiB bemeneti archívum, kilenc fájlt érintő patch, visszaállítás és egyezésellenőrzés | Ellenőrzött az izolált forráscsomag hatókörében |
| DEV-03 | P1/Utility PG-regiszter, pontos DSN-nevek, Utility migrációk és korlátozott `hc_app` login, kötelező image-lock, két DB-driver előellenőrzése, baseline nélküli staging | Implementálva – Docker/PG/API/frontend ellenőrzésre vár |
| DEV-04 | `hc.energy.sample.v1`, 14 szintetikus minta, 17 kontraktusteszt, dokumentáció; négy konkrét mérleg-referenciabemenet DEV-06 számára | Folyamatban – mintakontraktus ellenőrzött; adapterleképezés még szükséges |

A futtatóban a P1 `P1_SOURCE_TEST_DSN`, a Utility `UTILITY_TEST_DATABASE_URL` változót kap. A Utility a saját migrációival előkészített teszt-DB-ben, `LOGIN NOINHERIT` alkalmazásszereppel futna; a P1-teszt maga készíti a saját sémáját. A PG-profiltérkép eltérése, hiányzó driver, üres tesztválasztás vagy kihagyás nem számít sikernek. Az image-lock hiánya hibát eredményez, nincs visszaesés az éppen futó production image-re. A test-only psycopg2-verzió a meglévő ingest lockból származik; új csomagletöltés vagy image-build nem történt.

A staging a felülvizsgált forráslista aktuális fájljait és a külön megnevezett új fájlokat másolja. Nem olvas r23-baseline-t, production környezeti fájlt, runtime DB-t, credentialt vagy map/cache állományt. Hiányzó kötelező bemenet, symlink és útvonalkijárat hibával megállítja. A standard policy pontosan két változást enged: az opcionális policy-kapcsolót és a policy JSON elhagyását; a deployed változat megtartja a kötelező policyt. Mindkettő teljes másolása megtörtént, a deployed 792 fájl hash-e egyezik a kiadásjelölt forrásjegyzékével.

A DEV-04 modell külön tárolja az eredetet, a fizikai/megfigyelési/fogadási időt, az egységet, a topológiát, a konfigurációverziót, a csatornahitelesítést és a CRC-bizonyítékot. Az ismeretlen eredet nem lesz automatikusan mért vagy hiteles. A meglévő `SIMULATED-METER` védelem megmarad. A JSON round-trip ellenőrzött; adatbázis-round-trip még nincs. A modell nem kapcsolódik a production ingesthez, nem ad fizikai végrehajtási jogosultságot, és nem implementál új energiamérleg-számítást.

Ellenőrzés a visszaállított példányon: **111 teszt, 0 failure, 0 error, 0 skip**. Bontás: 4 forrás-visszaállítási, 14 staging/runner, 17 új mintakontraktus és 76 meglévő energia/history/szaldó/P1-számítási teszt. A Python audit hook tiltja a socket connect/bind/DNS és gyermekfolyamat-indítás műveleteket. Ez a kiválasztott offline Python-ellenőrzés bizonyítéka, nem az egész kiadási tesztkészleté vagy egy Docker-laboré. A host Python 3.10.12 és a meglévő paho-mqtt 2.1.0; a végleges image-alapú függőségkörnyezet nincs átvéve.

A Docker `ps` továbbra is `permission denied` hibát adott. Nem történt jogosultságemelés, konténerindítás vagy hálózati alkalmazáskérés. A deklarált Compose bind-mountjai és a vizsgált hostops/systemd-források nem hivatkoznak az új `/tmp/hc-energy-*` munkapéldányokra; a másolatok nem osztanak inode-ot a 785 eredeti bemenettel. A tényleges futó mountok és hostkapacitás DEV-01 alatt továbbra is ellenőrizendők. Az éles konténerek látják a projekt `docs` könyvtárát, ezért itt kizárólag bizonyíték és megőrzött javítócsomag található; nincs innen indított service.

A nyilvántartás és a csomag tartalma:

- [source-selection.json](source-selection.json): eredeti bemenetek, méret és hash; nincs Git HEAD állítás.
- [input-source.tar.gz](input-source.tar.gz): csak a felsorolt, ellenőrzött bemenetek.
- [changes.patch](changes.patch): két módosított és hét új fájl teljes változása.
- [candidate-manifest.json](candidate-manifest.json): eredeti/új hash, patch- és archívumhash, 792 jelölt fájl.
- [checks-restored/offline-test-summary.json](checks-restored/offline-test-summary.json): a végleges 111 teszt azonosítója, számai és naplóhivatkozásai.
- [restoration-and-staging.json](restoration-and-staging.json), [deployed](staging-deployed.json) és [standard](staging-standard.json) staging-manifestek: egyezés és policy-eltérés.
- `checks-initial/`: korábbi, 110 sikeres tesztet tartalmazó fejlesztésközi futás; a végleges bizonyíték a `checks-restored/`.

Új munkamenetben visszaállítás, kizárólag új `/tmp` célba:

```bash
cd /srv/docker/homecontrol/docs/audit-evidence/energy-development/dev02-04-20261129
sha256sum --quiet -c SHA256SUMS
python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-development/dev02-04-20261129/create_workspace.py --output /tmp/hc-energy-dev-next
patch --batch --forward --directory /tmp/hc-energy-dev-next -p1 -i /srv/docker/homecontrol/docs/audit-evidence/energy-development/dev02-04-20261129/changes.patch
python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-development/dev02-04-20261129/verify_candidate.py --source /tmp/hc-energy-dev-next --output /tmp/hc-energy-check-next
```

Az archívum helyreállítása előtt a `candidate-manifest.json` archívum-/forráslista-/patch-hashét ellenőrizni kell. A helper az összes bemenet hashét ismét ellenőrzi, és kizárólag normál fájlokat állít vissza; a patch a kijelölt munkapéldányra alkalmazandó. Nincs Git inicializálás vagy production patch-alkalmazás.

Következő konkrét lépések:

1. DEV-03: hozzáférhető, kapacitás alapján elfogadott izolált laborban buildelni a `scripts/Dockerfile.energy-tests` képet ellenőrzött backend image-ID-ból, felvenni a valódi candidate-image-lockot, majd a PostgreSQL, API, frontend és további szükséges profilokat futtatni. A Node-hoz megmarad az offline npm-cache követelmény. Itt nincs kitalált vagy productionből automatikusan kölcsönvett image-ID.
2. DEV-04: rögzíteni a P1/ADA/Growatt nyers metadata → közös mező leképezést és a szerver által adott csatornabizonyítékot. A hiányzó régi CRC/eredet/mérésidő maradjon unknown/null. A modell és a teljes adapterlánc átvétele külön kapu.
3. DEV-05: az eredet megőrzése bővítő tárolási változtatással, eldobható DB round-trippel, régi/új verzió próbával és a history/szaldó olvasók egységes szűrésével. G20/EN-01 továbbra is nyitott.

A kiadásjelölt még nem élesíthető: DEV-01, a DEV-03 teljes futtatása és DEV-08/09 kapui fennmaradnak. Visszaállási út ebben a körben az izolált munkapéldány eldobása és az eredeti archívum visszaállítása; éles rollback nem szükséges, mert nem történt átállás.
