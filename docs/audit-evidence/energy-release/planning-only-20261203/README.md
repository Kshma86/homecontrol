# Energiatervezés kapcsolás nélkül – kiadás, 2026-12-03

Felhasználói követelmény: a PC és a háztartási programgépek alatt ne
kapcsolgassuk az áramot; kapcsolható feladatok például bojlerekhez külön
szabályozást igényelnek. Az általános Energiatervező szerveroldali alapmódja
kizárólag energiaszámítás. Nincs név szerinti kapcsolási engedélyezés.

Az ON vagy csak mérő fogyasztó is modellezhető, kapcsolási állapotváltás és
meglévő automatika átvétele nélkül. Teljesítmény, bizonytalanság, feladat-
futásidő és időablak szükséges. A mentett számítási tervezet kapcsolási mezői
false/null; valós domainkonfigurációt nem módosít. Az ajánlás nem végrehajtható:
API és manager core is elutasítja belőle a vezérlési sessiont. A szerver
tervezési módban régi archív ajánlással sem enged új vezérlési sessiont.

A külön entity867 kapcsolási pilot változatlan. Az eredeti kapcsolható
optimizer/core fizikai/domain/frissességi kapui megmaradnak. Bojlerhez itt
nem állítunk be fizikailag kapcsolható fogyasztót vagy automatikus engedélyt.
A PC áramellátásához a kiadás nem nyúl.

116 backend-,99kritikus Utility-,698frontend- és38helperteszt sikeres.
Valódi HTTP/SQL asztali–mobil próba: ON+always_on fogyasztó, profilmentés,
számítás, ajánlás/újratöltés, autorizált session-kérés elutasítva; session0,
parancs0. Valódi PC/forecast readonly adaton izolált új optimizer ready,
régi kapcsolható út ugyanarra insufficient_data. Nincs éles profilírás.
[Fejlesztési bizonyíték](../../energy-development/planning-only-20261203/README.md).

## Telepítés

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/planning-only-20261203/release.py deploy --accept-maintenance-window
```

A sudo innen jelszót igényel, ezért saját szerverterminál szükséges.
A deploy friss teljes preflightot, védett-env/source/Utility/séma-ellenőrzést
és Compose/séma-mentést végez. Csak backend/frontend image-frissítés;
nincs DB/env-migráció, timer- vagy eszközmódosítás. A14másik konténer és az
ingest változatlanságát ellenőrzi. Az image-ek teljes Docker-configja és
alaprétegei megmaradnak;174backend- és77dist-hash külön ellenőrzött.
Kb.1–2perc alkalmazásmegszakítás lehet; a PC fizikai áramellátása változatlan.
A meglévő backend-karbantartási vezérlési kapukat megtartja; aktív ciklusnál
megáll. Új külön állapotkönyvtár: maintenance/planning-only-20261203-state.
Hiba esetén célzott rollback; régi mentéseket és utólagos Compose-szerkesztést
megőriz. Visszaállítás: ugyanez rollback --accept-maintenance-window.

A telepítés utáni szemantikai kapu a szerver planning_only=true és
can_issue_energy_commands=false/can_create_control_session=false értékeit is
ellenőrzi. Deploy után külön readonly verify és a PC nem kapcsoló profiljának
valós UI/API-s használati próbája következik. A jelen kiadás előkészítése
nem változtatta meg az éles rendszert és nem indított új kapcsolási próbát.
