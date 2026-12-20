# Szimulációk és mentett ajánlások részletei – 2026-12-03

Frontend-kiegészítés a meglévő Energiatervezőhöz. Az első megvalósítható és
a javasolt futás azonos feladatának energiaigénye, becsült hálózati
többletvételezése és elmaradó visszatáplálása egymás mellett látható.
A nagyobb teljesítménybecslés melletti import érzékenységi próba, nem
garantált felső határ. Külön nyitható táblázat mutatja mind a legfeljebb97
megvalósítható indulást, az első és javasolt időpont megjelölésével.

A mentett ajánlás ugyanazt az összevetést mutatja újratöltés után is,
egyértelműen mentéskori eredményként. Újrafrissítést és új szimulációt
nem indít magától. Hiányos régi dokumentumnál részletek nélküli jelzés van,
hiányzó érzékenység nem nulla. Eltérő futásidő/energiaigény, hibás számok
és nem vizsgált választott időpont nem kap érvényes összevetést.

Nincs új backend/API/számítási algoritmus, tarifa vagy valós profilkitöltés.
A modell továbbra történeti, becsült; nincs igazolt pénzügyi megtakarítás,
terhelésleválasztás vagy eszközparancs. Valós profiladatot nem találtunk ki.

## Ellenőrzés

694 frontendteszt és offline Vite-build, ebből8 új: valódi nulla, azonos
indulás, azonos szolgáltatás, hibás/régi dokumentum, időpontlista-kötés,
korlátos darabszám és teljesítmény-érzékenység. Valódi HTTP/SQL/React/Chromium
1440/390px labor: profilmentés, forecast, szimuláció, részletes összevetés,
vizsgált indulások, ajánlásmentés és újratöltött archív összevetés. A labor
eldobható SQL-t használ, nincs MQTT-kapcsolat vagy éles adatírás/pilotindítás.

Az első böngészőtesztben a mostani és mentett alternatívalista két azonos
címkéje miatt pontosítani kellett a teszt kijelölését; logja megmarad.
A mobil első változata túl széles első oszlopot adott, ezért a rövidített
címkés összevetés saját fix oszloparányt kapott. Egy külön CSS-importot
nem támogatott a meglévő Node-esbuild tesztharness; ezt elhagytuk, a lokális
stílus a komponensben van. A köztes teszt/build és képek megmaradnak.

Restore: változatlan174backend- és251frontend-forrás hash-e ellenőrzött.
Az eredeti785 fájl és lezárt szülők változatlanok. A live backend változatlan;
a korábbi96+99 backendteszt bizonyítéka örökölt, új backendfutást nem állítunk.
A végső frontend-image és39 helpertesztes telepítő külön kiadási csomag.
