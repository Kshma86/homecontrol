# Valós PC-adatú, kizárólag számítási próba – 2026-12-03

Felhasználói választás: a fejlesztői PC, entity123. Kifejezett utasítás:
ne kapcsoljuk le; az időpont tetszőleges. A korábbi példának megfelelő30perc
virtuális terhelést számoltunk, kapcsolási engedély/profil/időzítés nélkül.

## Megfigyelt bemenet

A PC pozitív teljesítménymintáinak átlaga128,4126W, tartománya56,1–171,1W.
A vizsgálat a24órás ablakból a legutóbbi2001minta korlátos részhalmazát olvassa:
1890pozitív minta, december2.14:53–december3.10:19CET. Nem teljes napi átlag,
nem egy konkrét feladat mérése és nem garantált jövőbeli profil. A virtuális
próba128W-ot és72W érzékenységi eltérést használ; nagyobb terhelés200W.

A friss éles előrejelzésen a meglévő energy_optimizer.scenario tiszta
számítási függvény futott,15perces indulásokkal,30perces azonos feladattal.
Az első és a legkisebb becsült importú időpont egyaránt december3.10:30–11:00CET.
Névleges energia0,064kWh, modell szerinti többletvételezés0kWh,
elmaradó visszatáplálás0,064kWh. A200W-os érzékenységi próba importja is0.
A legkorábbihoz képest eltolással kapott becsült importkülönbség0kWh.
A friss forecast hash-e és minden vizsgált időpont a JSON-ban rögzített.

## A próba határa

Ez energia-only, feltételes további terhelés a történeti nettó hálózati alapra.
A már működő PC saját korábbi fogyasztása nincs leválasztva az alapból;
a mostani munkamenetet nem időzítettük át. Nem egy ténylegesen végrehajtható
PC-indítás/leállítási ajánlás, megtakarítás vagy forintérték. A fizikai
végrehajthatóságot nem állítjuk igazoltnak.

A hagyományos optimizer a PC aktuális ON állapota és nem igazolt állapotváltási
előzménye miatt jelenleg nem ad kapcsolható futást. Ezt a kaput nem kerültük
meg: külön, kizárólag számítási próbát futtattunk. Ez nem a teljes éles UI→
mentettprofil→optimizer→ajánlás átvétele. A későbbi, nem kapcsolható fogyasztók
számítási módját külön kell integrálni és tesztelni, a végrehajtási kapuk
változatlanul hagyásával.

## Utóellenőrzés

A PC utolsó HC-állapotaON, PC-tervezet0, PC-workbench-esemény0. Backend és14
másik konténer változatlan. Nincs API/DB/profil/tarifa/config-írás, kapcsolási
parancs, session vagy telepítés. Csak olvasó lekérdezések és tiszta számítás.
Az első aggregáló SQL zárójelezését és az utóellenőrzésben a revíziótábla nevét
javítani kellett; az elutasított SELECT-ek nem módosítottak adatot.
