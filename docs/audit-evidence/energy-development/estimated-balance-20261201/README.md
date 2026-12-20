# Külön becsült megfigyelési mérleg

A felhasználó a Grott előtti 1–4 pont lezárásához explicit a „jelölt becsült mérleg most; a szigorú fizikai ellenőrzés maradjon meg” eredményt választotta. A [kiadási csomag](../../energy-release/estimated-balance-20261201/README.md) tartalmazza a kilenc forrás-/tesztpayloadot, a külön operátori konfigurációt, a teljes 867 fájlos source-manifestet, a két image-et és az ellenőrzési nyugtákat. Alap: a checksumolt `utility-clock-ui-20261201` 861 fájlja. A kiválasztott eredeti 785 munkatéri fájl változatlan.

A szigorú fizikai mérleg kódja nem változott. Külön observation-only API, egységes HC-megfigyelési idő, valódi intervallummetszet és legutóbbi folyamatos közös szakasz. A jelenlegi felhős PV unknown eredet/idő nem kap measured/physical minősítést. Az operátori opt-in nélkül disabled; nincs háztartásspecifikus azonosító a termékkódban. Napi és részleges eredmény, ismeretlen nulla/arány nem lesz kitalálva; rés, reset és adatminőségi váltás nem hidalható át.

317 célzott backendteszt a kiadási image moduljaival is, 575 frontendteszt és production build, 10 release-/rollback-/szemantikai helperteszt. Valós P1/Growatt adatok csak olvasó DB-próbája, 1440/390 px jelöltböngésző, nyolc backendforrás-/config- és 76 frontendfájl image-hash-e ellenőrzött. Az ismert AI-status 503 külön szerepel; nem célzott Utility-hiba.

Az izolált munkafa `/tmp/hc-energy-monitor-candidate-20261201`, a parancs-/tesztmunkatár `/tmp/hc-energy-monitor-work-20261201`. A mellékelt runner hálózat nélküli, rögzített image-eket és helyi npm-cache-t használ; a valódi DB-probe nem indít appot/workert, nem publikál MQTT-t, nem ment nyers mintákat/credentialt. A kiadási image-ek csak másolással épülnek a jelenlegi éles alapra. Új DB-migráció vagy DB-tárolás nincs.

Éles állapot: [execution csomag](../../energy-release/estimated-balance-20261201-execution/README.md). Az engedélyezett sudo-deploy jelszóigénynél megállt; nem történt alkalmazás-/Compose-/DB-/site-/Grott-módosítás. Teljes root preflight és éles átadás még nem igazolt. Az első három pont korábbi átvétele és a hosszabb időszakos megfigyelés kivételei megmaradnak.
