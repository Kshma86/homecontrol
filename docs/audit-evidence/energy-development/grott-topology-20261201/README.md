# Grott topológiai pontosítás – 2026-12-01

A felhasználó megerősítette: **a szolgáltatói modem/ONT és a BE550 között közvetlen kábel van**, külön switch vagy tűzfal nélkül. Ez felhasználói topológiai adat, nem agent-saját fizikai szemle. A [BE550-vizsgálat](../grott-capture-investigation-20261201/README.md) továbbra sem igazol meglévő capture/mirror funkciót; modem/ONT-oldali rögzítési képesség sem ismert. Meglévő alkalmas passzív megfigyelési pont ezért még nincs azonosítva.

Megkérdeztük, van-e használaton kívüli menedzselhető switch és mi a pontos típusa. Ez hardverleltári kérdés, nem átkötési vagy beszerzési utasítás. Konkrét típust még nem ajánlottunk, új eszköz nem került telepítésre.

Ha van alkalmas eszköz, először gyártói dokumentáció alapján kell ellenőrizni a porttükrözést, a meglévő WAN-kapcsolathoz megfelelő sebességet és az átlátszó továbbítást. Lehetséges későbbi megfigyelési elrendezés: ONT ↔ switch ↔ BE550 WAN; a switch külön tükröző portja ad csak másolatot a rögzítőnek. A logger célcíme ettől még Growatt maradhat; a HC nem kerülne átmenő router/proxy szerepbe. **A switch fizikai beiktatása rövid internetmegszakítással járhat**, ezért konkrét típus és terv nélkül ezt nem végezzük el. Ez nem igazoltan kész vagy jóváhagyott hálózati kiadás.

A WAN-oldali felvételhez külön figyelni kell a NAT-ra: a logger 192.168.1.42 feltételezett belső címe a WAN-on nem feltétlenül látható. A sorozatszámokkal kötött eszközazonosítás szükséges; egyszerűen belső IP-re szűrni itt nem helyes. Az aktuális VLAN/PPPoE/IP vagy titkosított protokoll tényleges jelenléte még nem ismert. A meglévő offline parser Ethernet/IPv4/TCP és korlátos VLAN támogatását nem állítjuk automatikusan alkalmasnak PPPoE, IPv6 vagy TLS/MQTT dekódolására. Az első valódi felvétel formátuma és szükséges adaptere külön ellenőrzendő.

A `.42` aktív ESP loggerfunkciója még nem igazolt; a 31 teszt szintetikus dekóderbizonyíték marad. Fizikai PV-idő/eredet, 48 órás valódi párhuzamos próba, visszaállási és külön kiadási átvétel továbbra is szükséges. Nincs új hálózati próba, router-/logger-/DNS-/NAT-/firmware-módosítás, új állandó szolgáltatás vagy éles adatforrásváltás ebben a körben. Csak ez az új topológiai nyugta és az auditmutató változott; korábbi lezárt csomag változatlan.

Aktuális nyugta: [topology.json](topology.json). Következő: a rendelkezésre álló switch pontos típusának ellenőrzése; eszköz hiányában a további lehetséges megfigyelési mód külön mérlegelendő, változatlan éles út mellett.
