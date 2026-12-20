# P1 kiadás – éles állapot

2026-11-30. [PROD-LOG-027](../../../../HC_PRODUCT_READINESS_AUDIT.md#prod-log-027).

**A szűk P1-kiadás éles, kezdeti átvétele és külön ellenőrzése sikeres. A hosszabb megfigyelés még nyitott.**

A felhasználó a saját szervertermináljában lefuttatta az engedélyezett deploy-parancsot. A [root deploy-nyugta](root-deploy-success.json) szerint a friss teljes preflight és mind a négy nyugalmi kapu sikeres volt, elkészült a 12 976 872 byte-os P1-mentés, az átállítás és három új parent/sidecar érkezés igazolt: `ok=true`, `phase=initial_acceptance_passed`, `production_changed=true`. A backup hash-e megőrzött; a védett mentési fájlt az agent nem olvasta ki külön. A helper a mentés archive-listáját az átállás előtt ellenőrizte.

A [külön, csak olvasó utóellenőrzés](post-deploy-verification.json) igazolta a három új image-ID-t és a promoted Compose-hash-t; backend/ingest/frontend healthy, restart 0, OOM nincs. Az érintett alkalmazásfájlok hash-e és a frontend által kiszolgált új index egyezik. Backend ready/workers HTTP200. A 079 tábla és nézet létezik, parent és sidecar hc_app joga append-only maradt. Az első külön mintavétel 7 új, measured eredetjelölésű sidecart talált, a legújabb kora kb. 5,46 másodperc volt; ez a tárolt eredetjelölés igazolása, nem új publisher-hitelesítési vagy fizikai mérőátvétel.

A [három érintett olvasó egyszeri HTTP-próbája](post-deploy-reader-http.json) sikeres: energia-history 200 / 0,574 s, P1-fázis 200 / 0,438 s, szaldó 200 / 0,005 s. Ezek egyszeri válaszidők, nem terhelési SLA. Nem publikáltunk MQTT-fixtúrát és nem küldtünk eszközparancsot.

A [rövid utómegfigyelés](post-deploy-short-observation.json) 165,5 másodperces különbséggel 7-ről 24-re növekvő sidecarszámot és kb. 0,99 másodperces legújabb adatkort igazolt; mindhárom konténer változatlanul healthy/restart 0. A tárolt publisher-hitelesítés mind a 24 sornál unknown maradt. Ez kezdeti megfigyelés, a hosszabb átvételt nem zárja le.

Az aktuális állapot az itteni [release-status.json](release-status.json). A [kiadási csomag](../p1-provenance-20261130/README.md) mind a 98 lezárt fájlja változatlan; annak belső státusza/README-je, valamint a korábbi execution nyugták az előkészítés történeti állapotát őrzik. A sikeres teljes [root preflight](root-preflight-success.json), az [engedély és a korábbi sudo-korlát](deployment-authorization-and-access.json) megmaradt.

**Az élesítés parancsát és a 079 előtti állapotot elváró preflightot ne futtasd újra ezen a már éles kiadáson.** További átvétel a P1-felület jelzéseinek felhasználói ellenőrzése, adatfrissesség/health/hibák követése és a másnapi ellenőrzés. Nem jött létre automatikus ütemezés. Probléma esetén a csomag visszaállítási eljárása és a root-only tranzakcióállapot alapján kell továbblépni, vak retry nélkül.

A hatókör P1 eredetmegőrzés/readerek/UI és 079 migráció. A teljes közös PV-házmérleg, 080/081, akkumulátor és termékátvétel külön feladat; Growatt runtime utóellenőrzés december 1-jén, ma nem futott.
