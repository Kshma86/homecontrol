# Ajánlott időszak fogyasztási megfigyelése – kiadás, 2026-12-03

Új csak olvasó panel a mentett számítási ajánlás mellett. Az archív SHA-hoz
és eredeti időszakhoz kötött GET-végpontot használ. Natív eszközszámláló és
HC teljesítményből számolt becslés külön jelenik meg, saját lefedettséggel.
Le nem zárt időszak/hiány/részleges/teljes időlefedettség külön, ismert nulla
megmarad. Nincs összegzés, fizikai végrehajtási vagy megtakarítási állítás.

137funkcióteszt,99kritikus Utility,704frontendteszt/build,38helperteszt,
valódi HTTP/SQL asztali–mobil próba sikeres. A natív0/teljes és számított
0,03kWh/részleges eredményt laborban külön ellenőriztük, kapcsolási parancs0.
A valós PC mentett ajánlása a readonly adapterpróbában még pending volt;
a tényleges lezárt időszaki fogyasztás későbbi átvétel.
[Fejlesztési bizonyíték](../../energy-development/recommendation-observation-20261203/README.md).

## Telepítés

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/recommendation-observation-20261203/release.py deploy --accept-maintenance-window
```

A sudo innen jelszót igényel, saját szerverterminál szükséges. A helper friss
teljes preflightot, védett-env/source/Utility/séma-ellenőrzést és Compose/séma-
mentést végez. Csak backend/frontend image-frissítés, nincs DB/env-migráció,
profilírás, hosttimer-változás vagy eszközparancs.14másik konténer és ingest
változatlansága követelmény. Teljes Docker-config/alaprétegek megmaradnak,
175backend/77dist-hash ellenőrzött. Kb.1–2perc alkalmazásmegszakítás lehet,
a PC fizikai áramellátását nem változtatja.

A meglévő backend-karbantartási vezérlési kapuk megmaradnak. A korábbi
unknown867esemény csak explicit HC kéziOFF/letiltottPlayidőzítés és friss
valós OFF-visszajelzéssel számít rendezettnek. Ha active_control_cycle
és energy_pilot=1jelenik meg, a PC-hez ne nyúlj: Play/Karácsony/Második
fényfüzér/Kézi kapcsolás/Kikapcsolás frissítheti ennek a külön konnektornak
az OFF-visszajelzését. Futó más vezérlést a helper nem állít le és nem kerül meg.

Saját új állapotkönyvtár maintenance/recommendation-observation-20261203-state.
Hiba esetén célzott rollback; régi mentés/utólagos Compose-szerkesztés megmarad.
Visszaállítás: ugyanez rollback --accept-maintenance-window. A telepítés utáni
szemantikai kapu az új GET-végpontot is ellenőrzi a PC aktuális mentett
ajánlásával, pending/hiány/részleges értéket is elfogadva. Az általános planner
kapcsolástiltó módját külön ellenőrzi. Utána külön readonly verify és éles UI-
átvétel szükséges. A tényleges lezárt PC-időszak visszamérése külön következik.
