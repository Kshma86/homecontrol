# Pilot-frissességjavítás – éles végrehajtás és külön átvétel

Felhasználói root deploy sikeres: teljes védett-env preflight, öt quiet0,
Compose/sémamentés, kizárólag backend image-csere. Nincs DB-módosítás vagy
site-aktiválás. A nyugta előtti/utáni séma ujjlenyomata azonos.
`operator-receipt.json`.

A független, csak olvasó verify is semantic_acceptance_passed. A pontos
a7991c8b… image, 173 runtime-forrás, readiness/workers, frontend index,
meglévő séma/jogok, Utility/P1/szaldó/fázis, 20 editorprofil, tarifa és
Energiatervező API rendben. Backend healthy, promótált Compose hash egyezik,
15 további konténer (köztük frontend) változatlan. `independent-verify.json`,
`runtime-acceptance.json`.

A konnektor OFF, Play kézi OFF rögzített, időzítés kikapcsolt. A régi session
unknown maradt az eredeti hibával; ez történeti állapot, nem az új image új
hibája. Nem indult új próba, és az ellenőrzés nem adott ki eszközparancsot.

A frissességi javítás 63+99 image-/30 helpertesztes és perces-kadenciás valódi
PG/HTTP/SQL laborbizonyítéka megmarad. Új, teljes fizikai ON → 15 perc → OFF →
kéziállapot-visszaállítás még szükséges. A helyi 17–23 órás ablak lezárult;
a következő lehetőség december 3-án 17:00-tól, 15 percnek az ablakba kell férnie.
A korábbi lámpa kb. 1 W teljesítménye nem fogyasztási kWh vagy igazolt megtakarítás.
