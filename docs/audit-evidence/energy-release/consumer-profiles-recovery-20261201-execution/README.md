# Fogyasztóprofilok és szaldókontextus-javítás – éles átvétel, 2026-12-02

Az első kiadás `daily_saldo_missing` hibánál visszaállt. A külön recovery-kiadást
a felhasználó a saját szervertermináljában sikeresen telepítette.
`deployment-user-receipt.json`: teljes preflight, védett env és korábbi rollback
igazolt; friss Compose-mentés, `semantic_acceptance_passed`.
A nyugta manifest-hashe és a mentés hash-e helyben egyeztetett,
a tényleges Compose a promótált manifest-hashnek megfelel.

A független, csak olvasó utóellenőrzés (`postcheck.json`) igazolja:

- backend `687df977…` és frontend `9c50d573…` healthy, restart0;
- 146 futó backend-forrás/config hash és a kiszolgált frontend index egyezik;
- 14 nem érintett szolgáltatás ID/image/restart/StartedAt állapota megmaradt;
- napi szaldó az ellenőrzéskor −1,620 kWh, éves szaldó elérhető;
- fázislefedettség 35959,581s, 3517 érvényes minta, a két P1-görbén 10–10
  ismert órás pont;
- 19 fogyasztóprofil: 2 csak mérő, 17 kapcsolójelölt, 0 Energy-jóváhagyott;
- mindhárom szigorú fizikai site állapot disabled.

A telepítő korábbi −1,631 kWh értéke és a későbbi −1,620 kWh eltérése normális:
az élő számlálómérleg új mintákkal frissült. Az éves és napi érték továbbra is
a saját idő-/részlegességi és becslési jelöléseivel értendő, nem szolgáltatói számla.

**Valódi éles Chromium 1440/390 px** (`browser-live/runtime-browser.json`):
nincs statikus vagy API-injektálás, proxyzás sincs. A megnyitáskor betöltődő
19 profil, 2/17 típusszűrés, kazánkeresés, kézi frissítés és kilógásmentesség
sikeres. A kazánmérő profiljában nincs kapcsológomb. JavaScript-hiba nincs.
Minden író kérés és külső cím blokkolt; a meglévő automatikus page-usage esemény
nem ment ki. A független, korábban ismert AI-status503 külön rögzített.
Képek a `browser-live/` könyvtárban.

Az eredeti 785 forrásfájl hash-e változatlan. Az élesítést a felhasználó végezte;
az itteni utóellenőrzések nem módosították a production állapotot. Nincs új
DB-migráció, ingest/poller csere vagy fizikai site-aktiválás.

**A szűk kiadás kezdeti API/UI-átvétele sikeres.** Hosszabb üzemi megfigyelés,
teljes nap-/elszámolási és fizikai átvétel továbbra nyitott. Az EN-04 teljes
jóváhagyott/verziózott korlát- és szimulációs funkciója nincs kész.
Auth félretett, Grott halasztott. Az első hibás nyugta és az újrapróbálás előtti
szerkezeti/megőrzési feljegyzések történeti bizonyítékként megmaradtak.

A csomag lezárt bizonyíték. Újabb megfigyelés új könyvtárba kerüljön;
a postcheck és böngészős kimeneteket itt nem szabad felülírni.
