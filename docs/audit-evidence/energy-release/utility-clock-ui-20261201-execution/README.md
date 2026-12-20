# Utility frontend-korrekció – éles, 2026-12-01

**A napi P1-kártya és a szaldó óraeltérési jelzése éles.** A szerver saját termináljából kapott [root deploy nyugta](root-deploy-success.json) teljes preflightot és `semantic_acceptance_passed` eredményt igazol. A manifest hash-e egyezik a lezárt kiadással (`fdde71b4600717d86b6d07cc0e4bcfa7f77c28b6b50d5538b57859b46400b7ab`). A nyugta operátortól kapott bizonyíték; a Compose-only mentés tartalmát az agent nem olvasta.

A külön [csak olvasó utóellenőrzés](post-deploy-verification.json) igazolta az új frontend image-et, a kiszolgált indexet és mind a 76 dist-fájl hash-ét. A promoted Compose hash-e egyezik. Backend és ingest konténer-ID/image változatlan, mindhárom szolgáltatás healthy/restart0; a négy backendforrás és a readiness végpontok ellenőrzöttek. A [verifier](verify_deployment.py) nem telepít és nem indít alkalmazást.

A rövid megfigyelésben a napi szaldó −1,321 → −1,311 kWh, az éves közelítő szaldó +408,058 → +408,068 kWh, az érvényes fázisminták száma 3668 → 3669, mindkét P1-irányban 11 ismert órabucket. Az élő P1 fogadási idő előrelépett. A helyesen olvasott napi diagnosztika 3703 → 3704 fogadási idő alapján becsült mintát mutat; a mért legnagyobb pozitív óraeltérés 27,852106 s. Az óraeltérés nem szűnt meg.

A „Mai P1-szaldó” kártya saját megfigyelt időszakkal és becsült/részleges jelöléssel jeleníti meg a működő P1-szaldót. A fizikai házfogyasztás továbbra sem számítható igazolt közös PV/P1-időlefedettség és konfiguráció nélkül; site off. Nincs DB-migráció, site-aktiválás vagy hostóra-állítás. A 567 frontendteszt és build a [lezárt kiadási csomagban](../utility-clock-ui-20261201/README.md) található.

A szerveroldali átvétel sikeres. A későbbi [üzemeltetési körben](../energy-operations-20261201/README.md) az asztali/mobil böngészős átvétel és az óraszinkron javítása sikeres; a teljes napváltási üzemi megfigyelés még nyitott. A Utility oldal frissítése szükséges lehet (Ctrl+F5). A korábbi várakozó állapot és seal a `pre-deployment-success-*` fájlokban megmaradt. A deploy parancsot nem kell újra futtatni.
