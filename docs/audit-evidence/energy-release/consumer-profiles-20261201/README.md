# Fogyasztóprofilok – közös backend/frontend kiadási csomag

Az EN-04 csak olvasó profil-API és a Power Wall profillista közös kiadása.
Az élesítés **még nem történt meg**. Az image-ek és az izolált átvétel készek;
a teljes, védett Compose-env feloldásával végzett preflight külön szükséges.
A szerkezeti preflight nem jelent teljes kiadási készültséget.

## Tartalom és hatókör

- Backend: a pillanatnyi éles image változatlan alaprétegei és konfigurációja,
  három Python-modul szűk overlayje. Az összes 145 korábbi modul/config hash
  rögzített, a jelölt 146 fájl. Pontosan a két API/service modul és az új
  `energy_consumer_profiles.py` tér el; nincs korábbi funkció-visszatelepítés.
- Frontend: a PROD-LOG-055 forrásából készült, PROD-LOG-058 alatt véglegesen
  ellenőrzött build. Az alap image konfigurációja és korábbi rétegei megmaradnak.
- Csak `backend` és `frontend` image-hivatkozás változhat a Compose-ban.
  Nincs DB-migráció, adat-visszatöltés, ingest/poller csere, eszközbeállítás,
  Energy-vezérlés vagy fizikai site-aktiválás. A jogosultsági csomag nincs benne.
- A manifest tartalmazza a két teljes image ID-t, az aktuális konténer ID-ket,
  az eredeti és módosított Compose hash-ét, backend-forrászárat és frontend indexet.
  14 nem érintett konténer ID/image/restart/StartedAt állapota is kötött.

## Átvétel

- **62 backend/API/energia-regressziós teszt** közvetlenül a kiadási image-be
  épített modulokkal, hálózat nélküli konténerben: `backend-image-tests.json`.
- **602 frontendteszt és offline build**, a korábbi lezárt, végleges frontend
  csomagból. A teljes korábbi API/UI csomag checksumjai ellenőrzöttek.
- **17 helperteszt**: korlátozott kétimage-promóció, nyugalmi kapu, aktív
  preflight nem ír mentést, sikeres telepítés mentéssel, szemantikai hiba
  visszaállítása, konkurens Compose-szerkesztés megőrzése, hibás profil/summary,
  kazánmérő kapcsolóvá promóciójának elutasítása, Env-eltérés csak változónevekkel,
  security drift és nem érintett konténer restart elutasítása.
- **Valódi nginx → Gunicorn → új Flask-regisztrátor → service → SQL → PostgreSQL16
  adatút** a két kiadási image-ből. Külön RAM-adatbázis, szintetikus 19 profil,
  további kizárandó inaktív/szenzor adatok; kizárólag SELECT-jogú laborszerep.
  Nincs éles env/DSN/DB-mount vagy eszközcsatorna a laborban.
- **1440/390 px Chromium**, valódi jelölt statikus kiszolgálással és valódi új
  profil-API-val: nincs statikus vagy profilválasz-injektálás. A többi GET az
  éles helyi HC-ra proxizott, minden író kérés blokkolt. Szűrés, kazánkeresés,
  kézi frissítés, no-store, hiányzó kapcsológomb és kilógásmentesség igazolt.
  Független AI503 és blokkolt page-usage esemény külön rögzített.
- **Korábbi két image visszaállítása a laborban**, régi frontend és új profilút
  hiánya/404 igazolt; utána a két jelölt újraindítása, helyes frontend hash és
  19 profil újra igazolt. Labor konténerek/hálózatok eltávolítva.

A labor szűk route-harness, nem az egész `app.py` és összes domainworker
éles konfigurációja. A két image kompatibilitását/forrását és ezt az új
adatutat igazolja. Éles átvételkor az alkalmazás readiness/worker-health,
Utility-szaldó/fázis/P1-history, strict site-off és profil-szemantika is kapu.
Az első két laborkísérlet a localhost port és a PostgreSQL inicializációs
készültség ellenőrzésénél állt meg; külön nyomaik megmaradtak. A végleges
sikeres labor kizárólag `lab-output-accepted/`.

## Ellenőrzés és élesítés

Teljes, csak olvasó ellenőrzés a szerver saját termináljában:

```sh
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/consumer-profiles-20261201/release.py preflight
```

Ez feloldja a védett Compose-env fájlokat, értékek kiírása nélkül összehasonlítja
a futó környezettel, ellenőrzi a csomagot/image-eket/forrásokat/egészséget,
változatlan szolgáltatásokat, kikapcsolt fizikai adatutat és aktív vezérléseket.
Nem telepít. A `--structure-only` változat env-feloldás nélkül fut, mindig
`release_ready=false`, `can_deploy_now=false` eredménnyel.
Aktív ciklusnál a teljes preflight jelentheti a csomagot késznek, de
`can_deploy_now=false`; a deploy ilyenkor módosítás nélkül megáll.

**Csak külön élesítési engedély után**, karbantartási ablakban:

```sh
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/consumer-profiles-20261201/release.py deploy --accept-maintenance-window
```

Friss teljes preflight, nyugalmi kapu, root700 state/root600 Compose-mentés,
kétszeri Compose-azonosság ellenőrzés, két szolgáltatás frissítése és szemantikai
utóellenőrzés. A futó env, mountok, parancs, felhasználó, healthcheck, hálózati/
restart/logbeállítások, capability/security/portbeállítások megmaradnak.
Várható backend/frontend-megszakítás kb. 1–2 perc; az ingest/poller tovább fut.

Hiba esetén automatikus visszaállítási kísérlet. A visszaállítás is ellenőrzi a
vezérlési nyugalmat és az eredeti Compose-hasht; konkurens szerkesztést nem ír
felül. Ha időközben vezérlés indul, a visszaállítás is megállhat, ezt a root-only
`transaction.json` jelzi. Kézi visszaállítás:

```sh
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/consumer-profiles-20261201/release.py rollback --accept-maintenance-window
```

Állapotkönyvtár: `/srv/docker/homecontrol/maintenance/consumer-profiles-20261201-state`.
Jelszó/env érték nem kerül a nyilvános JSON-kimenetbe.

EN-04 teljes követelménye továbbra is nyitott: jóváhagyott/verziózott
fogyasztói korlátok, mentés, komfort/override/timeout és csak szimulációs
megvalósíthatóság-vizsgálat külön feladat. Grott halasztott, auth félretett.
