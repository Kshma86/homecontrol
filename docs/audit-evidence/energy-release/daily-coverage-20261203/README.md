# Napi P1-lefedettség kiadási csomag – 2026-12-03

Csak a backend/frontend image-mezője változik. Új, olvasó API és Energiatervező
panel: lezárt UTC-napok mentési állapota és ismert energia. Részleges naphoz
nincs teljes napi összeg, a hiány nem nulla. 7/14/31 nap és forrásválasztás.
A meglévő napi bizonyítékokat nem módosítja. A fizikai pilot külön marad.

A két image teljes Docker-configja és alaprétegei változatlanok. 174 backend-
forrás és 77 új dist-fájl SHA-ja rögzített. A jelenlegi két éles image a
visszaállási cél; 14 másik konténer és az ingest változatlansága követelmény.
Nincs DB-/env-migráció, új jogosultság, hosttimer- vagy eszközmódosítás.

96 backend-, 99 kritikus Utility-, 686 frontend- és 38 helperteszt sikeres.
Valódi HTTP/SQL asztali és mobil böngészőlabor sikeres, kizárólag GET, nulla
írás/eszközparancs/JS-hiba/oldalkilógás. A valódi két mentett P1-napot külön
readonly próba igazolja. Fejlesztési bizonyíték:
[README](../../energy-development/daily-coverage-20261203/README.md).

A helper a lezárt forecast-coverage-recovery-20261203 kiadási eljárását
örökli, megtartva a PostgreSQL törtmásodperc-javítását és a nyugalmi kaput.
Friss teljes root preflight, védett-env/source/Utility/séma-ellenőrzés,
Compose- és csak olvasó sémamentés után frissít. Hiba esetén célzott rollback;
a mentés és utólagos Compose-szerkesztések megőrzése változatlan.
Saját új állapotkönyvtár: maintenance/daily-coverage-20261203-state.
A telepítés utáni szemantikai átvétel a napi GET-végpontot is ellenőrzi;
nem követeli meg, hogy a valódi napok teljesek legyenek.

## Telepítés

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/daily-coverage-20261203/release.py deploy --accept-maintenance-window
```

A sudo innen jelszót kér, ezért saját szerverterminál szükséges; a jelszó
csak oda kerüljön. A teljes védett-env preflightot a deploy frissen végzi.
Kb. 1–2 perc backend/frontend megszakítás lehet. Aktív ciklusnál megáll;
a vezérlési kaput nem kerüli meg és nem kapcsol le automatikát. Kézi OFF-fal
már rendezett régi unknown867 pilotnál továbbra explicit HC manualOFF,
letiltott Play-időzítés és friss, nem retained, online OFF-visszajelzés kell.
Nem indít új kapcsolási próbát.

Csak ellenőrzés: ugyanez `preflight` argumentummal; `--structure-only` root
nélkül is csak olvas. Sikeres deploy után külön readonly `verify` szükséges.
Visszaállítás: ugyanez `rollback --accept-maintenance-window` argumentummal;
nincs DB-visszaírás vagy archivált napok törlése.
