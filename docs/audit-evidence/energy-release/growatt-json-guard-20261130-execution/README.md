# Growatt kis kiadás – végrehajtás és kezdeti átvétel

2026-11-30, Europe/Budapest. [PROD-LOG-020](../../../../HC_PRODUCT_READINESS_AUDIT.md#prod-log-020).

**Élesítve 14:36-kor, kezdeti átvétel sikeres 14:38-kor.** A felhasználó a saját sudo-termináljából indította az engedélyezett egykonténeres cserét. Az agent a szerveren létrejött, titokmentes nyugtát olvasta, majd függetlenül megfigyelte az új image-et, forráshash-t, health/ready állapotot, a ciklusnaplót és a meglévő API-t.

- [Engedély és végrehajtási határ](authorization.json).
- [Root helper kiadási nyugta](deployment-receipt.json): friss teljes preflight, régi/új konténer, tartós Compose-hash, más konténerek változatlanok.
- [Kezdeti átvétel](initial-acceptance.json): három 60 s-os ciklus 26/27 metrikával, hiba nélkül; a harmadik ciklust követő tárolási idő megjelent az API-n, restart 0.
- [Első megfigyelés](observation-01.json): két ciklus, még nincs kezdeti átvétel.
- [Három ciklus és API-frissülés](observation-02.json): kezdeti átvétel sikeres.
- [Megfigyelő forrása](observe.py): kizárólag olvasó Docker és HTTP, szűrt időpontok/darabszámok; nincs mérési érték vagy credential a nyugtában.
- [Kiadási csomag, helper és rollback](../growatt-json-guard-20261130/README.md).

A `state_timestamps`/`measurement_timestamps` a már meglévő HC tárolási időket rögzíti. Nem igazolnak inverteroldali fizikai mérési időt. A kezdeti API-pillanatkép már az új poller indulása után készült, nem a kiadás előtti baseline. A root-only Compose-mentés a `maintenance/growatt-json-guard-20261130-state` könyvtárban marad; tartalmát nem másoltuk a nyilvános bizonyítékcsomagba. A mentés eredeti hash-ét a root helper a csere előtt ellenőrizte.

**A másnapi üzemi ellenőrzés elkészült 2026-12-01-jén:** [külön megfigyelési eredmény](../energy-operations-20261201/growatt-runtime.json), 1215 ciklus kb. 20 óra 14 perc falióra szerinti ablakban, fetch-hiba/üres ciklus/traceback/restart nélkül. Mindkét logstreamet vizsgáltuk, a HA AC-értékek előreléptek. Ez nem 24 órás stabilitás, helyi/offline vagy fizikai PV-idő átvétele; az időközben helyreállított hostóra miatt a legnagyobb falióra szerinti ciklusköz 82,825 s. [Aktuális négy pontos állapot](../energy-operations-20261201/README.md). Nem indult külön ütemezett feladat vagy új Growatt-kiadás.
