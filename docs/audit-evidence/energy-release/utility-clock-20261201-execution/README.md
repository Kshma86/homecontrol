# Utility számítási javítás – éles, 2026-12-01

**A számítási javítás éles, külön élő ellenőrzéssel igazolt.** A szerverről bemásolt [root deploy nyugta](root-deploy-success.json) `semantic_acceptance_passed`, napi -1,567 kWh, éves szaldó elérhető, 36 232,163 s/3546 minta fázislefedettség, mindkét P1-irányban órás adat. A manifest pontosan egyezik a lezárt csomaggal; a root futtatás felhasználótól kapott bizonyíték.

Az agent saját [csak olvasó utóellenőrzése](post-deploy-verification.json) igazolta a két új image-et, healthy/restart0 állapotot, változatlan ingest konténer-ID/image-et, négy backendforráshash-t, Compose-hash-t és a kiszolgált frontend-indexet. A rövid megfigyelésben napi -1,536 kWh, éves +407,843 kWh (közelítő jelöléssel), 36 392→36 402 s fázislefedettség és 3562→3563 érvényes minta, mindkét irányban 11 ismert órabucket. A P1 élő fogadási idő előrelépett. A ritkított energiaszámlálók mentési idejének nem kell minden 12 s ablakban változnia; a kezdeti túl szigorú liveness-ellenőrzés helyett ezt az élő adatfolyam és a fázisstatisztika igazolja.

A site továbbra is kikapcsolt, a közös fizikai házmérleg nem kap kitalált értéket. Nincs DB-migráció vagy hostóra-állítás; az NTP akkor még nem jelzett szinkronizált állapotot. A későbbi [üzemeltetési körben](../energy-operations-20261201/README.md) az óraszinkron helyreállt és az asztali/mobil UI-átvétel sikeres lett; hosszabb napváltási megfigyelés még nyitott.

## UI-korrekció – később sikeresen élesítve

A szaldó óraeltérési jelzése és a korábbi root helper diagnosztikai számlálója lapos quality-mezőt keresett, a valódi API a `data_quality.daily_samples` alatt adja. Emiatt a root nyugta `clock_estimated_samples=0` mezője nem bizonyította az óraeltérés megszűnését. A helyes mező 3598 körüli becsült mintát mutatott. A szaldó számértékei ettől függetlenül helyesek, az éves közelítő jelölés látható; az óraeltérési külön figyelmeztetést és a napi P1-kártyát a későbbi [frontend-korrekció](../utility-clock-ui-20261201-execution/README.md) élesítése javította. A külön élő átvétel a backend és az ingest változatlan konténerazonosságát is igazolta. A hozzá tartozó tesztet is a tényleges API-adatszerkezetre javítottuk.

A lezárt eredeti fejlesztési/kiadási csomagok és előzetes státuszuk változatlanok. A korábbi execution állapot `pre-deployment-success-*` fájlokban megmaradt. Az eredeti első deploy parancs nem ismételhető ezen az új alapállapoton; az UI-korrekció is külön nyugtával és élő ellenőrzéssel lezárult; egyik korábbi deploy parancs sem ismétlendő.
