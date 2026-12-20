# EN-03 – eredményarchívum kezelőfelülete

2026-12-02, PROD-LOG-079. Izolált fejlesztési jelölt. A Utility tarifa-/költségpanelje már kezeli a mentést, előzményeket és visszaellenőrzést. Az éles alkalmazás, adatbázis, konfiguráció és konténerek változatlanok; új kiadási image még nincs.

## Működés

Az archívumeszközök csak az explicit szerveroldali capability támogatásakor jelennek meg. A korábbi költség-API mellett az előnézet továbbra is használható, archívumgomb nélkül. Az összecsukott panel változatlanul lusta: nincs capability/árlista-kérés megnyitás előtt.

Rögzített napi adatváltozatokból készült előnézet archiválható, külön megadott indokkal. A nyers P1-előnézethez a felület jelzi, hogy napiadat-bemenet kell; a mentésgomb letiltott. Hiányos napi eredmény is megőrizhető, eredeti hiányjelzésével; teljes összeg nem keletkezik hiányból. Érvényes napi fingerprint és számítási kérés nélkül nincs mentés. A kliens nem küld kész költséget vagy aktort.

A mentés stabil kérésazonosítót használ. Válaszvesztés után azonos előnézet/indok ugyanazzal az UUID-val próbálható újra; tartalmi változás új kérést jelent. Az ismert szerverhibák magyar üzenetet kapnak, a helyi indok megmarad sikertelen mentéskor. Egyidejű duplakattintást kérészár fog meg; unmountkor a kérés megszakad és késői válasz nem írhat másik szerződés felületére. Az archiválási indok a meglévő szerződésváltási eldobás-megerősítésben is részt vesz.

Az aktuális előnézet és a mentett eredmény külön szakasz. Az előnézet továbbra is „Nincs archiválva”; a külön megőrzött rekord mentési időt, indokot, közös szerveraktort, árverziót és eredeti számítási részleteket mutat. A mentett eredmény nem jár le a nyers preview60másodperces időkorlátjával. A „Mentett adathivatkozások” részben az eredmény-, dokumentum-, ár- és napiadat-referencia ellenőrizhető. A közös kezelő nem személy szerinti azonosítás.

Az előzmények explicit frissíthetők,20 rekordos lapokkal. Nincs automatikus legfrissebb eredményválasztás. Megnyitáskor a rekord szerződését, UUID-ját és a listából kapott dokumentumhivatkozását is ellenőrzi a kliens. A válaszban a tarifa-/időszak-/forrás-/napi pin, modell- és becslési jelölések, decimális pénzsztringek és mentési nyugta összeegyeztetése megtörténik; a dokumentum hashének tényleges tartalmi ellenőrzését a szerver végzi. Hibás nyugta nem kerül számításként a képernyőre. A lapozás nem ismétel rekordot, eltérő hash azonos UUID mellett hiba.

A visszaellenőrzés külön gomb, az archívum saját ár- és napi pinekkel számol újra. Egyezés és eltérés külön üzenet, egyik sem írja felül az eredeti mentést. Az aktuális árverzió-/forrásválasztás nem módosítja a megnyitott archívumot. Minden nézet megőrzi a receipt-alapú lefedettséget és a becslés/nem számla figyelmeztetést. Az archívum előzményeinek megtekintése nem dobja el az aktuális előnézetet.

## Ellenőrzés

**661 frontendteszt,0hiba/0kihagyás és sikeres Vite-build:**640 korábbi+21 új modell-/renderpróba. [Eredmény](checks-frontend-final/result.json), [napló](checks-frontend-final/tests-build.log). Teljes frontend242fájl,236 szülőhash és8 overlay;6 új fájl. A közös kéréskezelő változatlan működéssel külön modulba került, a hibaüzenetek az archívum kódjaival bővültek. Két sikeres build megőrzött, az utolsó a végleges payloadból készült.

**Valódi Chromium1440/390px és HTTP/PG16:** a teljes új buildelt felület és tényleges új API, meglévő DatabaseRuntime/korlátozott hc_app szerep, izolált SQL. Az aktuális app tarifa-hookjának AST-csomópontjait hajtja végre a labor, nem indít teljes termékworkereket. A költség-API/statikus build nem injektált; a többi GET csak olvasó proxyval a helyi élő API-hoz ment, más írás tiltott. A mentési válaszok elvesztése szándékosan injektált transzporthiba.

- Szintetikus bruttó75,00/nettó70,00 és korábbi tariff/CAS/P1/napiadat/previewlejárat regresszió sikeres.
- Hiányos napi eredmény a tényleges archiválásgombbal elmentve, megmaradó „Nincs adat” jelöléssel.
- Teljes napi70,00 mentése a tényleges UI-val; az első sikeres HTTP-válasz elvesztése után UI-retry ugyanazzal az UUID-val, összesen egy teljes és egy részleges rekord.
- 23 további szintetikus mentés az igazi API-n keresztül, utána a tényleges UI25 rekordot két lapon jelenít meg ismétlés nélkül. Az aktuális bruttó előnézet és annak lejárata mellett a mentett nettó eredmény változatlan.
- Teljes böngésző-újratöltés után szerződésbetöltés, archívumfrissítés/lapozás, a mentett eredmény megnyitása és visszaellenőrzése sikeres.
- Archiválási indok eldobásának megerősítése elvetés/elfogadás ágon, másik szerződés üres archívuma, JS-hiba és vízszintes túllógás nélküli működés sikeres.

[Jegyzőkönyv](browser-first/browser.json), [SQL/konténer-ellenőrzés](browser-first/result.json), [mobil mentett eredmény](browser-first/archive-390.png), [újratöltés után asztalon](browser-first/archive-restored-1440.png). A mobil és asztali eredményképek vizuálisan is ellenőrzöttek. A visszaellenőrzési eltérés megjelenítését modell- és renderpróba igazolja; a valódi immutable napiadatúton egyezés volt, nincs eltérésre hamisított API-válasz. Az ismert AI-status503/szándékos CAS409 és a route-ok lezárási háttérHTTP-je külön naplózott.

A **225 backendteszt bizonyítéka átvett**, ebben a körben nem futott újra változatlan backend mellett. Mind26 backend/DB/teszt payloadfájl bájtra változatlan. Az új böngészős próba ezekkel a tényleges modulokkal futott. Eredeti785 forrás,12 korábbi lezárt csomag, a teljes frontendjelölt és a szülő backend megőrzése ellenőrzött: [megőrzés](preservation.json). Négy éles alkalmazáskonténer a labor előtt/után egyezik; a labor eltávolítva. Nincs éles napgyűjtés, migráció vagy eszközparancs.

## Visszaállítás és ismétlés

```sh
python3 -B docs/audit-evidence/energy-development/tariff-archive-ui-20261202/restore_frontend.py --output /tmp/hc-tariff-archive-ui-new
python3 -B docs/audit-evidence/energy-development/tariff-archive-ui-20261202/check_frontend.py --source /tmp/hc-tariff-archive-ui-new --output /abs/path/to/new-checks
python3 -B docs/audit-evidence/energy-development/tariff-archive-ui-20261202/run_browser_lab.py --dist /abs/path/to/new-checks/dist --output /abs/path/to/new-browser-output
```

Új célkönyvtárak, a rögzített helyi image-ek és Docker-hozzáférés szükséges. A frontend runner offline, meglévő npm-cache-t használ; a böngészős runner helyi csak olvasó élő API-t is használ. A backend külön visszaállítható a restore.py segítségével. A34payload és a teljes bizonyíték SHA256SUMS alapján lezárt. A fixture előállítása közben keletkezett6 átmeneti Python-bytecode fájl a csomagoláskor eltávolítva; a tesztelt források változatlanok, [csomagolási jegyzőkönyv](packaging.json).

Következő: a teljes EN-03 kiadási image-ek előállítása az aktuális források megőrzésével, migráció/jogosultság/preflight/rollback és teljes startup/laborátvétel, majd az első éles napgyűjtési intervallum ellenőrzése. A konkrét díjak/szerződési időszak/bruttóváltási dátum még hiányzik. EN-03 teljes lezárása nincs, auth/Grott halasztott, fizikai site off.
