# Energiatervezés kapcsolás nélkül – 2026-12-03

Felhasználói követelmény: a fejlesztői PC, mosógép, mosogatógép és szárítógép
alatt ne kapcsolgassuk az áramot. A kapcsolási funkcióknak például bojlereknél
lehet helyük, külön feltételekkel. Nem nevekből találunk ki engedélyt:
az általános Energiatervező szerveroldali alapmódja kizárólag számítás.

## Működés

Az összevetéshez pozitív teljesítménybecslés/bizonytalanság, feladat-futásidő,
legkorábbi kezdés és befejezési határidő szükséges. A bekapcsolt, elavult vagy
ismeretlen kapcsolóállapot nem akadálya az energiaszámításnak. Csak mérő
eszköz és más automatika által kezelt fogyasztó is modellezhető, átvétel nélkül.
A meglévő kapcsolási policy a kapcsolási úté; a számítás a feladat megadott
időablakát használja. A tartomány, azonos futásidő, legfeljebb6óra/24órás
horizont, teljes forecast-szakasz és pozitív teljesítmény továbbra követelmény.

A tervezési űrlap csak energia-/feladatmezőket mutat. Mentéskor új append-only
tervezetverzió készül: can_start/can_stop/interruptible=false, kapcsolási
időparaméterek/ACK=null, korábbi verzió megmarad. Valós domain/scheduler/pilot
konfigurációt nem módosít. A tervezési ajánlás planning_only=true,
execution_eligible=false, can_create_session=false, can_issue_energy_commands=false.
A felület nem kínál vezérlési próbát. A szerver ezt régi archív ajánlással sem
engedi meg ebben a módban; a manager core is visszautasítja az ilyen tervet,
és kézzel létrehozott planning sessionből sem állít elő parancsintentet.

A külön entity867 kapcsolási pilot változatlan. Az eredeti kapcsolható
optimizer/core továbbra megköveteli a kapcsolási/állapot/domain-feltételeket;
ilyen út nincs általánosan engedélyezve a felhasználó által nem kapcsolható
fogyasztókhoz. Bojlerhez most nem állítunk be vezérlést vagy fizikai engedélyt.

## Ellenőrzés

- 116 funkcióteszt az új backend-image-en (96örökölt+20új): ON PC, ismeretlen
  kapcsolóállapot, csak mérő, domainfoglalás, energia-/időadat-hiány, forecast,
  változatlan állapotfüggő kapcsolási út, szerveroldali mód és parancskizárás.
- 99 kritikus Utility-regresszió ugyanazon image-en, nincs skip.
- 698 frontendteszt és offline build (694örökölt+4új).
- Valódi HTTP→PG16→hc_app→React/Chromium1440/390px: bekapcsolt, always_on
  fogyasztó profilmentése, számítás, ajánlásmentés/újratöltés; kapcsolómezők
  nincsenek, az autorizált session-kérés400, létrejött session0/parancs0.
  Nincs API-injektálás, JS-hiba vagy oldalkilógás. Az első negatív HTTP-próba
  Origin nélkül403-at kapott; a végső próba kezelői határon belül is igazolja
  a tiltást. A köztes log megmarad. Végső feliratok után teljes build/labor újra.
- Valódi PC-kontextus és friss éles forecast külön csak olvasó kivonata,
  hálózat nélküli jelölt-image számítása:128W±72W/30perc,92indulás, ready;
  legacy kapcsolható mód ugyanarra insufficient_data. ON állapot megmarad,
  live/shadow session elutasított; éles profil/API/config írás nincs.

A számítás feltételes további terhelés a történeti nettó alapra. A PC saját
múltbeli terhelése nincs leválasztva, a futó munkamenet nem áthelyezett.
Nincs igazolt fizikai mérleg, végrehajtási engedély vagy pénzügyi megtakarítás.

## Kiadás

Kétimage-es csomag külön release-könyvtárban. Nincs DB/env-migráció, hosttimer-
változás vagy eszközparancs. A PC fizikai áramellátását nem változtatja.
Az élesítés és az új mód teljes éles UI-átvétele még hátravan.
