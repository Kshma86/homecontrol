# EN-03 – tarifaeditor és költségbecslési felület

2026-12-02, PROD-LOG-076. Izolált fejlesztési jelölt. A Utility fül új, összecsukható „Tarifák és költségbecslés” panelje a korábbi tarifa-API-t használja. Az éles alkalmazás nem változott, új kiadási image nem készült.

## Működés

A panel csak megnyitás után kér capability-adatot. Hiányzó API esetén ezt jelzi és újrapróbálható. A szerződés, elszámolási mód, pénznem, kerekítés, időszak és díjak explicit megadandók; nincs kitalált díj vagy szerződési dátum. Az üres díj ismeretlen, a beírt nulla ismert nulla. Szaldó/nettó időszak és külön import/export bruttó modell választható; a modell nem állít szolgáltatói számlamegfelelést.

Új árverzió mentése szerveroldali aktuális revízióhoz kötött, indokot és idempotens UUID-t használ. Ütközésnél a helyi értékek megmaradnak; eldobásuk előtt megerősítés kell. Elveszett mentési válasz után ugyanaz az UUID kerül újrapróbálásra. A lapozott előzmény nem helyettesíti az aktuális szerkesztési alapot. A számításhoz külön kiválasztott verzió és annak hash-e tartozik.

A mérési bemenet kizárólag szerveroldali: explicit P1-forrás, rövid nyers út vagy nettó időszakhoz rögzített napi adatváltozatok. A katalógus nem jelöl ki automatikusan legfrissebb változatot. Hiányzó nap hiány marad; nem lesz nulla vagy teljes költség. Hosszú bruttó út nem választható támogatottnak. A válasz szerződését, tarifa-/forrás-/időszak-azonosságát és napi hash-hivatkozásait a felület ellenőrzi.

A pénzösszegek pontos decimális sztringként jelennek meg. A lefedettség, részlegesség, receipt-alapú idő és nem számla jelölés látható. A modell kerekítése miatt a kijelzett kerekített részösszegek külön összeadása eltérhet. Szerkesztés vagy bemenetváltás törli az előző eredményt; mentetlen tarifával nincs preview. A nyers P1-előnézet 60 másodperc után újraszámítást kér; a rögzített napi hash-ek eredményét az idő múlása önmagában nem törli. A preview nincs archiválva.

## Ellenőrzés

- **640 frontendteszt, 0 hiba/0 kihagyás és sikeres Vite-build:** 616 korábbi és 24 új modell-/renderpróba. [Eredmény](checks-frontend/result.json), [napló](checks-frontend/tests-build.log).
- **Valódi Chromium 1440 és 390 px:** a teljes buildelt frontend, tényleges új HTTP API és PostgreSQL16 adatbázis. Szintetikus díjak és P1-számlálók mellett bruttó75,00/nettó70,00 referencia, verziómentés, CAS409 és helyi értékmegőrzés, reload elvetés/elfogadás, elveszett válasz utáni idempotens retry, hiányos napi eredmény, explicit napi hash, régi verzió újraszámítása és nyers preview lejárata sikeres. Mindkét szerződés pontosan3 SQL-sort/revíziót tartalmaz. Nincs JS-hiba vagy vízszintes túllógás. [Böngészős jegyzőkönyv](browser-final/browser.json), [SQL/konténer-ellenőrzés](browser-final/result.json), [mobil eredmény](browser-final/net-daily-390.png), [mobil szerkesztő](browser-final/editor-390.png).
- A korábbi **175 backend/API teszt bizonyítéka átvett**, ebben a körben nem futott újra. Mind17 backend/DB/teszt payload hash-e változatlan. Az új böngészős labor ezeket a tényleges modulokat és sémákat használta.
- Eredeti785 forrásfájl, kilenc korábbi lezárt bizonyítékcsomag és17 backendpayload változatlan: [megőrzés](preservation.json). A frontend visszaállítása231 szülőfájlt ellenőriz,7 overlay után236 fájlt hash alapján igazol.

A labor nem indít teljes termékworkereket. A többi API GET-kérése csak olvasó proxyval a helyi élő frontend mögötti API-hoz ment; az új költség-API és a statikus build nem injektált. A költségen kívüli írások tiltottak. Az ismert AI-status503 és a szándékos CAS409 külön rögzített. A route-ok lezárásakor keletkező, teszten kívüli háttérkérések esetleges404-e külön shutdown naplóban szerepel, nem a funkciópróba eredménye. A négy alkalmazáskonténer a labor előtt/után egyezik; minden ideiglenes konténer és hálózat eltávolítva.

Az első öt próbálkozás megőrzött történet: PostgreSQL ideiglenes initserver readiness verseny, Flask static endpoint névütközés, két azonos összeget találó tesztlocator és folyamatban lévő proxykérés tesztlezárási hibája. A javítások a laborharnessben történtek; a640tesztes termékpayload nem változott. A hatodik próba sikeres; a végleges futás csak a shutdown HTTP-naplózást különíti el.

## Visszaállítás és ismétlés

```sh
python3 -B docs/audit-evidence/energy-development/tariff-ui-20261202/restore_frontend.py --output /tmp/hc-tariff-ui-new
python3 -B docs/audit-evidence/energy-development/tariff-ui-20261202/check_frontend.py --help
python3 -B docs/audit-evidence/energy-development/tariff-ui-20261202/run_browser_lab.py --dist /abs/path/to/dist --output /abs/path/to/new-lab-output
```

A frontend runner offline, rögzített Node-image-et és meglévő npm-cache-t használ. A böngészős runner helyi Docker-image-eket, új kimeneti könyvtárat és helyi csak olvasó API-t igényel. A backend külön visszaállítható a mellékelt restore.py segítségével. A labor fixture authorizere kizárólag laborhoz tartozik; nem éles adapter.

Következő: bekötés az aktuális appba a meglévő kezelői határral; manifest/eredmény megőrzése és explicit ellenőrzött napgyűjtés/backfill; majd kiadási image-ek, migráció/preflight/rollback és átvétel. A tényleges díjak, szerződési időszak és bruttóra váltás dátuma továbbra is hiányzik. EN-03 teljes lezárása nincs, fizikai site off, auth és Grott halasztott.
