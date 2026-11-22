# HC-41 – ESP S14 átállás és éles átvétel

**Végállapot, 2026-11-21: FINAL éles és ellenőrzött; HC-41 a vezérlőbusz/ESP
hatókörben lezárva, dokumentált P1-kivétellel.** Névtelen1883/1884 és hibás
jelszavas belépés, valamint tiltott ESP-topicírás ténylegesen elutasítva.
Retained online, restart utáni reconnect, host/Docker/IPv6 MQTT-határ és
korrelált OFF-nyugta/utóállapot igazolt. Terheléses fizikai STOP nem volt;
a206-os hiba megmaradt. **A stage és final parancsot nem kell ismételni.**
[Lezárási jegyzőkönyv és megmaradó feladatok](hc41-closure-20261121.md).
Az alábbi időrendi bejegyzések és telepítési utasítások történetiek.

**Frissítés, 2026-11-21 20:26 CET: a felhasználó feltöltötte az S14-et, élőben ellenőrizve.**
ESP `2.9.2-S14`, boot `2f383254`; a broker a `hc_esp_irrigation` identitást
igazolja. Friss, nem retained, aktuális kapcsolatgenerációjú Nano 0.14-S11/boot25
adat, Manual/Winter, pumpa 0/csapmotor 0. Timeout/retry/küldési hibák az új bootnál 0.
HC health 200, DB/MQTT rendben, a backend/ingest/Tuya/X10/klíma/Growatt/Zigbee
hitelesített visszakapcsolódása és a P1 MQTT-adatút is igazolt.
**A stage még aktív: a final parancs helyi sudo-val futtatandó.** A final
frissességi/identitási kapuja az ellenőrzéskor sikeres volt. Fizikai STOP-próba
nem történt, a korábbi 206-os csapáramhiba megmarad; HC-41 még nincs lezárva.
[Élő ellenőrzés](audit-evidence/hc41-esp-s14-20261121/s14-live-20261121T192628/checks.json).
Az alábbi korábbi lépések történeti állapotok.

**Frissítés, 2026-11-21 20:19 CET: a felhasználó alkalmazta a stage fázist.**
Az élő broker mind a kilenc fájlja egyezik a stage csomaggal. HC MQTT-kapcsolat
és friss S13a/Nano-adatok visszatértek, Manual/Winter, pumpa 0/csapmotor 0.
Külön, csak CONNECT/DISCONNECT éles próba: az új ESP-jelszó elfogadva,
hibás jelszó elutasítva, átmeneti legacy belépés még engedélyezve.
**Következő lépés a privát S14-sketch feltöltése. A stage parancsot nem kell ismételni.**
[Éles stage bizonyítékok](audit-evidence/hc41-esp-s14-20261121/stage-live-20261121/state.json).
Az alábbi eredeti előkészítési állapotot ez a bejegyzés frissíti.

2026-11-21. **A feltölthető ESP–HC csomag elkészült és tesztelt. Nincs élesítve,
HC-41 még nem lezárt.** ESP: **2.9.2-S14**. Nano-frissítés és HC backend/frontend
image-csere ehhez nem kell.

## A feltöltendő program

[Privát, jelszóval kitöltött, egyben másolható esp.ino](../backups/mqtt-access/hc41-esp-s14-20261121/esp/esp.ino).

Csomag: `/srv/docker/homecontrol/backups/mqtt-access/hc41-esp-s14-20261121`.

**A `firmware/irrigation/esp/esp.ino` fejlesztői forrásában szándékosan üres az
MQTT-jelszó. Feltöltéshez a privát csomag `esp/esp.ino` fájlja kell.**
Az Arduino IDE-ben továbbra is egyetlen `.ino` használható, külön fejléc nélkül.
A privát forrás és a bináris hitelesítő adatokat tartalmaz; ne kerüljön Git-exportba.

Cél: ESP32 Dev Module (`esp32:esp32:esp32`), ESP32 core 3.3.7, a meglévő
helyi könyvtárakkal. Programhely 1 047 999 / 1 310 720 B, statikus RAM 62 240 / 327 680 B.
Arduino IDE-s USB-feltöltés használható. A kész alkalmazás `firmware/esp.ino.bin`,
a teljes flashkép `firmware/esp.ino.merged.bin` a privát csomagban van.
A régi S13 OTA-telepítő más csomagformátumot vár; erre a csomagra nem futtatandó.

Célcím marad `192.168.1.133:1883`. Külön `hc_esp_irrigation` felhasználó,
48 karakteres véletlen jelszó. Hiányzó/rövid jelszó vagy eltérő eszközuser esetén
nincs CONNECT; elutasítás után 5 másodperces korláttal ugyanazzal a hitelesítéssel
próbálkozik, névtelen visszaesés nélkül. OTA/Nano helyi kiszolgálás megmarad.
Jelszó nem kerül diagnosztikába vagy soros naplóba.

## Élesítési sorrend

Mindkét alkalmazási lépés újraindítja a **közös MQTT-brokert**, rövid kapcsolatmegszakítással.
Felügyelt karbantartási ablak és működő helyi fizikai leállítás szükséges.
A script közös backup-lockot használ; eltérő brokerfájl/image/mount/port vagy
folyamatban lévő mentés esetén módosítás előtt leáll.

A privát provisioning-mentés titkosítása és visszaolvasása **elkészült**:
`backups/mqtt-access/hc41-esp-s14-20261121.tar.gz.age`, 33 ellenőrzött fájllal.
A csomag a kanonikus `secrets/manifest.txt` része is lett. Ez célzott
provisioning-mentés; nem új teljes HC/DB-mentés.

1. **HC átmeneti alkalmazás**, a régi ESP működését megtartva:

   `sudo python3 /srv/docker/homecontrol/scripts/activate_esp_mqtt.py --package /srv/docker/homecontrol/backups/mqtt-access/hc41-esp-s14-20261121 --phase stage --apply --supervised`

   Az 1883-on ideiglenesen a korábbi szűk névtelen ESP-jogok és az új jelszavas
   belépés is működik. Ez még nem audit-lezárás. Más kliensek jelszava és ACL-je
   megmarad; új LAN-port nem nyílik.

2. **A fenti privát ESP-sketch feltöltése Arduino IDE-ből.** Nano 0.14-S11 változatlan.
   Az új `2.9.2-S14` verzió, `mqtt_auth=username_password`, port1883 és azonos
   boothoz tartozó Nano-adat ellenőrzendő. A broker naplójában az ESP-klienshez
   a `hc_esp_irrigation` felhasználónak kell tartoznia.

3. **Névtelen ESP-belépés megszüntetése:**

   `sudo python3 /srv/docker/homecontrol/scripts/activate_esp_mqtt.py --package /srv/docker/homecontrol/backups/mqtt-access/hc41-esp-s14-20261121 --phase final --apply --supervised`

   Csak stage állapotból indul, legfeljebb 40 s-os, nem retained, aktuális
   HC-kapcsolatgenerációjú S14/Nano-adattal, azonos ESP-boottal, egészséges Nano
   mellett, Manual/Winter, pumpa 0 és csapmotor 0 állapotban. Az utóbbi 10 perces
   brokernaplóban hitelesített ESP CONNECT is kell. Régi bootdiagnosztikánál
   az Öntözés **Diag now** és **Nano status** lekérése szükséges.
   Az 1883 ezután kizárólag jelszavas ESP-listener. A port és az ESP-forráscímre
   szűkített hálózati védelem megmarad, a névtelen hozzáférési kivétel megszűnik.

4. **Csak olvasó ellenőrzés újracsatlakozás után** – szükség esetén előbb ismét
   Diag now/Nano status:

   `sudo python3 /srv/docker/homecontrol/scripts/activate_esp_mqtt.py --package /srv/docker/homecontrol/backups/mqtt-access/hc41-esp-s14-20261121 --phase check --output /srv/docker/homecontrol/docs/audit-evidence/hc41-esp-s14-20261121/live-acceptance.json`

   A végleges fájlokat és a friss hitelesített kapcsolatot ellenőrzi; maga nem
   küld MQTT-parancsot, és nem állít audit-lezárást.

Ebben a környezetben a `sudo -n` jelszót kért: **az éles alkalmazás helyi sudo-futtatást
igényel**. Automatikus brokerrestart és firmware-feltöltés nem történt.

## Ellenőrzés és lezárási feltételek

| Ellenőrzés | Bizonyíték / hátralevő éles átvétel |
| --- | --- |
| Firmware | 154 host PASS, benne tényleges sketchből futó credential-/reconnect-/LWT-paraméterpróbák; célfordítás sikeres. |
| Telepítő és recovery | 32 Python-teszt: részleges írás recovery, drift tiltása, restart-hiba utáni visszaállítás és backup-integritás is. |
| Broker | 24 offline próba az élesével azonos image-en. Auth/ACL, STOP-üzenet tesztfeliratkozóig, valódi LWT kényszerű tesztkliens-megszakításból, retained offline/online és reconnect. Fizikai kimenetig nem terjed. |
| Új éles firmware/auth |Még nincs telepítve/feltöltve. A check parancs új proof-fájlt készíthet. |
| Tiltott kliens/topic/hálózat |Éles CONNECT/ACL és idegen forrás/IPv6 ellenőrzés még szükséges; a labor nem hálózati penetrációs próba. |
| Felügyelt STOP |Éles HC→ESP→Nano kérés/nyugta és pumpa-/csapmotor-visszajelzés kell; publish-siker nem elfogadás. Tényleges fizikai leállás csak megfelelő bekötésen igazolható. |
| További kliensek |Brokerrestart után backend, ingest, Zigbee/bridge telemetria és PC dashboard/Explorer reconnect ellenőrzése szükséges. |

**Bekapcsolás utáni megfigyelés:** a felhasználó 2026-11-21-én bekapcsolta az ESP-t;
néhány másodperces S13a / Nano 0.14-S11 minta érkezett, ESP-boot `7a4ceeb1`,
Nano-boot 25, Manual/Winter, pumpa 0, csapmotor 0. A közel 49 órás adathiány megszűnt.
Ez a régi firmware visszatérését igazolja. A meglévő 206-os csapárammérési hibát
ez a feladat nem oldja fel és nem nyugtázza.

### Megtartott ADA P1 kivétel

Az 1882-es P1 névtelen hozzáférése
[kifejezett korábbi felhasználói kérés](../maintenance/utility-p1-mqtt-anonymous-20261116/README.md).
A `mount_point homecontrol/tele/p1/ada-1/` és ACL megmarad; az ezen beírt
command-topic is a P1-mérési névtér alá kerül, nem a vezérlőbuszra. Ezt a labor
igazolta. **Más LAN-kliens továbbra is hamisíthat P1-mérést**; a P1 adatforrása
nincs kliensenként hitelesítve. A lezárási bejegyzés ezt dokumentált kivételként
köteles feltüntetni. Nem állítható, hogy minden listener és minden mérési forrás
hitelesített. Kivétel nélküli forrás-hitelesítés feltétele esetén a P1 külön
döntést igényel; az ESP átállítása önmagában nem elég.

## Visszaállítás

Hibánál a telepítő megkísérli az előző fázis fájljainak visszaállítását és a
broker újraindítását. Privát `activation-*.json` nyugta készül;
`failed_requires_recovery` állapotban kézi beavatkozás kell.
Az eredeti broker ismert félbemaradt átállásból is visszaállítható:

`sudo python3 /srv/docker/homecontrol/scripts/activate_esp_mqtt.py --package /srv/docker/homecontrol/backups/mqtt-access/hc41-esp-s14-20261121 --phase rollback --apply --supervised`

Utána a csomag `rollback/esp/esp.ino` vagy `rollback/firmware/esp.ino.bin` S13a
programja használható; az eredeti kiadási manifesttel egyeznek.
**Az original rollback már nem ismeri az S14 jelszavát.** Az S14 megtartásához
stage konfiguráció szükséges, nem teljes original rollback.
MQTT-kieséskor Wi-Fi mellett OTA, illetve Arduino IDE-s USB-feltöltés használható.
A régi broker/ESP csak a meglevő szűkített hálózati határral állítható vissza.
Megváltozott éles beállításokra a csomagot nem szabad ráerőltetni: új csomag kell.

## Előkészítő eszközök

- [prepare_esp_mqtt.py](../scripts/prepare_esp_mqtt.py): új privát csomag az élő broker másolatából, külön jelszó, offline hashelés.
- [test_esp_mqtt_broker.py](../scripts/test_esp_mqtt_broker.py): hálózat nélküli brokerlabor, szintetikus hitelesítéssel.
- [seal_esp_mqtt.py](../scripts/seal_esp_mqtt.py): célfordítás, tesztbizonyítékok és történeti rollback összekötése.
- [backup_esp_mqtt.py](../scripts/backup_esp_mqtt.py): age-titkosítás, tényleges visszafejtés és minden fájl hash-ellenőrzése.
- [activate_esp_mqtt.py](../scripts/activate_esp_mqtt.py): stage/final/check/rollback, driftvédelem és naplózás.

[Új bizonyítékok](audit-evidence/hc41-esp-s14-20261121/README.md).
Az eredeti audit és a november 8-i történeti státuszok nem lettek átírva.

