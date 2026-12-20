# HomeControl játszótér: történeti és összekapcsolt virtuális próbák

A `model.py` tiszta Python állapotgép; a `run_scenario.py` valódi MQTT-n végrehajtott,
véges és naplózott részpróba. Két kizárólag mesterséges eszköz támogatott:
`sim-relay` (ON/OFF, rögzített 60 W névleges modell) és `sim-climate` (power/setpoint,
16–30 °C). A klímának nincs hődinamikai modellje; nincs valódi készülékdriver.

A végrehajtott céloldali telepítést, a kezelési parancsokat és az átvételt a
[verziózott csomag](../../maintenance/installation-target-simulator-159-20261215/README.md) rögzíti.
A modellek és a MQTT-runner ennek a forrásnak a hash-azonos másolatai; a target controller
szándékosan az egyetlen kijelölt .159 géphez, Docker-engine-hez és izolált profilhoz kötött.

Az eszközök a `hc-playground/v1/<új-run-id>/` névtérben dolgoznak. Parancs eredete
kizárólag `synthetic`; a visszaállított klón mérései `backup-replay` eredetű külön
üzenetek. Minden kimenet `simulated=true`, `physical_execution=false`,
`control_eligible=false`. Történeti mérés nem válik friss vezérlési adattá.
Nincs éles HC-szinkron, normál készüléktémára publikálás, adatbázisba írás,
outbox-/intent-/brokerállapot visszajátszás vagy fizikai ACK.

Teszt:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/playground/test_model.py
```

Ne futtasd a MQTT-runnert tetszőleges hoszton/brokeren: saját maga is kizárólag
loopback/no-route namespace-et enged. A konténeres, rögzített image-es target
launcher biztosítja a további gép-, HBA-, payload- és mountellenőrzéseket.
Új futás új azonosítót és naplót kap. Megszakadt futás nem folytatható/replayelhető.

A [szimulációs UI](ui/README.md) a HC próba-feliratából vagy a `/playground/` oldalon érhető el.
A standard gyakorlat mellett már [választott történeti időablak](history/README.md) is
visszajátszható: mérés → HC teljesítmény-hiszterézis → két virtuális relé → összehasonlító
grafikon és naplóellenőrzés. A normál HC eszközleltárába nem kerültek virtuális eszközök.

Új [ablakvédelmi visszajátszás](window/README.md) is választható: eredeti kontakt-eseményekből
a HC ablakvédelmi komponense két virtuális klímát vezérel, mentett vagy nulla késleltetéssel.

Az [összekapcsolt próba](coupled/README.md) már a ténylegesen kötött elszívó `power`
mérését és az elsődleges levegőbevezető ablakot használja. Közös HC-logika vezérel egy
virtuális elszívót és két összehasonlított klímát, bemenet–döntés–visszaigazolás idővonallal.


Az [összetett hibagyakorlat](faults/README.md) kapcsolatvesztést, elveszett választ és
folyamatmegszakítást ellenőriz. Az UI **Új gyakorlat · alaphelyzet** gombja új munkamenetet
nyit, a korábbi bizonyítékokat megőrzi. A december15-i mentésből előkészített, külön választható mintaszakasz már visszajátszható.
A teljes OS-újraindításos átvétel állapota a [befejezési csomagban](../../maintenance/installation-target-playground-finish-159-20261215/README.md) követhető.


A négy egyeztetett befejező játszótér-lépés ellenőrzött: összetett hibagyakorlat,
naplómegőrző reset, új mentésből külön adatváltozat és teljes OS-reboot utáni átvétel.
A végső55 eredmény megőrzött/újraellenőrzött; a részletes, hatókörrel ellátott
[lezárás](../../maintenance/installation-target-playground-finish-159-20261215/README.md) rögzíti a bizonyítékokat.


A [teljes napi bővítés](day/README.md) a meglévő hat gyakorlat mellett13 nyílászáró,
kötött elszívó és három szabályváltozat közös, folyamatos napi próbáját adja.
UI: `/playground/day/`. A [tartalékgép eljárása](../../maintenance/installation-target-playground-day-159-20261216/STANDBY_RUNBOOK.md)
és aktuális read-only leltára elkészült; a felügyelt fizikai átállás továbbra nyitott.
