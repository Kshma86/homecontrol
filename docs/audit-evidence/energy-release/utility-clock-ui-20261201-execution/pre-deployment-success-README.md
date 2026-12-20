# Szaldófigyelmeztetés – végrehajtási állapot, 2026-12-01

A számítási javítás már éles, a szaldó/fázis/P1-görbék helyreálltak. A napi grafikon hálózati kártyája a már működő P1-szaldót kapja saját megfigyelt időszakkal és becsült/részleges jelzéssel. Emellett az óraeltérésre figyelmeztető szaldószöveg API-mezőelérése és a diagnosztikai mező is javul. Két frontendkomponens és két teszt változott; 567 frontendteszt/build, változatlan backend és 76 image-fájl ellenőrzött.

Az agent indítási kísérlete sudo-jelszóigénnyel megállt; a helper nem indult, a kiegészítő UI-váltás még nem éles. Ez sudo-hitelesítési akadály, nem automatikus engedélyezési felülvizsgálati elutasítás. A szerver saját termináljában futtatandó:

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/utility-clock-ui-20261201/release.py deploy --accept-maintenance-window
```

A friss root ellenőrzés/nyugalmi kapu/Compose-mentés után csak a frontend image-mezője változik, a helper a backend konténerazonosságát is követeli. Az ingest és DB változatlan. Hiba esetén a már működő számítási verzió frontendjét állítja vissza. Végül a JSON-kimenetet kell ellenőrizni; a jelszó csak a saját terminálba kerülhet. Részletek a [kiadási csomagban](../utility-clock-ui-20261201/README.md).
