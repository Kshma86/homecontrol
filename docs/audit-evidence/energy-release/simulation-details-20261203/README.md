# Szimulációs részletek – frontendkiadás, 2026-12-03

Új összevetés: az első lehetséges és a javasolt futás energiaigénye,
hálózati többletvételezése, elmaradó visszatáplálása és teljesítmény-
érzékenysége. Legfeljebb97 megvalósítható indulás részletei, az archív
ajánlás újratöltés után is olvasható. A becslés nem igazolt megtakarítás.

Csak a frontend image-mezője változik, nincs backend-, DB-, env-, timer-
vagy vezérlésmódosítás. 15 másik konténer, köztük a backend, pontos ID,
image, újraindulásszám és indulási idő szerint megőrzendő. A frontend-only
scope külön ellenőrzött: backendfrissítés nem használhatja ezt a kaput.
A frontendcsere nem igényli a változatlanul futó vezérlések leállítását.
A korábbi unknown pilot naplója és fizikai átvételi feltételei megmaradnak.

694 frontendteszt/build,39helperteszt és valódi HTTP/SQL/Chromium1440/390px
labor sikeres: profilmentés, szimuláció, összevetés, alternatívák,
ajánlásmentés/újratöltés; éles adatot és eszközt a labor nem érint.
Az image teljes Docker-configja és alaprétegei változatlanok,77dist-hash
külön ellenőrzött. A backend174forrása változatlan; a korábbi96+99teszt
örökölt bizonyíték, új backendfutást nem állítunk.
[Fejlesztési bizonyíték](../../energy-development/simulation-details-20261203/README.md).

## Telepítés

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/simulation-details-20261203/release.py deploy --accept-maintenance-window
```

A sudo innen jelszót igényel, ezért saját szerverterminál kell.
A telepítő friss teljes preflightot, védett-env/source/Utility/séma-ellenőrzést
és Compose/séma-mentést végez; a séma csak olvasott, nincs migráció.
Csak a frontendet hozza újra létre, a backend és adatgyűjtők nem állnak le.
Hiba esetén célzott rollback; saját új állapotkönyvtár
maintenance/simulation-details-20261203-state. Utólagos Compose-szerkesztést
megőriz. Visszaállítás: ugyanez rollback --accept-maintenance-window.
Telepítés után külön readonly verify és éles UI-átvétel szükséges.
