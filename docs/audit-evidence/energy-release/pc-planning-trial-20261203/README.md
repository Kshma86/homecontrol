# PC – teljes éles számítási használati próba, 2026-12-03

Felhasználói felhatalmazás: folytassuk a PC számítási profiljának mentését
és teljes éles próbáját. A korábbi kifejezett utasítás szerint a PC-t nem
kapcsoljuk le. A meglévő128W±72W becslés és30perces virtuális feladat maradt.

## Éles UI → API → SQL → újratöltés

Valódi Chromium, statikus/API-injektálás nélkül. PC/entity123 kiválasztása,
energiatervezési űrlap kitöltése és1.tervezetverzió mentése, friss forecast,
szimuláció, részletes összevetés, ajánlás mentése és újratöltés sikeres.
1440/390px képek, nincs JS-hiba vagy oldalkilógás. A browser-readonly.cjs
örökölt fájlnév ellenére ez szűkített íróműveleti próbafájl: csak a PC
constraints/simulate/recommendations három végpontját engedélyezi, minden
más módosító út és külső origin blokkolt.1profilmentés,1számítás,
1ajánlásmentés; nincs session-/power-/pilot-végpont engedélyezve.

A tervezet becsült128W±72W,1800s, legkorábban december3.11:15CET,
határidő december4.10:00CET. A felhasználó tetszőleges időpontot engedett;
a kezdés az első biztonságosan jövőbeli15perces rácspontra került.
can_start=false/can_stop=false/interruptible=false, kapcsolási időparaméterek
és ACK=null. Komfort/biztonsági megjegyzésben a PC változatlan munkamenete
és a kapcsolási tilalom rögzített. Ez nem kapcsolási vagy megszakítási jog.

A számítás90indulást vizsgált, névleges energia0,064kWh. Első és javasolt
futás11:15–11:45CET, becsült hozzáadott hálózati import0kWh, elmaradó export
0,064kWh; a nagyobb200W-os terhelésnél is0hozzáadottimport. Az eltolás
becsült előnye0kWh. A számítás feltételes többletterhelés a történeti nettó
alapra; a már működő PC múltbeli terhelése nincs leválasztva. Nem mért
feladatfogyasztás vagy igazolt megtakarítás; forintösszeg nincs.

## Végrehajtás kizárása és utóellenőrzés

A valós mentett ajánlás hash-ével, kezelői Origin/header mellett külön
session-kérés400 és planning_only_cannot_create_control_session. Ez már
valós archív ajánlással ellenőrzött éles API-tiltás, nem csak nemlétező hash.
Nincs vezérlési session vagy fizikai parancs. SQL-visszaolvasás: PC-tervezet1,
ajánlás1, session0, aktív power-schedule0. A PC jelzett állapotaON,
control mezők false/null. Az időpontok önmagukban semmit nem kapcsolnak.

Független release verify sikeres, két image és14másik konténer változatlan,
Compose változatlan, alkalmazás-újraindítás nincs. Séma/Utility/readiness/
worker/profil/tarifa/napi/forecast kapuk rendben. A két üzleti bejegyzés
az egyetlen tervezett éles adatváltozás; adatbázis-migráció nincs.
A meglévő867pilot régi unknown állapota megmarad, új próba nem indult.

A PC nem kapcsoló tervezési profiljának szűk éles használati próbája sikeres.
Ez nem a teljes EN-06/08 termékhatókör lezárása. Többfogyasztós tervezés,
bojlerek külön fizikai szabályozási feltételei, hosszabb pontossági/üzemi
megfigyelés és igazolt megtakarítás továbbra nyitott. Grott/auth halasztott.
