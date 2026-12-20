# Szimulációs UI a HC játszótérhez

A `jobs.py` tartós, egyszerre egy gyakorlatot befogadó koordinátor; a `http_ui.py` a szűk
HTTP-útvonalakat és same-origin/token kaput adja. Az `index.html`, `style.css`, `app.js`
önálló, magyar, reszponzív felület külső függőség nélkül.

A [jelenlegi céloldali csomag](../../../maintenance/installation-target-playground-day-159-20261216/README.md)
a readonly HC-gatewayhez, a standard és történeti Python/MQTT-motorokhoz,
valamint a teljes napi összehasonlításhoz kapcsolja. Az itt lévő futási állományok
és négy teszt hash-azonos példánya az aktuális csomag `ui-rc3` könyvtárának része;
a dokumentáció az új lezárást is leírja. A korábbi UI-csomagok változatlanok.
Nincs production frontend-build, DB-migráció vagy valós eszközadapter.

A belépési út `/playground/`, az új indító végpont `POST /playground/api/run`.
Pontos kérésformák: `standard`/`faults`/`refreshed`/`daily` + request ID, vagy `history`/`window`/`coupled` + request ID +
egész epoch `start`/`end`. Utóbbi a rögzített visszaállított adatsor időhatárain belüli,
legfeljebb hatórás ablak. Nincs tetszőleges host/topic/command/SQL/állományútvonal.
A kliens sessionStorage-ban csak a még nem igazolt kérés teljes paramétereit őrzi, token/mérés nélkül;
frissítés vagy bizonytalan válasz nem indít automatikus új munkát.
A megjelenített kártyák az utolsó ellenőrzött gyakorlat végállapotát mutatják.
A történeti grafikon és táblázat az eredeti minták idejét és teljesítményét, valamint az alap
és a 25%-kal magasabb küszöbű HC-komponens virtuális reléállapotait mutatja. A kiválasztás
budapesti idő szerint történik, a böngésző időzónájától függetlenül; az óraátállítás hiányzó
és kétértelmű időpontjait elutasítja. A történeti részértékeket a célgép API-ja a saját
SSH-n elért böngészőnek adja; a HC-ra csak ellenőrzési metaadat került.

Helyi teszt (valós ideiglenes loopback HTTP és fájlrendszer, végrehajtó-fixture):

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/playground/ui/test_ui.py
```

A [window mód](../window/README.md) külön kontakt-katalógust és eredményrészt használ,
két virtuális klímával. Eredeti ablak-események, mentett/azonnali késleltetésű kapcsolási
görbék, bekapcsolt idő és kontaktadat-lefedettség jelenik meg; modellenergia nincs.
Módváltáskor az indítás a kiválasztott katalógus betöltéséig tiltott. A kártyák és az eredmény
mindig az utolsó befejezett futásról szólnak, akkor is, ha már másik módot választottál.
A [coupled mód](../coupled/README.md) a tényleges elszívó- és elsődlegesablak-kötést,
közös időszakot és a két HC-komponens kapcsolatát ellenőrzi. Teljesítmény, ablak, virtuális
elszívó és két klíma egy grafikonon; minden eredeti bemenet és virtuális parancs közös
idővonalban. Az ACK és az actual_state ténylegesen megfigyelt MQTT-adat, ellenőrzött naplóból.
A parancs nélküli kivétel/tiltás is rekonstruált HC-policy státuszként jelenik meg.
A tartós admission JSON-határa512KiB, hogy a legfeljebb120 eredeti eseményhez és240 döntéshez
tartozó ellenőrzött végrehajtási sor is elférjen; a HTTP indítókérés korlátja továbbra256B.

A 25 HTTP/FS/reset/admission teszt, két valódi asztali/mobil összekapcsolt UI→MQTT-próba, mindhárom korábbi
gyakorlat regressziója és a teljes stop/start bizonyítéka a fenti csomagban van.
A normál HC író végpontjai továbbra tiltottak.


Az összetett `faults` mód valódi helyi MQTT-kapcsolatbontást és elveszett ACK-t kombinál.
A megismételt, azonos kérés a működő modellben nem kapcsol másodszor. Egy külön futást
alkalmazás után, válasz előtt ténylegesen leállítunk; ez `interrupted`, nem `complete`.
A modell csak a futó folyamatban létezik, ezért a megszakított futást nem indítjuk újra;
új gyakorlat új azonosítóval és új, kezdetben kikapcsolt modellekkel indul.

Az **Új gyakorlat · alaphelyzet** gomb a `POST /playground/api/reset` végpontot hívja,
pontosan `action: reset` + request ID adatokkal, az indítással azonos Host/Origin/token/keret
ellenőrzéssel. Futó gyakorlat vagy foglalt közös vezérlőzár mellett elutasít.
A munkamenet atomikusan vált; a régi admissionök, bemenetek, eredmények és hash-láncok
érintetlenek. Az ismételt reset idempotens, egy régi reset ismétlése nem léptet vissza
újabb munkamenetet. A szimulációs nézet ürül; az eredeti visszaállított HC-adatbázist nem törli.
A böngésző a reset bizonytalan válaszához is ugyanazt az azonosítót tartja meg.
A tárolási korlát 128 admission és 32 reset; a reset nem kerüli meg ezeket a korlátokat.
A december 15-i mentésből a szimulációs adatfrissítés és UI-visszajátszás már ellenőrzött.
A teljes gépújraindításos átvétel is sikeres: a boot-ID megváltozott, a standard/friss/hiba
gyakorlat és reset lefutott, mind55 napló megőrzött és újraellenőrzött.


A **Friss mentés · összehangolt próba** (`refreshed`) a 2026.12.15.02:15-ös mentésből
külön, leállított shadow-adatbázison ellenőrzött és hash-hez kötött mintaszakaszt használja.
Ez előkészített, fix időszak; nem fogad start/end, archívum- vagy útvonalparamétert.
Minden új indítás új futást és új modelleket kap; azonos request ID nem indít másodszor.
Az eredeti mérési időket megőrzi, ezért a mentés dátuma és a grafikon időszaka eltérhet.
A felület külön kiírja a mentésváltozatot és az eredeti mintaszakaszt. Az új eredmények
ugyanazon közös HC döntés/MQTT-ACK/állapot-idővonalat mutatják, új adatprovenienciával.

A többi történeti mód továbbra a megőrzött december14-i visszaállításból dolgozik;
a kiválasztásukkal azok az adatok is gyakorolhatók. A normál HC-alkalmazás adatbázisa,
image-e és titkai nem lettek új kiadásra váltva: ez ellenőrzött szimulációs adatverzió.
Az újracsatlakozás, reset és újraindítás a friss eredményeket is teljes naplóból ellenőrzi.


## Napi bővítés – 2026-12-16

A [külön napi csomag](../../../maintenance/installation-target-playground-day-159-20261216/README.md)
a `/playground/day/` oldalon teljes napi, mind13 eredeti nyílászárót és a kötött
elszívót használó összehasonlítást ad.303 bemenet, három szabályváltozat, hat virtuális
végrehajtó. A hat korábbi mód megmarad. A főoldali hivatkozás nyitja az új nézetet;
minden gombnyomás külön napló, azonos nonce csak azonos kérésre ismételhető.
A napi eredmény is a meglévő reset munkamenetéhez tartozik, másik lapon végzett
resetkor eltűnik. Reload nem indít munkát, a naplók mind megmaradnak.
Aktuális kezelő: `playground-day-20261216/ui-rc3/manage_ui.py`.
A napi motor és verifier `package-rc3`, a fix mentéses input az előkészített
SHA-hoz kötött. Startupkor minden naplót ellenőrzünk; azonos napi bemenet döntéseit
két bejegyzésre korlátozott, inputbyte-kulcsú cache osztja meg. A parancsazonosítók
és az összes MQTT-állapot/ACK/egyszeri alkalmazás továbbra futásonként ellenőrzött.
A natív indulás legfeljebb180s-ig vár a kész állapotra. Nincs automatikus replay.
A [tartalékgép eljárása](../../../maintenance/installation-target-playground-day-159-20261216/STANDBY_RUNBOOK.md)
a gyakorlati használat és a későbbi fizikai átállás határait is rögzíti.
