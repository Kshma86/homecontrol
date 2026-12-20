# Utility funkcióhiba – élő diagnózis, 2026-12-01

A felhasználó szerint a szaldó, fázisterhelés, közös energiamérleg és fogyasztás/termelés grafikon nem ad használható eredményt. **A hiba igazolt; a site bekapcsolása nem oldja meg a P1-minták kizárását.** Ez megfigyelési csomag, javítást vagy aktiválást nem végez.

## Ellenőrzött ok és határ

A három éles konténer healthy/restart0, a P1 élő adatfolyam friss, a lekérdezett Utility-végpontok HTTP200-at adnak. A mai szaldó számértékei viszont NULL-ok; a napi energiatörténet egyik P1-irányban sem ad órás adatot. A szolgáltatások elérhetősége ezért nem volt elegendő funkcionális átvételi feltétel.

A [P1 időmegfigyelés](p1-time-observation.json) 3388 mai mintájából mind a 3388 fizikai forrásideje 26,432–27,795 másodperccel későbbi a szerver fogadási idejénél. Hibás CRC, retained/replayed jelölés és érvénytelen timestamp egyiknél sincs. A `p1_provenance_contract.usable_row()` a v1 eredetsoros `source_time > received_at` esetet kizárja; a szaldó, fázisstatisztika és P1 energiaórák ugyanazt a kaput használják. A 28 s-os szintetikus minta ugyanezen kódon kizárásra kerül. A mai history-lekérdezés valamivel korábban és tágabb ablakban 3416/3416 kizárt mintát mutatott; az eltérő darabszám a lekérdezési időpont/ablak különbsége.

Ez a közös P1-olvasási szabály az előző P1-image-hez képest a site-alap kiadásban változatlan volt, tehát a hiba nem tulajdonítható bizonyíték nélkül az utolsó site-telepítésnek. A v1 eredetsor nélküli korábbi mintáknál nem futott ez a kizárás, ezért régebbi és újabb adatok láthatósága eltérhet.

A szerveren NTP engedélyezett, a systemd-timesyncd aktív, de `NTPSynchronized=no`; a státusz 0 fogadott csomagot és 34 perc 8 másodperces pollintervallumot mutat. **Ez nem bizonyítja önmagában, hogy a szerver vagy a villanyóra a pontatlan.** A szerver tényleges abszolút időpontosságát és az NTP elérési hibáját még tisztázni kell. Az órát, NTP-beállítást és firmware-t nem módosítottuk.

A Growatt-termelési és kijelölt fogyasztói idősorok az API-ban jelen vannak; a teljes grafikon vizuális működését böngészővel ebben a körben nem ellenőriztük. A közös fizikai házmérleg külön PV-idő/eredet és operátori konfiguráció nélkül továbbra sem állítható elő; a P1 időhiba megszüntetése ezt önmagában nem zárja le.

## Következő

Először a szerver/mérő időeltérést és a történeti Utility-számításokra alkalmazott időszabályt kell rendezni, a nyers idők és eredet megőrzésével. Ezután a valós szaldó-, fázis- és görbeértékeket is ellenőrizni kell, nem elég a HTTP200. A site aktiválása külön konfigurációs feladat marad; nem történt bekapcsolás, adatbázis-átírás, image-csere vagy restart. Az [aktuális funkcionális állapot](functional-status.json) felülírja a korábbi rövid kiadási átvétel alapján feltételezett teljes Utility-működést, magának a deploy sikerének bizonyítékát nem módosítja.
