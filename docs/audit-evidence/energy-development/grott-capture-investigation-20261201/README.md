# Grott passzív megfigyelési pont vizsgálata – 2026-12-01

A felhasználó folytatási kérésére a meglévő BE550 router forgalomrögzítési lehetőségét vizsgáltuk, **átállás és routerkonfiguráció-módosítás nélkül**. A HC-ben BE550-ként megadott `192.168.1.1` nyilvános webfelületének 14 különböző statikus fájlja, a meglévő HC képességpillanatkép, 60 értelmezett route-bejegyzés és a tényleges diagnosztikai modul alapján **csomagrögzítési vagy porttükrözési funkciót nem találtunk**. Rejtett firmware-funkció létezését ezzel nem zártuk ki; a pontos hardver-/firmware-verziót nem állítjuk igazoltnak.

A tényleges `diagnostics` route az `index-f9EoLXZ-.js` modulra mutat. Ebben Ping, Traceroute, pingdarabszám/csomagméret és maxTTL szerepel; packetCapture, trafficCapture, portMirror, tcpdump és pcap nem. A menütérképben nincs mirror/capture nevű route. A nagyobb általános UI-könyvtárak capture találatai DOM-eseménykezelésből és Error.captureStackTrace-ből származnak. A képességlistában szereplő `easyMesh.trafficSeparation` nem csomagrögzítési bizonyíték. A státusz-/statisztikaoldalak vagy rendszerlog megléte sem ad önmagában nyers TCP/PCAP-adatot.

A [BE550 hivatalos letöltési oldaláról](https://www.tp-link.com/us/support/download/archer-be550/v1/) hivatkozott [TP-Link webes útmutató](https://www.tp-link.com/us/document/111858/) System/Diagnostics része ugyancsak Ping/Traceroute-ot ír le; capture/mirror szöveg nincs az ellenőrzött HTML-útmutatóban. Ez általános útmutató, nem minden firmware-funkció teljes leltára. A nagy PDF-eket a webes eszköz méretkorlátja miatt nem tudta megnyitni; nem állítunk teljes PDF-átvizsgálást.

## Elvégzett hozzáférés

Kizárólag a nyilvános `GET /webpages/index.html`, az abból ténylegesen hivatkozott statikus fájlok, a hivatkozott konfigurációs JSON, valamint a router saját route-térképének három kiválasztott statikus modulja került lekérésre. Nincs routerbejelentkezés, új hitelesítési munkamenet, titokolvasás vagy módosító API-hívás. Gzip-dekódolás méretkorláttal, fájlonként legfeljebb 2,5 MB, korlátos párhuzamosság. Az első tömörített válasz ellenőrzése után a parser javítva, a végleges eredmények már dekódolt tartalmat elemeznek.

A teljes gyári JavaScript/HTML-fájlok csak a privát ideiglenes munkatárban maradnak; itt SHA-256, méret, fájlnév, saját vizsgálókód és szűrt megállapítások szerepelnek. Nyers routeroldalak, teljes kliens-MAC, hitelesítési adat és harmadik fél teljes UI-forrása nincs a csomagba másolva. A szűrt képességvizsgálat a meglévő HC-pillanatképet használja.

A három segédscript a 2026-12-01-én ténylegesen hivatkozott, hash-elt fájlnevekhez és `/tmp/hc-grott-capture-investigation-20261201` munkatárhoz kötött vizsgálati nyugta. Nem általános telepítő vagy automatikus firmware-felderítő. Új firmware/vizsgálat esetén új munkatár és új tényleges hivatkozáslista szükséges; a lezárt bizonyíték nem írható felül.

## Következő lépés és döntési pont

A `.42` aktív ESP az ESP_6F61A7 név MAC-végződéséhez egyezik, de loggerfunkciója még nem igazolt. HTTP/5279 szerverport hiánya nem zárja ki a kifelé kezdeményezett Growatt-adatküldést. A korábbi [elérési próba](../grott-response-20261201/README.md) és [31 tesztes offline előkészítés](../grott-shadow-20261201/README.md) megmarad.

Megkérdeztük, a BE550 és a szolgáltatói modem/ONT között közvetlen kábel van-e, vagy meglévő switch/tűzfal is található. A válasz alapján kell a valóban átmenő forgalmat látó megfigyelési pontot kiválasztani. Köztes eszköz létezése önmagában nem igazolja a mirror/capture támogatását. A HC szokásos LAN-csatlakozása önmagában nem igazolt ilyen pont.

- Meglévő alkalmas rögzítési/tükrözési pont esetén előbb a képesség és szűrés ellenőrzése, majd időben/méretben korlátos, a loggerhez kötött privát felvétel következhet. A ponton NAT miatt eltérő címzés is lehet; az inverter/logger sorozatszáma önállóan ellenőrizendő.
- Ha ilyen pont nincs, a jelenlegi topológiával még nincs igazolt, átállás nélküli valódi kompatibilitási próbaút. Új köztes eszköz vagy ideiglenes hálózati út kialakítása külön konkrét tervet és várható üzemhatásának egyeztetését igényli; ez most nem történt meg. ARP-átirányítás, DNS/NAT-módosítás vagy logger-célcímcsere nincs.
- Az első valódi csomag sikeres dekódolása után indulhat a korábban meghatározott 48 órás, két éjfélt, nappalt/éjszakát és kiesési/visszaállási eseteket tartalmazó párhuzamos próba. Ilyen megfigyelés még nem indult, átállás továbbra sem engedélyezett automatikusan.

A négy éles konténer ID-ja változatlan, healthy/restart0, Compose-hash változatlan; a becsült energia-API elérhető. Nincs alkalmazás-, DB-, MQTT-, firmware-, logger-, hálózati konfiguráció- vagy fizikai site-változás. A nyilvános statikus fájlok értelmezése nem igényelt új backend/frontend buildet vagy regresszióteszteket.

Bizonyítékok: [összesítés](status.json), [képesség/kezdőlap](public-ui-probe.json), [függőségek hash-ei](public-ui-dependencies.json), [három célzott menümodul](public-ui-diagnostics.json), [60 route és diagnosztikai megállapítás](capture-assessment.json), [üzemi megőrzés](preservation.json). Az összes időbélyeg UTC a JSON-ban; helyi idő Europe/Budapest.
