# EN-04 – Korláttervezet szerkesztése és csak szimulációs ellenőrzése

2026-12-02, PROD-LOG-063. **Fejlesztési jelölt, nincs élesítve.**
A felhasználó kérésére a PROD-LOG-062 tárolóhoz elkészült a szerkesztési API,
a Power Wall profiljaiba beillesztett lenyitható szerkesztő és az egyetlen
összefüggő futás megvalósíthatóságát ellenőrző szimulátor.

## Működés

Az eszköz kártyáján a „Korláttervezet szerkesztése és szimuláció” nyitja meg
a betöltést. Minden tervezetmező szerkeszthető, az üres érték ismeretlen.
Másodperces időtartamok, W és ±W egységek, explicit ISO időzóna,
ismeretlen/igen/nem kapcsolási képességek. Mentéshez indok szükséges.
Látható a mentett verzió és a legutóbbi 20 verzió aktora, indoka, időpontja.
A teljes történet a tároló keyset-lapozási metódusával érhető el;
az új szerkesztési GET az első 20-at szolgáltatja.

A mentés meglévő revízióhoz kötött és idempotens. Verzióütközéskor a helyi
mezők megmaradnak; az újratöltés helyi módosítás esetén megerősítést kér.
Elveszett válasz esetén a változatlan kérés ugyanazzal a UUID-val próbálható
újra, és nem duplázza a DB-verziót. A kezelői aktor a szerver megbízható
engedélyező adapteréből származik, a kliens nem küldheti be.

Csak mentett, aktuális verzióra indítható ellenőrzés. A javaslat indítási
időpontból és futásidőből áll; a szerver frissen kéri a képességleltárt és
állapotot. Két kéréssel ellenőrzi a revíziót az értékelés előtt és után;
közbeni módosítás 409, nincs kiadott pozitív eredmény a régi revízióra.
Ez pillanatkép, nem zárolt végrehajtási engedély.

Az eredmény szerződése `hc.energy.consumer.simulation.v1`:

- `blocked`: konkrét ellentmondás vagy tiltás.
- `insufficient_data`: a szükséges körülmény ismeretlen; nincs pozitív döntés.
- `feasible`: a vizsgált egyetlen összefüggő futás időzítési és képességfeltételei
  teljesülnek a megadott pillanatképben. **Nem komfort-/biztonsági jóváhagyás.**

Az ellenőrzés összeveti a draft min/max be-/kikapcsolási idejét a domain
szigorúbb korlátaival; nézi az indítási/határidőt, szükséges futásidőt,
engedett indítást és leállítást. A csak mérő, nem támogatott adapter,
telepítési tiltás, bármely aktív domainautomatika, értelmezésre váró domain-
időablak, kézi override és már működő eszköz elutasított. Nem értelmezett
leltári kizárás, hiányzó/hibás adat vagy 30 másodpercnél régebbi állapot
nem válhat teljesíthetővé. A jövőbeli állapot tűrése legfeljebb 5 másodperc;
az utolsó állapotváltozás nem lehet a megfigyelés után.

A válasz tartalmazza a vizsgált draft SHA256-át, kontextus-SHA256-ot,
időpontot és effektív időkorlátokat. A kliens a revízióhoz/entitáshoz/digesthez
kötött választ ellenőrzi; ismeretlen indok vagy ellentmondó státusz hibás.
Mező- vagy javaslatmódosításkor és új kérés kezdetén törlődik az eredmény;
a képernyőn 30 másodperc után monotón idő szerint elévül. A browser page clock
gyorsításával ezt külön ellenőriztük.

## API és bekötési határ

- `GET /api/power-wall/consumer-profiles/<entity_id>/constraints`
- `POST /api/power-wall/consumer-profiles/<entity_id>/constraints`
- `POST /api/power-wall/consumer-profiles/<entity_id>/constraints/simulate`

Minden válasz `no-store`; legfeljebb 20 kB író kérés, szigorú mezőlista.
Nincs új routerregisztráció az éles alkalmazásban. A blueprint csak explicit
`constraint_workflow(store, context_provider, authorize, clock)` hívással
illeszthető be. Az `authorize(entity_id, action)` kötelező, megbízható
aktorazonosítót ad vagy tilt. Éles bekötéskor a meglévő kezelői határnak kell
ellátnia a hitelesítést, erőforrásjogot és böngészős írásnál CSRF-védelmet.
A `X-HC-Constraint-Editor` fejléc önmagában nem hitelesítés.
Új jogosultságrendszert ez a csomag nem vezet be.

A provider szerveroldali `profile` és `observation` adatot ad. Hiányzó
provider-adatnál a szimuláció adathiányos; a kérésből nem fogad el képességet,
aktorazonosítót vagy állapotot. A friss eszközállapot/override/domain provider
éles bekötése még hátravan; a labor adatbázisos, szintetikus állapotokat ad.

## Bizonyítékok

- **61 backend/domain/HTTP/PostgreSQL teszt**, 0 hiba/kihagyás, hash alapján
  visszaállított végleges payloadból: [eredmény](checks-backend-final/result.json).
  Ebben a korábbi 35 tárolóteszt és 26 új szimulációs/route-teszt szerepel.
- **614 frontendteszt**, 0 hiba/kihagyás; a korábbi 602 és 12 új szerződés/
  mezőkonverzió/elévülés teszt. Teljes Vite build sikeres:
  [eredmény](checks-frontend-final/result.json).
- **1440/390 px valódi Chromium**, valódi Flask/Gunicorn API és PostgreSQL,
  korlátozott SELECT/INSERT laborrole. A root termék helyett külön laborshell
  rendereli az ellenőrzött jelölt komponenseit. Négy szintetikus eszköz és
  fix 2026-12-02 10:00 UTC állapot; nincs statikus/API-válasz injektálva.
  [Végleges böngészőeredmény](browser-final/browser.json),
  [SQL és takarítás](browser-final/result.json),
  [mobil sötét szerkesztő](browser-final/editor-390.png),
  [asztali világos szerkesztő](browser-final/editor-light-1440.png).
- Mentés, revízió-2 után konkurens revízió-3, helyi érték megtartása,
  újratöltés, valóban commitolt revízió-4 elveszett HTTP-válasza és ugyanazon
  kérés újrapróbálása; a DB végül mindkét viewport eszközén pontosan 4 verziót
  tartalmaz. A csak mérőkön 1–1 tervezet és tiltott indítás. Nincs parancskérés,
  JS-hiba vagy vízszintes kilógás; sötét/világos képernyők ellenőrzöttek.
  Az elveszett válasz és a böngészőóra gyorsítása jelölt, szándékos hibapróba.
- A korábbi első böngészőindítás Crashpad/XDG hibán állt meg; a hiányzó
  írható XDG-könyvtárak javítva. A második kör funkcionálisan sikeres,
  de a laborshell hiányzó témakörnyezete gyenge kontrasztot adott.
  A végleges shell megfelelő dark/light témával és felületszínnel készül;
  a termék komponenseinek kódja ehhez nem változott. Előzmények megmaradtak.
- **785 eredeti forrás**, négy éles alkalmazáskonténer és öt korábbi lezárt
  csomag **263 fájlhash-e** változatlan: [megőrzés](preservation.json).
  Laborok és ideiglenes Docker-hálózatok eltávolítva.

## Reprodukció

Új `/tmp` célkönyvtárakat használj; a checks-könyvtárak lezárt bizonyítékok.
A rögzített image-ek és az offline npm-cache szükségesek.

```sh
python3 -B docs/audit-evidence/energy-development/consumer-workflow-20261202/restore.py --output /tmp/hc-workflow-payload-copy
python3 -B docs/audit-evidence/energy-development/consumer-workflow-20261202/run_checks.py --payload /tmp/hc-workflow-payload-copy --output /tmp/hc-workflow-backend-checks
python3 -B docs/audit-evidence/energy-development/consumer-workflow-20261202/restore_frontend.py --output /tmp/hc-workflow-frontend-copy
python3 -B docs/audit-evidence/energy-development/consumer-workflow-20261202/check_frontend.py --source /tmp/hc-workflow-frontend-copy --output /tmp/hc-workflow-frontend-checks
python3 -B docs/audit-evidence/energy-development/consumer-workflow-20261202/build_preview.py --source /tmp/hc-workflow-frontend-copy --output /tmp/hc-workflow-preview
python3 -B docs/audit-evidence/energy-development/consumer-workflow-20261202/run_browser_lab.py --preview /tmp/hc-workflow-preview --output /tmp/hc-workflow-browser-checks
```

A backend/test/SQL payload 12 fájlt tartalmaz a frontend overlay-vel együtt;
hash-eik a `payload-manifest.json` fájlban. A teljes frontend 231 fájl,
228-fájlos ellenőrzött szülőre épül, az öt új/módosított fájl hash-e és a teljes
jelölt a `frontend-manifest.json` fájlban. `restore_frontend.py` a korábbi
lezárt 223+7-fájlos forrásrekonstrukciót használja, majd ezt az overlay-t.
A `SHA256SUMS` a csomagot és a bizonyítékokat egyaránt lezárja.

## Hátralévő rész

Ez nem teljes optimalizáló: nincs futásfelosztás, folytatás, több fogyasztó
erőforrás-elosztása, tarifa/PV előrejelzés vagy megtakarítás-számítás.
Ismeretlen teljesítmény mellett időzítési forgatókönyv még ellenőrizhető;
energetikai következtetést abból nem ad. A szöveges komfort/safety mezők
nem helyettesítik a későbbi gépi korlátokat és domain-jóváhagyást.
Mindig false: Energy-engedély, parancsjog, fizikai mérleg és komfort/safety igazolás.

Következő az aktuális alkalmazáshoz illesztett kezelői/provider bekötés,
migráció- és kiadási csomag, friss preflight, rollback és éles API/UI-átvétel.
Nem történt éles DB-migráció, image-csere vagy fizikai site-aktiválás.
EN-04 jóváhagyott revízióhoz kötött tulajdonosi engedélye, gépi safety/komfort,
kézi override/lejárat kezelése és teljes szimuláció/optimalizálás nyitott.
Auth-fejlesztés félretett, Grott halasztott, fizikai site off.
