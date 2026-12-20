# ShineWiFi-X és a közös mérleg: konkrét lehetőségek, 2026-12-01

A felhasználó közlése: **Growatt MOD 5000TL3-XH, ShineWiFi-X, akkumulátor jelenleg nincs**. Nincs új helyi adapter bekötve. A ShinePhone-ban látott „utolsó update 2026.12.01 10:48:42” nem firmware-verzió; ebből szoftverfrissítés nem igazolt. A jelenlegi HA-diagnosztika `fwVersion=DN1.0` értéke az inverter rekordjában található, nem állítjuk róla, hogy a logger firmware-je.

## Meglévő HC/HA-adatút

Éles HA 2026.10.4, beépített `growatt_server`, `growattServer==2.2.0`; cloud polling, nem közvetlen helyi inverterolvasás. A [HA hivatalos leírása](https://www.home-assistant.io/integrations/growatt_server/) fiók/API-alapú Growatt-adatútról szól. A telepített kódban a `min` coordinator a részletek, beállítások és energiarekord összeolvasztását végzi; a [`min_energy` könyvtárhívás](https://github.com/indykoning/PyPi_GrowattServer/blob/master/docs/openapiv1.md) a `device/tlx/tlx_last_data` energiarekordot olvassa. A `min` itt API-eszköztípus; nem írja felül a felhasználó által megadott fizikai MOD típust.

A [célzott HA-diagnosztikában](pv-time-investigation.json) az ismert inverterazonosság egyezik, `pac` és `eacTotal` a működő AC-szenzorokkal egyezik. Van eredeti `time=2026-12-01 10:40:28` mező. **Az ugyanott kapott calendar epoch azonban 02:40:28 UTC-t és Asia/Shanghai (+8) zónát ad; ez hét órával eltér a Europe/Budapest szerinti értelmezéstől.** Az `utcTime` üres, `lastUpdateTimeText` más, régi időt ad. A falióra-szöveget ezért nem minősítettük automatikusan igazolt UTC mérési idővé. A nyers diagnosztikai válasz és konfiguráció/titkok nincsenek elmentve; csak mezőnevek, kiválasztott idő-/AC-értékek és az identitásegyezés logikai eredménye.

Ez egy lehetséges **új felhős bizonyítékszolgáltató** alapja lehet új hardver nélkül, ha a rekordidő és a telepítési időzóna szerződése igazolt. Az eddigi producer a HA `last_updated` mezőjét küldi; az csak HA-állapotfrissítési idő. A jelenlegi adapter szándékosan unknown/null fizikai időt ad. Egy jövőbeli bekötésnek ugyanabból az eredeti energiarekordból kell vennie az AC-számlálót, AC-teljesítményt és időt; nem rendelhet különböző korú HA-értékhez új időbélyeget.

## Helyi olvasási lehetőségek

| Út | Mit adhat? | Mi szükséges a konkrét telepítéshez? |
|---|---|---|
| **Grott proxy** | A logger eredeti csomagjainak helyi feldolgozása, továbbítással a Growatt felé. Nem kell hozzá firmware-csere. | Logger szervercímének átállíthatósága, firmware/csomagformátum azonosítása, valódi próbacsomag és megfelelő dekóder. A [beállítási út](https://github.com/muppet3000/homeassistant-grott/blob/main/docs/setup/datalogger.md) dokumentált. |
| **GroBro** | Újabb, titkosított MQTT-adatutakhoz helyi híd, opcionális Growatt-továbbítással. | A projekt a ShineWiFi-X/MOD támogatását jelenleg **kísérletinek** jelöli. A [projekt saját kompatibilitási táblája](https://github.com/robertzaage/GroBro) alapján ez vizsgálandó jelölt, nem kész HC-integráció. |
| **OpenInverterGateway / ESPHome** | Közvetlen helyi Modbus-olvasás alternatív loggerfirmware-rel vagy külön interfésszel. | [OpenInverterGateway](https://github.com/OpenInverterGateway/OpenInverterGateway) és [GrowattESPHome](https://github.com/pvprodk/GrowattESPHome) forrása elérhető. Firmware-/fizikai beavatkozás és adott hardverpróba kell; ebben a körben nem történt ilyen. |

A [gyártói ShineWiFi-X adatlap](https://au.growatt.com/upload/file/20220816/dc4f69c63c2d7a24e707fcb1b42be033.pdf) USB/Modbus RTU inverterkapcsolatot, ShineServer felé TCP-kapcsolatot és ötperces adatátvitelt ír le. **Ebből nem következik**, hogy a gyári logger helyben a 502-es porton szabványos Modbus/TCP szerverként lekérdezhető. Ilyen szolgáltatást nem állítunk és nem próbáltunk találomra.

A klasszikus Grottnál konkrét [MOD 5KTL3-XH / ShineWiFi 3.1.1.5 hibajegy](https://github.com/johanmeijer/grott/issues/676) és [ShineWiFi-X/TL3 dekódolási hibajegy](https://github.com/johanmeijer/grott/issues/702) indokolja a firmware/csomag szerinti ellenőrzést. A régi `rany2/grott` fork archivált, nem ezt választjuk automatikusan új kiadás alapjául.

A [Grott forráskódja](https://github.com/johanmeijer/grott/blob/master/grottdata.py) hibás/hiányzó rekordidőnél szerveridőre eshet vissza; a normál MQTT `time` mező önmagában nem bizonyítja, hogy az eszközből származott. Új HC-adapterhez külön kell megőrizni a rekordidő eredetét, nyers időzónáját, buffered/replay jelzést, dekódertípust, egység/skálát és forrásazonosságot. Egy ilyen fallback nem lehet measured-bizonyíték.

## Előkészített konfiguráció és tényleges kapu

A [konfigurációtervezet](site-configuration-draft.json) egyetlen inverter AC-kimenetét (`output_power_w`, `lifetime_energy_kwh`) és a meglévő ESP-P1 hálózati mérőt köti össze. Plant/inverter dupla összegzés és DC-bemenet AC-termelésként használata nincs. A `grid_pv_no_storage` a felhasználó jelenlegi akkumulátor nélküli állapotára készített tervezet; fizikai mérési határ ellenőrzése még szükséges. A probe idejére szóló `effective_from` nem éles aktiválási idő, azt majd frissen kell generálni.

A [friss MQTT-próba](site-live-readiness.json) mindkét forrás élő, nem retained csomagját fogadta, eredeti payloadot nem mentett, nem publikált és nem írt DB-be. A konfiguráció elfogadható, de PV-origin/idő ismeretlen, és a már NTP-szinkronizált hosthoz képest a P1 mérőóra még **5,005308 s** előnyt mutat. A szigorú fizikai időkapu ezt kizárja. A meglevő Utility becsült számítás ettől működik.

**A teljes mérleg aktiválása még nem kész.** Következő: a felhős rekordidő időzónájának ellenőrizhető tisztázása vagy helyi loggercsomag dekódolásának átvétele; P1 mérőóra-eltérés dokumentált, igazolt kezelése; közös mérési határ és lefedettség átvétele. Ezután külön, előre hatályos site-revízió és kiadás. A már javított Utilityhez nincs szükség mostani site-aktiválásra. A logger beállításait, routert, broker ACL-t és firmware-t ebben a körben nem módosítottuk.
