# Rendszeres P1-napi gyűjtés: éles, csak olvasó felkészültségi ellenőrzés

A lezárt `p1-daily-20261202` csomag saját `install.py preflight` parancsa sikeres.
9szükséges backendmodul, tarifaséma/jogosultságok és a már éles december1-i
pontos seedpin egyeznek. A systemd-nevek és célok nem ütköznek korábbi egységgel.
A preflight előtt/után mind16konténer ID/image/indulás/restartszám és a Compose
hash változatlan (`application-unchanged.json`). A vizsgálat nem írt éles adatot.

`status.json`: a jelszó nélküli sudo nem érhető el. A telepítés/engedélyezés még
nem történt meg. A felhasználó saját termináljában futtatandó konkrét parancs:

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/p1-daily-20261202/install.py install --enable
```

A helper rootkapuja és a sudo jelszóigénye miatt szükséges a saját terminál.
A parancs engedélyezi a rendszeres host timer írását. Nincs alkalmazásleállítás,
Compose-változás, image-csere vagy fizikai vezérlés. A kezdeti bootstrap most a
már mentett napot újrahasználja; a következő nap lezárása után az órás timer folytat.
Külön ellenőrzés és első tényleges időzített futás megfigyelése még nyitott.
