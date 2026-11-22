# Induláskori és időszakos perifériafelügyelet — 2026-11-09

A november 9-i áramszünet után a mini PC-t kézzel kellett elindítani, a felhasználó
sárgán világító elszívó-jelzőt tapasztalt. A vizsgálatkor a backend `idle` állapotot
adott, az indikátor utolsó eltárolt kapcsolóállapota OFF volt, több mint egyórás
időbélyeggel. A korábbi folyamat `indicator_on=False` értékkel indult, ezért
alapállapotban nem küldött OFF-ot a vezérléstől függetlenül visszakapcsoló lámpának.

## Új viselkedés

- Önálló, egyszer induló `peripheral-health` worker: induláskor és 5 másodpercenként.
- Az aktív eszközök és entitások leltára, jelenléti és Zigbee rádióállapota.
- A Zigbee bridge aktuális MQTT-kapcsolatból származó állapotának és eszközlistájának ellenőrzése.
- A hálózati táplálású eszközöknél csak a bridge `exposes` adatai szerint ténylegesen
  olvasható state/power/brightness/color tulajdonságok lekérése. Egy eszköz 5
  másodpercenként, eszközönként legfeljebb 5 percenként, publikációs hibánál is.
- Az elemes/alvó eszközök nem kapnak aktív lekérdezést. A jelenlétük és a tárolt
  eseményállapotuk külön kezelendő a folyamatos teljesítményméréstől.
- MQTT-újracsatlakozás után csak az új kapcsolati generáció bridge- és
  leltárüzeneteivel indul új lekérdezési kör. A retained leltár konfigurációként
  használható; ez nem fizikai állapotigazolás.
- `GET /api/peripherals/health` mellékhatás nélküli, másolt worker-pillanatképet
  ad. Ugyanez a Performance payload `peripherals` mezőjében is szerepel.
  30 másodperc után a pillanatkép stale. Eszközhiba nem indít backend-újraindítást.
- Az állapotjavítás a meglévő szakterületi workerek felelőssége: pl. Power Wall
  always-on szabály, locsolási session-recovery, égésbiztonsági védelem. Az új
  általános felügyelet nem talál ki kapcsolási célállapotot a kézzel vezérelt eszközökhöz.

## Elszívójelző

Az égésbiztonsági worker idle/unknown/disabled állapotban is egyezteti az OFF
célállapotot, akkor is, ha ebben a folyamatban még nem kapcsolta be a lámpát.
Új élő ON-visszajelzés ismételt OFF-ot válthat ki. Folyamatos riasztásnál a
kapcsolóállapot mellett a szín- és fényerőeltérést is javítja. A piros jelzés
elsőbbsége és a tartós riasztásretesz megmarad.

A hárompróbás, 10 másodperces ismétlés megmarad. A későn visszatérő jelző csak
az utolsó próbálkozási várakozás után további 300 másodperc elteltével és az
utolsó próbálkozásnál újabb, élő, friss, érvényes, eltérő állapotvisszajelzésre
kaphat új korlátos javítási kört. Ez kizárólag a jelzőre vonatkozik; az elszívó
leállítási feltételei és próbakerete nem változnak. Retained, hibás vagy régi
adat és az idő puszta múlása nem indít új próbakeretet.

A kikapcsolt védelem kézi fénypróbája a véges mintázat végéig megtartja a lámpát;
utána a worker visszaállítja OFF-ra.

## Rendszerindítás

A meglévő `homecontrol-post-boot-health.timer` engedélyezett és aktív: indulás után
3 perccel, majd 10 percenként ellenőrzi a koordinátort/bridge-et és a Growatt
elérhetőségét. A vizsgálatkori utolsó futás sikeres volt, négy korábbról nem
jelentkező Zigbee érzékelőt figyelmeztetésként jelzett. Ez a host-szintű ellenőrzés
és a backend új perifériafelügyelete külön szerepet lát el.

A teljesen kikapcsolt mini PC-t backendkód nem tudja elindítani. Az áramszünet
utáni automatikus bekapcsoláshoz a gép firmware-ében a megfelelő AC power recovery
beállítást kell ellenőrizni; ezt a változtatás nem módosítja.

A gép DMI-azonosítója **HP ProDesk 600 G4 DM**. A gyártói kézikönyv szerint az
induláskori F10 Setup menüben az **Advanced → Boot Options → After Power Loss →
Power On** beállítás kapcsolja be automatikusan az áram visszatérésekor.
A gyári alapérték Power Off; a jelenlegi firmware-beállítást nem olvastuk ki és
nem módosítottuk. [HP karbantartási kézikönyv, 48. nyomtatott oldal](https://h10032.www1.hp.com/ctg/Manual/c06053268.pdf#page=56).

## Technikai forrás

A lekérdezési jogosultságot az access bitmask 4-es bitje határozza meg:
[Zigbee2MQTT Exposes](https://www.zigbee2mqtt.io/guide/usage/exposes.html).
A lekérdezés `{topic_base}/get` és üres értékű tulajdonságobjektum:
[MQTT API](https://www.zigbee2mqtt.io/guide/usage/mqtt_topics_and_messages.html).

## Csomag és ellenőrzés

A `maintenance/peripheral-health-20261109/` csomag az éppen futó
`sha256:da4255922044845049bb012dee0e622c6f3fad7618a8bb17b92b8be9d3f8efc6`
backend-image-re épít. A munkapéldány más, még nem telepített változásait nem
foglalja bele. Az öt érintett Python-modul javítása külön patchként is megmarad.
Az alkalmazás adatbázissémája nem változik.

Eredmény: **150 célzott regressziós teszt + 7 telepítőteszt sikeres**.
A regresszióból 135 az új image-ben, hálózat nélküli, read-only eldobható
konténerben futott, a repófájlokat igénylő 15 MQTT-hitelesítési teszt helyben.
A helyi Pythonból indított első tágabb futás Flask-hiány miatt nem volt teljes;
a Flaskot igénylő tesztek a sikeres image-es futásban szerepelnek. A PostgreSQL-es
égésbiztonsági integrációs tesztekhez itt nem készült külön adatbázislabor.

Az élő, csak olvasó/GET integráció 65 aktív entitást, 11 lekérdezhető hálózati
Zigbee perifériát talált. A bridge és az eszközleltár aktuális, az első eszköz
állapotlekérdezése sikeresen publikálódott. Ez nem teljes fizikai átvétel.
A csomag előellenőrzése sikeres: a baseline és az image-fájlok egyeznek,
vizsgálatkor nem volt aktív/bizonytalan locsolás, az elszívó állt.

**Éles, utóellenőrzött.** A felhasználó lefuttatta a helyi sudo telepítést.
A futó image a manifestben rögzített új image, a backend healthy/ready,
a periférialeltár friss. Az elszívó `idle`, a jelző célállapota OFF, és a későbbi
OFF-visszajelzést a worker megfigyelte (`observed=true`, egy publikálás).
A telepítés első 503-as válaszai az indulási várakozásból származtak; a végső
ellenőrzés sikeres. A telepítő utólagos, új image-et nem igénylő javítása az
átmeneti hibák tracebackje helyett egyszeri várakozási üzenetet ír ki, sikertelen
határidőnél megtartja az utolsó hiba okát és a rollback működését.

A perifériafelügyelet összesített `ok=false` értéke külön eszközszintű jelzés:
a jelenléti adatokban offline/ismeretlen entitások is vannak, többnél igazolt
rádiójelenléttel. Ez nem worker- vagy telepítési hiba és nem önmagában fizikai
eszközhiba. A helyreállítás nem minősítette hibátlannak mind a 65 entitást.

Védett env-/titokfájlok Dockerrel történő kikerülése nem történt. Eredeti telepítés:

```bash
sudo python3 /srv/docker/homecontrol/maintenance/peripheral-health-20261109/install.py apply
```

A telepítő csak a backend image-ét cseréli, az indulást és az OFF-visszajelzést
ellenőrzi, sikertelenségnél automatikusan visszaáll. Későbbi kézi rollback és
részletes működés: `maintenance/peripheral-health-20261109/README.md`.

Az elszívó konnektora csak akkor kaphat aktív lekérdezést, ha a teljesítmény
GET-tel olvasható. A telepített TS011F csak state GET-et hirdet, ezért kimarad
az aktív pollingból: így a Zigbee összefésült válaszában szereplő régi power
nem kap mesterségesen új biztonsági időbélyeget. A természetes mérési jelentései
és a meglévő teljesítménykorhatár megmaradnak.
