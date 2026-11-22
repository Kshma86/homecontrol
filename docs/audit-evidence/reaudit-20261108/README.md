# HC újraaudit bizonyítékok – 2026-11-08

A `HC_REFACTOR_REAUDIT_20261108.md` melléklete. Csak új auditkimenetek; alkalmazásjavítás és telepítés nem történt.

- `regression/`: a 2026-11-04-i 1327 sikeres tesztvégrehajtás, teljes naplók, source-hashek; a standard profil csak a tesztmásolat deployment policy-ját teszi opcionálissá, a deployed profil külön ellenőrzi a kötelező változatot.
- `ingest-integration/`: további 15 valódi PostgreSQL/MQTT teszt, szintetikus adatok; csak a saját teszt-DB állt le és indult újra.
- `release-tests-final/`: a lezárt r23 forrás 143 kiadási tesztje. A fixture az r22 előállapotot és a nyilvános r23 csomagot tartalmazta. Nincs Docker socket vagy hostszolgáltatás a tesztben. A `container_update` JSON-zárósora hiányzott, a 26/OK eredmény a unittest naplóból származik.
- `secret-restore-probe.json`: három új, szintetikus összehasonlító reprodukció, nem három új unit-teszt. Az age mock csak a shell kibontási útvonalát vizsgálja, nem titkosítást.
- `database-live.json`, `health-probe.json`, `sealed-runtime-check.json`: a folytatás napi olvasási kontrollok. A korábbi DB-pillanatkép külön megmaradt.
- `summary.json`: összesítés. 1485 tesztvégrehajtás, nem 1485 különböző teszt: a két policyprofil 19 azonos tesztmetódust futtat eltérő környezetben.

Az első két kiadási tesztpróba hiányzó fixture-útvonalak, hiányzó előállapot-marker és a tmpfs xattr-korlátja miatt nem volt elfogadási bizonyíték. A harness pótlása után, változatlan alkalmazás-/tesztforrással minden kiadási teszt sikeres. Ezeket nem számoltuk újra hozzá az összesítéshez.

A mellékelt próbascriptek az audit futtatásának dokumentumai, nem HC-telepítők. Az ideiglenes futtatók hardcoded `/tmp/hc_reaudit_20261104` útja a történeti futás könyvtára. Az éles újrafuttatás helyett új, izolált munkakönyvtár és a script felülvizsgálata szükséges.
