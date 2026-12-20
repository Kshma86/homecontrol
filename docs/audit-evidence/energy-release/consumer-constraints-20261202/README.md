# Fogyasztói korláttervezetek – kétimage-es kiadási csomag

2026-12-02, PROD-LOG-065. **Image-ek és kiadási eljárás elkészültek;
élesítés nem történt.** A teljes védett-env/root preflight külön szükséges.
A forrás a lezárt [PROD-LOG-064 integrációs jelölt](../../energy-development/consumer-integration-20261202/README.md).

## Kiadandó változás

A Power Wall fogyasztóprofiljaiban megnyitható a verziózott korlátszerkesztő,
mentési indokkal és korábbi verziókkal. A mentett aktuális tervezetből egyetlen
összefüggő futás időzítési/képesség-szimulációja kérhető. Meglévő domainkötés,
Play-foglalás, aktív session, kézi override, nem kapcsolható eszköz vagy
adathiány külön elutasítást/indokot kap. Állapotfrissítést nem tekint kapcsolásnak;
a megfigyelt kapcsolási intervallum bizonytalanságát megőrzi.

Közös HC-kezelői mód: mentési aktor `hc:shared-operator`, egyéni hozzárendelés
false. A UI ezt kiírja; a mentés nem tulajdonosi jóváhagyás vagy kapcsolási
engedély. Nem kerül be új login-/szerepkör-rendszer. A két új backend env-kulcs:

```text
ENERGY_CONSUMER_DRAFTS_ENABLED=1
ENERGY_CONSUMER_OPERATOR_MODE=legacy_shared
```

A jelenlegi HTTP elérés request origin/host/scheme értékeit használja. Az író
kéréseken Origin, saját editor fejléc és Fetch-Site ellenőrzés van; ez
böngészős kérésvédelem, nem egyéni hitelesítés. Forwarded identity nem ad jogot.
A külön HTTPS public-origin beállítás nem része ennek a szűk kiadásnak.

**Nincs fizikai vezérlés vagy strict site-aktiválás**, nincs Energy-approval.
Az ismeretlen, hibás vagy elavult adat nem ad teljesíthető eredményt.
A jelenlegi 19 profilos read-only próba korlátai megmaradnak: csak 3 eszköznél
volt értékelhető kapcsolási előzmény, ezek domainfoglalása is ellenőrzött;
a többi eszközön korábbi állapotot nem pótolunk feltételezéssel.

## Image-ek és változtatási határ

- Backend: `sha256:fe4f64b12fa3d6a33563cbd608cf5576e84db11b679e4360bf29edb28fcf9648`.
  A ténylegesen éles `687df977…` image-re épül. **151 backendmodul/config hash**
  ellenőrzött; 8 runtime fájl kerül rá, a többi elfogadott forrás megmarad.
- Frontend: `sha256:a2c27cc330ad6a2df35ae838197df5b8e2053513e8bcec9d39b6e457fa40c8e4`.
  Az éles `9c50d573…` image-re épül, az ellenőrzött 616 tesztes build **76 fájljával**.
  A régebbi hash-nevű assetek megmaradnak a már nyitott kliensekhez.
- Mindkét image Config értéke változatlan, layer-prefixük a régi image-é.
  A konténer env-eltérése kizárólag a fenti két backendkulcs lehet.
  Mountok, biztonsági beállítások, parancs, felhasználó és healthcheck ellenőrzött.
- A Compose szerkezeti változása két image és a két backendkulcs.
  Ingest/Growatt és **14 másik konténer** nem újraindítandó szolgáltatás.

## Migráció, mentés és visszaállítás

Az új `hc.energy_consumer_constraint_revision` tábla és az append-only trigger
egyetlen tranzakcióban készül, külön release-owner végrehajtással. Advisory
migrációs zár, 3s lock- és 10s statement-timeout; meglévő/hiányosan meglevő
célobjektumnál a preflight megáll. A `hc_app` csak SELECT/INSERT jogot kap az
új táblán. Nincs UPDATE/DELETE/TRUNCATE vagy séma-tulajdonosi jog.
Az eredeti entitások és mérési sorok nem módosulnak. A tervezettel hivatkozott
entitás fizikai törlését az FK tiltja; a történet nem tűnik el cascadeléssel.

Új root-only state:
`/srv/docker/homecontrol/maintenance/consumer-constraints-20261202-state`.
A deploy friss teljes preflight és nyugalmi kapu után elmenti a Compose-ot,
annak jogosultságait, a célobjektumok hiányának nyugtáját és a teljes hc-séma
**csak sémát tartalmazó** pg_dump archívumát. Az archívum pg_restore-listája
ellenőrzött. Ez nem teljes adatmentés: a migráció nem ír meglévő adatot.
Korábbi próbálkozás mentését nem írja felül.

Migráció és újabb quiet/hash kapu után csak a backend/frontend frissül.
Readiness/worker-health, 151 backendhash, kiszolgált frontend index,
Utility-szaldó/fázis/P1-history, disabled site, új séma/típusok/kulcsok/trigger/
függvényhash/grant és minden profil editor GET ellenőrzött. A valódi Utility
numerikus kapuja már preflightban fut, nem csak a csere után.
A malformed/origin-tiltási HTTP-próba nem ment éles tervezetet.

Hiba esetén a helper megkísérli a két régi image és az eredeti Compose
visszaállítását. **Az új tábla és az addig mentett tervezetek megmaradnak**;
nincs automatikus DROP vagy adatbázis-visszatöltés. Visszaállítás is nyugalmi
kapus; konkurens Compose-módosítást nem ír felül. Ha emiatt rollback nem
végezhető, `rollback_failed` nyugta marad a root-only state-ben.

## Ellenőrzési eredmények

- [Image/build](build-result.json): 151 forráshash, változatlan image-configok.
- [85 image-teszt](checks-image/result.json): tényleges új backend image,
  runtime-forrásfelülírás nélkül, csak a tesztek bind-mountolva; valódi PG16,
  store/provider/HTTP/domain és korlátozott hc_app szerepkör, 0 hiba/kihagyás.
- [99 kritikus image-regresszió](critical-image-tests.json): Utility/szaldó,
  mérőóra-kontextus, skew/napváltás, history és Power Wall. Források az
  előző lezárt support-manifest szerint ellenőrizve, 0 hiba/kihagyás.
- **616 frontendteszt/build** a lezárt integrációs jelöltben, változatlan
  buildfájlok közvetlenül az image-be másolva; nincs új frontendforrás-módosítás.
- [20 helperteszt](checks-helper-final/result.json): kétimage/two-key promotion,
  root/quiet/baseline keretek, schema- és Utility-kapu, mentés, atomi
  migráció, automatikus és kézi rollback, adatmegőrzés, régi mentés védelme,
  konkurens Compose és titokérték nélküli drift-jelentés. A root-ellenőrzés
  a CLI-ben kötelező; a helpertesztek közvetlenül izolált függvényeket hívnak.
- [Valódi kiadási állapotgép-labor](lab-first/result.json): külön PG16 és
  tényleges régi/új backend+frontend image-ek, éles namespace és DSN nélkül.
  A helper saját deploy-ja végezte a schema-only mentést, migrációt, két
  szolgáltatáscserét és elfogadást. Böngészővel **10 valódi teszttervezet**
  keletkezett; a régi image-ekre rollback után mind a 10 megmaradt, az editor
  route eltűnt. Külön laboros reapply után mind olvasható és schema-valid.
  A második indítás nem új helper-deploy ugyanarra a state-re: a labor külön
  indította vissza a jelöltet az adatmegőrzés ellenőrzésére.
- [Teljes jelölt frontend, 1440/390 px](lab-first/browser.json): tényleges
  Nginx static és editor API/SQL, nincs editor API/statikus injektálás.
  A többi read-only GET a meglévő éles felülethez proxyzott, minden más írás
  blokkolt; a szerver is tilt minden domain-/eszközparancsot. Szintetikus
  eszközök és fix állapotidő; mentés/ütközés/elveszett válasz idempotencia,
  csak mérő tiltása és elévülés sikeres, sötét/világos képernyők, nincs JS-hiba
  vagy vízszintes kilógás. [Mobil editor](lab-first/editor-390.png).
- A labor route/Gunicorn harness, **nem teljes product app/worker startup**.
  A labornak nincs P1/PV adatútja; a helper Utility-kapuja ott szintetikus
  értéket kapott, a valódi modulokra a 99 image-regresszió és az éles csak
  olvasó preflight ad külön bizonyítékot. A beágyazott helpernyugták
  `production_changed=true` mezői ebben a jelentésben csak a labor namespace
  cseréit jelölik; a jelentés gyökérmezője az éles HC-re false.
- [Megőrzés](preservation.json): 785 eredeti forrás, négy éles alkalmazáskonténer
  és hét korábbi lezárt csomag **628 hash-e** egyezik. Tesztlaborok eltávolítva.

## Futtatás a szerveren

Először a csak olvasó, védett env-fájlokat is feloldó ellenőrzés:

```sh
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/consumer-constraints-20261202/release.py preflight
```

A `--structure-only` változat nem olvassa a védett env-et, ezért mindig
`release_ready=false`; nem helyettesíti a fenti teljes ellenőrzést.

Külön engedélyezett élesítés, megfelelő karbantartási ablakban:

```sh
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/consumer-constraints-20261202/release.py deploy --accept-maintenance-window
```

Várható backend/frontend megszakítás kb. 1–2 perc, az ingest tovább fut.
Aktív ciklusnál módosítás nélkül megáll. Utóellenőrzés és kézi visszaállítás:

```sh
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/consumer-constraints-20261202/release.py verify
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/consumer-constraints-20261202/release.py rollback --accept-maintenance-window
```

A `release-status.json` a csomagellenőrzést rögzíti, a root preflight és a
felhasználói deploy nyugtája külön végrehajtási bizonyíték lesz. A lezárt
csomagban ne írjuk felül a tesztkimeneteket; új `--output` célkönyvtárakat
használjunk. A support tesztforrások és rögzített image-ek helyben szükségesek.
EN-04 teljes lezárása/tulajdonosi engedély/gépi safety/komfort/általános override,
hosszabb megfigyelés továbbra nyitott. Auth-fejlesztés félretett, Grott halasztott.
