# Első fényfüzér és PC – éles, kapcsolás nélküli közös próba

Dátum: 2026-12-03. A kezelő az első fényfüzért választotta, névleges
fogyasztását nem ismeri. A Play outdoor csatornája entity4-re mutat
(Nappali_asztal / profilnév Konnektor · Nappali); ez nem a 867-es második füzér.

A meglévő napi 16–18 CET Play-ablakból átvettük a holnapi, 2026-12-04
16–18 CET kétórás feladatot. Nem találtunk ki rugalmasabb komfortablakot.
A meglévő 24 órás power-adatok 284 mintájából 272 nulla, 12 egy watt;
1±1 W becsült tervezési teljesítményt mentettünk. Ez alacsony felbontású
forrásból választott proxy, nem igazolt névleges vagy átlagos fogyasztás,
a bizonytalanságsáv sem kalibrált konfidenciaintervallum. A névleges
adat később javítandó. A nulla mintákat nem tekintjük bekapcsolt névleges
fogyasztásnak, a pozitív mintákból sem állítunk feladatfutás-bizonyítékot.

Éles UI → profilmentés (revision1) → közös számítás sikeres. A tervezet
can_start/can_stop/interruptible=false, nincs kapcsolási jóváhagyás.
A PC eredeti revision1, 128±72 W, félórás feladata és története változatlan.
A Play csatorna minden mezője és a power_wall_policy SQL-visszaolvasva
a próba előtti állapottal egyezik. A PC jelzett állapota előtte/utána ON.

52 időpontpár, két feladat becsült összenergiája 0,066 kWh.
Javaslat: PC december4. 09:00–09:30 CET, fényfüzér 16:00–18:00 CET.
Első indulásokkal 0,066, javaslattal 0,002 kWh feltételezett többletimport;
0,064 kWh elmaradó export, magasabb teljesítménybecsléssel 0,004 kWh import.
Ez további feltételezett terhelés modellje, a PC jelenlegi fogyasztását
nem vonja ki a történeti alapból. Nincs igazolt megtakarítás vagy tényleges
végrehajtás. A két választott feladat időablaka nem fed át: a közös export
ütközéses felhasználását ez az éles eset nem teszteli, azt a korábbi labor igen.

Valódi Chromium1440/390px, pozitív eredménytábla és képek ellenőrzöttek;
nincs oldalkilógás, mobilon a táblázat vízszintesen görgethető. Kizárólag
az entity4 tervezetmentése és a mellékhatás nélküli joint/simulate POST
engedélyezett, egyéb író HTTP blokkolt. Nincs API- vagy statikus injektálás.
Új ajánlásarchívum/session nem jött létre, mindkét fogyasztó története változatlan.

Két ellenőrzőhiba megőrizve: attempt-1 a sikeres HTTP-válasz simulation
mezőjét hibásan resultként kereste; attempt-2 a helyesen blokkolt
page-usage/event telemetriát hibának számította. Ezek után nincs új
profilmentés, csak számítási és UI-ellenőrzés ismétlődött. A végleges
browser.json ok=true, a browser-run.json exit_code0. Alkalmazáskód-javítás,
imagecsere, újraindítás vagy Play-módosítás nem történt.

A szűk két valós profilos használati próba teljesült. EN-06 teljes hatóköre,
hosszabb megfigyelés, pontosabb fényfüzér-teljesítmény, Zigbee power-kulcsú
visszamérés és a külön forecast-időszak pontozása továbbra is nyitott.
