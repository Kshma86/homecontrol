# Utility P1 óraeltérés javítása – 2026-12-01

A változatlan éves jelöltből 861 fájlos izolált munkafa készült, 14 módosított/új fájllal. A szülőből és explicit payloadból visszaállító helper minden hash-t ellenőriz. Az eredeti munkatéri alkalmazásforrások nem módosultak.

A szigorú `usable_row()` alapértelmezése továbbra is 0 s jövőbeli eltérés. Csak a három történeti Utility-olvasó kap külön, legfeljebb 60 s pozitív óraeltérést kezelő szabályt. Az órás P1-felosztás ilyenkor az eredeti fogadási időre támaszkodó becslés; a nyers forrásidő és eredet változatlan. Az időalapváltás megszakítja az interpolációt. A hibás CRC, szimuláció, becsült eredet, retained/replay, hibás timestamp és 60 s feletti eltérés továbbra is kizárt. A site/fizikai mérleg nem kap könnyítést. Az ingestben levő közös modulmásolat a jelöltben egyezik, de ingest-kiadásra nincs szükség.

A szaldó a hibás legutolsó mintánál nem lép vissza régebbi jó számlálóra. A UI a szaldó/fázis/P1-görbe mellett külön jelzi a fogadási idő szerinti becslést, nem állít közös fizikai mérleget.

221 célzott backendteszt sikeres a jelöltön és a tényleges kiadási image /app moduljain. Ezek közt a 6 új, óraeltéréses regresszió, három Utility-olvasó és a szigorú fizikai mérleg/szerződés tesztjei szerepelnek. 564 frontendteszt és Vite-build sikeres; 3 új render-próba a jelzést és a fizikai házmérleg megőrzött hiányát ellenőrzi. Az első image-tesztharness hiányzó tests importútvonala javult, a köztes hibás log megmaradt.

60 valódi P1-mintát csak olvasó lekérdezéssel, mentés nélkül vittünk hálózat nélküli laborba: előtte fázislefedettség 0 s, szaldó és görbe NULL; utána 589,943 s/60 fázisminta, 0,105 kWh részszaldó, ismert 0 import és 0,105 export. Ez rövid valódi ablak, nem teljes napi/éves üzemi átvétel. A teljes élő snapshot közvetlen új klienskapcsolata nem sikerült, ezért hiteles meglévő SQL-ellenőrzővel és izolált mintaszámítással igazoltuk a javítást. Második backend/worker nem indult.

Az NTP csak lekérdező próbája szerint a DHCP által megadott szerver nem válaszolt; a beállított tartalék ntp.ubuntu.com kb. +22,774 s szerveroldali eltérést jelzett, 44,8 ms RTT mellett. Óraállítás, NTP-konfiguráció és szolgáltatásmódosítás nem történt; a tartós hostszinkron külön rendezendő.

A [kiadási csomag](../../energy-release/utility-clock-20261201/README.md) csak backend/frontend image-et cserél, DB/ingest/feature aktiválás nélkül. Tényleges éles eredmény csak a root deploy szemantikai átvétele után állítható.
