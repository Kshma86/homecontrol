# Grott: izolált előkészítés, átállás nélkül

A felhasználó kérése: csak akkor váltsunk adatutat, ha a valódi berendezéssel igazoltan működik. Ebben a csomagban **offline feldolgozó és összehasonlító készült; élő Grott-megfigyelés még nem indult**. Valódi helyi loggercsomag: **0**. A jelenlegi felhős Growatt-adatút, Utility, becsült mérleg és a szigorú fizikai ellenőrzés változatlan.

31 teszt sikeres a hálózat nélküli lab-image-ben. Két explicit profil három AC-metrikája és eredeti rekordideje egyezik a rögzített upstream dekóderrel szintetikus bemeneten. A teljes offline CLI három szintetikus rekordot dolgozott fel, három egyező referenciapárral. **Ez nem a ShineWiFi-X kompatibilitásának bizonyítéka.** Minden kimenet `cutover_allowed=false`, fizikai mérlegigazolás nélkül.

## Tartalom és korlátok

A kilenc saját forrásfájl a [payload/apps/grott-shadow](payload/apps/grott-shadow) alatt található. Klasszikus Ethernet/IPv4/TCP PCAP, VLAN, korlátos TCP-újraösszeállítás, wire CRC, explicit T06NNNNXMOD/T06NNNNXTL3 profil és mindkét sorozatszám kötése. Pcapng, Linux cooked capture, IPv6, TLS/MQTT és eltérő protokoll nem támogatott; nincs találgató visszaesés. Sérült, hiányos, ellentmondó vagy nem támogatott adat hibás/hiányos marad.

AC-kimeneti teljesítmény, napi és teljes AC-energia; nincs DC/plant összegzés. Ismeretlen nem lesz nulla. Eredeti eszközidő megmarad, HA-frissítési/fogadási idő nem lesz fizikai mérésidő. Hibás vagy kétértelmű helyi időnél nincs automatikus óracsere. A feltételezett Europe/Budapest időzóna külön igazolandó. CRC nem eszközhitelesítés. Buffered rekordok külön jelöltek; duplikátumok nem növelik az egyező rekordok számát.

Összehasonlítás kizárólag ugyanazon eredeti eszköz-rekordidővel, azonos inverterből, azonos rekordból származó három numerikus mezővel. Tűrés: teljesítmény max. 20 W vagy 2%; energiaszámlálók 0,11 kWh a 0,1 kWh kvantálás miatt. Ez numerikus összevetési szabály, nem önálló átvételi kritérium. Az egyetlen [valódi HA-referencia](real-cloud-reference.jsonl) nem került a szintetikus összevetésbe; helyi párja nincs.

Upstream: [Grott](https://github.com/johanmeijer/grott/tree/fb52e2d4ff3065f60db45a7c2c82f2ad7e9f8463), pontos verzió és a hat letöltött szöveg normalizált hash-e az [upstream-lock.json](upstream-lock.json) fájlban. A termékpayload saját kódot és hét mező layout-adatait tartalmazza; teljes upstream futtatókód nincs benne. Az AST-alapú layout-kinyerés nem hajtott végre upstream kódot. A külön differenciális próba viszont a rögzített dekódert futtatta izolált konténerben, memóriába helyettesített MQTT-publikálással és hálózat-/processzindítás-tiltó audit hookkal. A projektben jelzett [MOD/XH kompatibilitási eset](https://github.com/johanmeijer/grott/issues/676) és [XGD ShineWiFi-X eset](https://github.com/johanmeijer/grott/issues/702) miatt a profilnév és loggercsalád önmagában nem elegendő.

## Hálózati azonosítás

A felhasználó szerint a logger a fő Wi-Fi-n van. A router HC-diagnosztikájának DHCP/mesh listája hibás vagy hiányos, ezért az üres lista nem bizonyítja az eszköz hiányát. A HC host nem igazolt átmenő forgalmi pont; a kapcsolt hálózat másik kliensének unicast forgalma nem látható automatikusan rajta. Meglévő porttükrözés vagy routeres forgalommásolat még nincs igazolva. Nem indítottunk ARP-szkennelést, átirányítást, proxyzást, router-/DNS-/firmware-módosítást.

- `.111`: a HC mentett Tuya-konfigurációjában „Mosógép”; MAC-prefix 38:1F:8D, Tuya. Ez konfigurációs kötés, DHCP-kiosztás változhat, és lehet külön fogyasztásmérő is.
- `.103`: 50:2C:C6, Gree gyártói prefix; nem igazolt loggerazonosság.
- `.47`: korábbi szomszédcache szerint B8:D6:1A, Espressif; a routerben a felhasználó szerint `ESP_6F61A7`. Funkciója ismeretlen, HTTP-kezdőlap nem válaszolt. Később a szomszédbejegyzés FAILED lett; ez nem állandó eszközazonosítás.
- `.132`: routerben „washing machine”, a felhasználó MAC-címének prefixe C4:82:E1, szintén Tuya. HTTP-kezdőlap nem válaszolt, aktív MAC-bejegyzést nem kaptunk. Ez sem igazolt Growatt.

Gyártói prefixek forrása a [Wireshark hivatalos gyártólistája](https://www.wireshark.org/download/automated/data/manuf). A gyártó nem bizonyítja a készülék funkcióját. Teljes kliens-MAC nincs a csomagban. A HA meglévő diagnosztikája XGD kezdetű loggert és frissülő inverterrekordot mutat; a `tcpServerIp` nyilvános felhős szervercím, nem helyi logger-IP. A nyers `lost` mező jelentése itt nem igazolt, nem minősítettük offline állapotnak. Titok és teljes diagnosztikai válasz nincs exportálva.

## Visszaállítás és ismételhető labor

A [source-manifest.json](source-manifest.json) a korábbi 867 fájlos átvett jelöltet és kilenc új, különálló forrást ír le. A meglévő alkalmazások forrása nem módosult. Az eredeti 785 munkatéri forrás és négy éles konténer/image, Compose és működő becsült API megőrzését a [production-preservation.json](production-preservation.json) igazolja.

```bash
python3 -B docs/audit-evidence/energy-development/grott-shadow-20261201/restore.py \
  --parent /tmp/hc-energy-monitor-candidate-20261201 \
  --destination /tmp/hc-grott-shadow-candidate-20261201
python3 -B docs/audit-evidence/energy-development/grott-shadow-20261201/lab.py
```

A restore csak új `/tmp` könyvtárba másol és minden hash-t ellenőriz; a szülőjelölt szükséges. A labor kizárólag helyi image-et használ, hálózat és éles mount nélkül. Docker-hozzáférés kell, élesítési parancs nincs. Új lab-image szükség esetén a visszaállított `apps/grott-shadow` könyvtárból építhető `docker build --network none --pull=false` paranccsal; az alap image-nek már helyben kell lennie. A runner `--image` argumentummal fogadja az új azonosítót. Az opcionális `--upstream /tmp/...` a lock szerinti hat normalizált szövegfájlt igényli, teljes hash-ellenőrzéssel; a runner semmit nem tölt le.

A `synthetic-input` kitalált LAB sorozatszámokat és dokumentációs IP-ket tartalmaz, nem hálózati megfigyelés. A `synthetic-output/result.json` `observation_started` mezője kizárólag offline rekorddekódolást jelent. Éles vagy tartós observer, capture szolgáltatás és automatikus átállás nincs.

## Kötelező további kapuk

1. A valódi logger biztos IP/MAC/sorozatszám-azonosítása és meglévő, passzív forgalommásolási pont igazolása. Enélkül nem indul inline proxy csak a kipróbálás kedvéért.
2. Első valódi, privát, korlátozott méretű csomagfelvétel; tényleges protokoll/profil/azonosítók, AC-mezők, egységek, státusz és eredeti eszközidő ellenőrzése termelés közben. Nem támogatott formátumnál külön fejlesztés, nincs automatikus fallback.
3. Legalább 48 órás párhuzamos megfigyelés két helyi éjféllel, nappali termeléssel és éjszakai nullával; friss egyedi rekordok, napi reset és teljes számláló folytonossága, ugyanazon felhős rekordok összevetése. Rés/replay/buffer/óraeltérés külön értékelendő. Ez még nem futott le, és a jelenlegi CLI nem minősíti automatikusan átvettnek.
4. Kiesés, újracsatlakozás, hibás és duplikált rekord, visszaesés és visszaállási út igazolása izolált körben, a működő adatút megőrzésével.
5. Külön konkrét kiadási jelölt és felülvizsgálható átvételi bizonyíték után külön átállás. Fizikai PV-idő/eredet és mérési határ igazolása önálló kapu marad. A mostani csomag sem adatforrást nem vált, sem site-ot nem aktivál.

Aktuális összesítés: [status.json](status.json). A következő lépés a logger és a forgalommásolat biztos azonosítása, majd az első valódi offline dekódolás.
