# Első P1-napi mentés: éles végrehajtás és külön átvétel

A felhasználó saját termináljában futtatott root apply sikeres:
`pinned_day_readback_passed`. A chatben megadott JSON normalizált másolata:
`user-apply.json`. A root-only állapotkönyvtár tartalmát az agent nem olvasta.

Külön, csak olvasó agentellenőrzés: `agent-verify.json`; futtatója `verify.py`.
A december1-i lezárt UTC-nap pontos hashéhez egyetlen sor tartozik, az éles
backend korlátozott `P1DayArtifacts` olvasója sikeresen visszaolvassa.
A friss nyersadatból számított dokumentum is egyezik az eredeti pinnel.
164 backendforrás, teljes tarifaséma/jogosultság és a deployolt Compose hash
ellenőrzött. Az előkészítéskori mind16konténer ID/image/indulás/restartszám
változatlan; az ideiglenes szerepkör nincs jelen.

8587sor,25szegmens,11191.742344s (~3óra6perc32másodperc) igazolt lefedettség:
a nap továbbra részleges. Teljes napi vagy éves pénzügyi eredmény nem készült.
Automatikus gyűjtés és eszközvezérlés kikapcsolt. Díjbeállítás nem történt;
az éves szaldóforduló augusztus28., a többi szerződéses adat későbbi feladat.
A külön ellenőrzés nem módosított éles adatot. A hosszabb megfigyelés nyitott.
