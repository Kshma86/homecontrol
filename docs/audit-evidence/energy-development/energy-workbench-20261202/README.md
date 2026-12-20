# Energy öt funkció – első összekötött kiadásjelölt

Felhasználói irány: először a funkciólánc, utána az üzemi tesztelés közben a
termékesítés. Grott később. Az első pilot a Második fényfüzér konnektora (entity867),
amelyen a felhasználó közlése szerint most nincs terhelés. Nem kaptak kitalált
teljesítményt, biztonsági profilt vagy Energy-jóváhagyást a meglévő fogyasztók.

## Az öt funkció

1. Az Energiatervező a már éles, verziózott korlátszerkesztőt használja. Az összes
   mért/kapcsolható fogyasztóból választható profil. Teljesítmény/bizonytalanság,
   időablak, futásidő, komfort- és biztonsági megjegyzés szükséges. A jelenlegi
   domainpolicy hashét a kezelőnek át kell tekintenie. Más automatika foglalását,
   kézi felülbírálást, mérés-only eszközt és ismeretlen korlátot nem old fel.
2. Egyetlen kötelező, folytonos futást hasonlít össze15perces indulásokkal,
   legfeljebb6órás futásra/24órás horizontra. Az első megvalósítható és a legjobb
   időpont ugyanazt a feladatot és energiát szolgáltatja. Most a becsült többlet
   hálózati import alapján rangsorol. Bruttó import/export díjas változó célfüggvény
   a magban tesztelt, éles tarifa-beolvasás ebbe a felületbe nincs bekötve; díjak
   később. Teljes éves szaldó hiányában nem talál ki marginális Ft-megtakarítást.
3. Három lezártUTC-napból24órás, azonosUTC-órák mediánján alapuló helyi előrejelzés.
   PV, import, export és közös receipt-hourból becsült házfogyasztás. Legalább90%
   lefedettségű órák; csatornánként30órás adatkorhatár. Üres új órák nem frissítik
   a régi bizonyítékot. A range történeti forgatókönyv-burok, nem kalibrált
   konfidenciaintervallum. Nincs időjárási modell vagy Grott-függőség. A felhős
   PV fogadási ideje nem válik fizikai mérési idővé. Hiányzó PV/óra nem nullázódik.
4. Ajánlás/árnyékpróba/megfigyelés append-only, verzióellenőrzött eseményfolyamba
   menthető. A hálózati válasz elvesztése után a kérésidempotencia a már mentett
   eredményt adja vissza, nem számol új időpontot ugyanahhoz az azonosítóhoz.
   A kiválasztott futásidőszak mentett fogyasztói energiaregiszteréből külön,
   korlátos readonly bizonyíték készülhet. Hiány, reset, duplikált időpont,
   retained/forrásváltás és rés részleges/ismeretlen marad. A számlálók ismert
   különbsége és az okságilag igazolt megtakarítás két külön fogalom; utóbbi null.
5. Helyben, a meglévő felügyelt power-wall workerben futó árnyék-állapotgép és
   külön, explicit indítható üreskonnektor-pilot. Az árnyékpróba nem publikál.
   Az üres pilot15perc, a meglévő budapesti ablakban; a15percnek illeszkednie kell
   a domain min/max bekapcsolási idejéhez. Csak a kiválasztott, kikapcsolt,
   online/friss Zigbee-konnektor, kikapcsolt Play-ütemező és más foglalás hiánya
   mellett indul. A kezelő külön megerősíti, hogy üres. Kézi ON-t nem old fel.
   A kézi OFF feloldása csak az arm művelet része. Normál befejezéskor az eredeti
   kézi állapot visszaáll. Új kézi változtatásnál nincs kényszer-OFF.

Az üres pilot15perces időtartama kapcsolópróba, nem a csatlakoztatott készülék
Energy-életciklusának elfogadása. Fagyasztó, mosógép, kazán stb. automatikus
átvétele nincs engedélyezve. Parancsszándék tartósan commitálódik a publikálás
előtt; bizonytalan küldésre nincs vak parancsismétlés. A visszajelzés újabb,
megfigyelt kapcsolóállapot: nem eszköz által korrelált parancsnyugta. Ismeretlen
kimenetnél az operátornak kell ellenőriznie az üres konnektort. Ez nem igazol
fizikai terheléses vagy általános automatikus Energy Manager-átvételt.

## Számítási határok

A15perces keresőrács nem15perces előrejelzési pontosság. Az órás becsült nettó
hálózati alapot órán belül egyenletesnek tekintő forgatókönyv, a ráhelyezett egy
fogyasztóval. A célfogyasztó nincs külön kivonva a történeti alapból. Az eredmény
becslés, nem számla vagy igazolt megtakarítás. Az automatikus éles út ebben a
kiadásban az explicit üreskonnektor-próbára korlátozott; optimalizált készülékfutás
csak árnyékban engedélyezett. A tényleges fogyasztói korlátokat a kezelő tölti ki.

## Bizonyítékok

-51új magteszt az image /app moduljain: adatkor/hiány/nulla/DST/ablak, egyforma
  feladat rangsorolása, power uncertainty, bruttó díjas modell, kézi override,
  egyszeri intent/unknown és fogyasztói számlálóbizonyíték.
-99korábbi kritikus Utility/P1/szaldó/fázis teszt a jelölt image-en.
-675frontendteszt (661szülő+14új) és teljes build. A végső változás kizárólag
  témaszín-CSS; külön build/image és képi ellenőrzés készült.
-21kiadási helperteszt: root/window, Compose/promóció, pontos séma/jogok,
  aktív/ismeretlen pilot miatti restarttiltás, mentés és rollback-hibaág.
-Valódi PG16+kiadási backend image: HTTP/SQL profil/szimuláció/archívum,
  idempotencia kontextusfrissülés után, supervised árnyékfutás, readonly
  számlálóbizonyíték, üres pilot ON/újabb állapot/OFF/újabb állapot/kéziOFF-restore,
  bizonytalan publikálás és kézi takeover. Publikáló kizárólag szintetikus SQL-driver,
  nincs MQTT. Szándékosan hibás migráció teljesen visszagördül; az előző image
  ugyanazt a21eseményt látja. A valós üres konnektor nem kapcsolt.
-1440/390px valódi Chromium -> HTTP -> SQL, statikus/API-injektálás nélkül:
  profil mentése, előrejelzés, szimuláció, ajánlás/megfigyelés, pilotciklus,
  OFF-restore; nincs JS-hiba vagy oldalirányú kilógás. A publisher itt is szintetikus.
-72valódi előzményóra readonly capture és végleges image-beli replay. Nincs éles írás.
-Teljes tényleges app.py import bekapcsolt új route-okkal/workerhookkal,
  hálózat nélküli konténerben, munkások indítása nélkül.

Az első hibás laborfutás (megosztott eredeti-OFF objektum), a mobil lab óraugrási
versenye, az akadálymentes fogyasztócímke és a BuildKit helyi digest-feloldási
kísérlete megőrzött; a végső futások sikeresek. E hibák nem kerültek élesbe.

## Állapot

Két image elkészült, a kiadási csomag külön az
`energy-release/energy-workbench-20261202` könyvtárban. Éles módosítás még nincs.
A napi P1-gyűjtő9modulos szerződése változatlan. Az eredeti785forrást nem módosítjuk.
Szaldóforduló augusztus28., díjak később; Grott és auth félretett. Az éles üres
pilot fizikai megfigyelése és a tartós tesztelés a telepítés után következik.

## Forrás-visszaállítás

A teljes, manifesttel ellenőrzött jelöltforrás tartósan a `source/backend`
és `source/frontend` alatt van (173 és 245 fájl). Új, üres célba:

```bash
python3 -B restore.py /tmp/hc-energy-workbench-review-new
```

A visszaállító másolás előtt és után is minden forráshasht ellenőriz, meglévő
célkönyvtárat nem ír felül. A kiadási image-ek pontos azonosítóit a két
`*-image.json` rögzíti. A képfájlok helyi Docker-tárban vannak; a teljes
forráspéldány és a build-inputok az újraépítéshez megmaradnak.

A P1 timer natív időzített futása sikeres (`p1-timer-observation.json`).
Az új december 2-i lezárt nap mentése még későbbi megfigyelés. A szerkezeti
preflight jelenleg egy másik, már futó vezérlési munkamenetet talált; annak
végét meg kell várni. Az új kód nem állítja le és nem veszi át.
