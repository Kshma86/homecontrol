# Utility – kézi mérőállások

**Böngészőlap-visszatérési P1-javítás előkészítve, 2026-11-16:** a
[tesztelt frontendkiadás](../maintenance/utility-p1-tab-resume-20261116/README.md)
megszakítja a háttérbe tett lap függő P1-kérését, visszatéréskor azonnal
újat indít a megtartott kurzorral. A régi kérés késői válasza/hibája nem
írhatja felül az új adatot vagy időzítőt. A hiba régi kódon reprodukált,
a kimaradt pontok új kóddal azonnal betöltődnek. A puffer és DB minden
vizsgált MQTT-mintát megkapott; a külön 56 s-os beérkezési szünet az adatút
korábbi részén történt. A szaldókiadás már éles; az új javításhoz helyi sudo
kell. Csak frontendcsere, a backend RAM-puffere és a teljes mentés megmarad.

**Napi és éves szaldó előkészítve, 2026-11-16:** a
[tesztelt backend/frontend kiadás](../maintenance/utility-electricity-saldo-20261116/README.md)
az adatbázisban rögzített augusztus 28-i fordulót használja a visszatáplálás
mínusz vételezés egyenlegéhez. A fordulónapi kézi leolvasás hiányában a
2026-08-05 / 2026-09-28 közti nyitó becsült, jól látható jelöléssel.
A mai P1-adatgyűjtés 12:28-kor indult, ezért a mai kijelzés csak a mért részt
mutatja. Két közös HC-csempe, alapregiszterek, 30 másodperces és kézi frissítés.
A fázisstatisztikás kiadás már éles. A szaldó telepítéséhez helyi sudo kell;
leolvasás, mentési szabály és ingest nem változik.

**Fázisterhelési statisztika előkészítve, 2026-11-16:** a
[tesztelt backend/frontend kiadás](../maintenance/utility-p1-phase-stats-20261116/README.md)
az élő grafikon alá új összesítést ad: L1/L2/L3 idővel súlyozott áramalapú
terhelési arány, átlag- és csúcsáram, valamint a felhasználó által megerősített
3×16 A kapacitás átlagos/csúcskihasználtsága. Mai nap vagy gördülő 24 óra,
közös mérési lefedettséggel és 30 másodperces frissítéssel. A mérőáram a
hálózati áramlást jellemzi irány nélkül, nem a ház fázisonkénti fogyasztási kWh-ját.
A csak pipás élőgrafikon már éles. Az új kiadás telepítéséhez helyi sudo kell;
a teljes P1-mentés változatlan.

**Élő P1-grafikon egyszerűsítése előkészítve, 2026-11-16:** a
[tesztelt frontendkiadás](../maintenance/utility-p1-checkboxes-20261116/README.md)
kiveszi a Megjelenítés választót: mind a nyolc görbe mindig elérhető saját
pipával, a látható görbék határozzák meg a kW/A-skálákat és a részleteket.
A rejtett görbék előzményei tovább gyűlnek. A napi/gördülő órás energia-
nézet már éles, annak időszakválasztója megmarad. Az új egyszerűsítés
telepítéséhez helyi sudo kell; a teljes P1-mentés változatlan.

**Napi / gördülő energia-nézet előkészítve, 2026-11-16:** a
[tesztelt backend/frontend kiadás](../maintenance/utility-energy-window-20261116/README.md)
a „Fogyasztás és termelés” grafikonhoz időszakválasztót ad: a meglévő gördülő
24 óra vagy Budapest szerinti mai nap 0–24 óráig. A jövőbeli órák üresek,
a részóra és 30 másodperces frissítés megmarad. Az összesítés és minden görbe
a kiválasztott időszakhoz igazodik. A P1 RAM-előzményes kiadás már éles;
az időszakválasztó telepítéséhez még helyi sudo kell. A teljes mentés változatlan.

**Szerveroldali P1 RAM-előzmények előkészítve, 2026-11-16:** a
[tesztelt backend/frontend kiadás](../maintenance/utility-p1-ram-history-20261116/README.md)
az MQTT-fogadáskor közös 15 perces, legfeljebb 2048 pontos puffert gyűjt.
Tabváltás, háttérbe tett lap vagy teljes újratöltés után a grafikon visszatölti
az ablakot, majd sorszámmal csak az új pontokat kéri. Ez felülírja a korábbi,
csak a böngésző megnyitásától gyűlő előzmény leírását. A puffer backend-
újraindításkor ürül; a teljes adatbázisos mentés változatlan.
A módválasztós frontend már éles; a RAM-puffer telepítéséhez még helyi sudo kell.

**Élőgrafikon-módok előkészítve, 2026-11-16:** a
[frontendkiadás](../maintenance/utility-p1-display-modes-20261116/README.md)
Áram / Teljesítmény / Mindkettő választót ad az élő P1-grafikonhoz.
Az adott módnak megfelelő értékek, skálák és egyedi kapcsolók látszanak;
a módváltás megőrzi a kapcsolóállapotokat és az összegyűlt előzményeket.
A rejtett csoport is tovább gyűlik. Az áramgörbés kiadás már éles,
a módválasztó telepítéséhez még helyi sudo kell. A teljes P1-mentés
változatlan.

**L1/L2/L3 áramgörbék előkészítve, 2026-11-16:** a
[frontendkiadás](../maintenance/utility-p1-phase-current-20261116/README.md)
a mérő `current_phase_l1..3` adatait is felteszi az élő grafikonra.
A három pontozott, külön kapcsolható áramgörbe önálló jobb oldali A-skálát
kap; a bal oldali kW-skála független marad. Az áramkijelzés nem függ a
feszültség/PF elérhetőségétől. A korábbi becsült fáziskW-kiadás már éles;
az áramgörbék telepítéséhez még helyi sudo kell. A gyűjtés és a teljes
P1-mentés változatlan.

**Becsült L1/L2/L3 kW-görbék előkészítve, 2026-11-16:** a
[frontendkiadás](../maintenance/utility-p1-phase-power-20261116/README.md)
az élő grafikonra három külön kapcsolható fázisgörbét tesz.
A külön fáziskW-mezők eddig végig nullát adtak, ezért a görbék egyértelműen
jelölt `U × I × abs(PF)` becslések a mérő saját fázisadataiból.
Az energiaáramlás irányát nem állapítják meg; az egész amperes mérőáram
miatt összegük eltérhet a mért összteljesítménytől. Hiányzó adat nem lesz
nulla. Az alap élőgrafikon már éles; az új fázisgörbékhez még helyi sudo kell.
Az adatbázis és a teljes P1-mentés változatlan.

**Élő P1-grafikon előkészítve, 2026-11-16:** a
[frontendkiadás](../maintenance/utility-p1-live-20261116/README.md)
10 másodperces közös P1-lekérésből gördülő 15 perces kW-grafikont ad,
a pillanatnyi hálózati vételezés és visszatáplálás két vonalával.
Az oldal megnyitásától gyűlik, újratöltéskor újra indul; csak új MQTT-fogadási
időből lesz pont. Hibás/hiányzó/retained adat nem válik nullává,
kimaradásnál megszakad a görbe. Az előző összecsukott gázpaneles kiadás már
éles; az élőgrafikonhoz még helyi sudo kell. A teljes P1-mentés változatlan.

**Gázpanel és grafikonok átrendezése előkészítve, 2026-11-16:** a
[tesztelt frontendkiadás](../maintenance/utility-gas-layout-20261116/README.md)
alapból összecsukja a közös gázóra-rögzítés/előzmények panelt.
A gázfogyasztási grafikon közvetlenül a nagy villamosenergia-grafikon alá
kerül, és a gázpanel összecsukásakor is látható. Az előző közös gázpanel
már éles (futó image ellenőrizve); az új elrendezéshez még helyi sudo kell.
Az adatgyűjtés és a teljes P1-mentés változatlan.

**Közös gázóra-panel előkészítve, 2026-11-16:** a
[tesztelt frontendkiadás](../maintenance/utility-gas-panel-20261116/README.md)
a gázóra rögzítését és előzményeit egyetlen, alapból nyitott panelbe rendezi.
A külön Gázóra vezérlőpanel helyett az időszak és mérőadatok összecsukott
sorba kerülnek, a mérő szerkesztése gombbal nyitható. Az egységes felső
HC-csempestílus már éles (futó image ellenőrizve); a közös gázpanel
élesítéséhez még helyi sudo kell. Az adatgyűjtés és a teljes P1-mentés
változatlan.

**Egységes felső csempestílus előkészítve, 2026-11-16:** a
[tesztelt frontendkiadás](../maintenance/utility-card-style-20261116/README.md)
mind az öt Utility-csempét a Climate/Solar/Power Wall által is használt
közös Card-sablonra állítja. Megszűnik az egyedi gázos tipográfia és a
fázistábla háttere; a hat fázisadat kompakt oszlopokban marad. A korábbi
ötcsempés sor már éles; az egységes stílus telepítéséhez még helyi sudo kell.
A gyűjtést és a mentési módot ez a változtatás nem módosítja.

**Öt felső áttekintő csempe előkészítve, 2026-11-16:** a
[tesztelt frontendkiadás](../maintenance/utility-overview-tiles-20261116/README.md)
a kisebb közös fáziscsempét teszi előre, majd a gázóraállást, időszaki
fogyasztást, napi átlagot és mért lefedettséget. A gázos összesítők lentről
felkerülnek, nem duplikálódnak; az időszakszűrő továbbra is hat rájuk.
A korábbi közös fáziscsempés kiadás már éles, az új csempesorhoz még helyi
sudo-futtatás szükséges. Mentési módot ez az elrendezés nem változtat.

**Közös fáziscsempe előkészítve, 2026-11-16:** a
[tesztelt frontendkiadás](../maintenance/utility-p1-phase-card-20261116/README.md)
az L1/L2/L3 feszültségét és áramát egyetlen csempébe rendezi. A „Kapott mérés”
sor megszűnik; elavult adatnál egy közös „Nem friss” jelzés látszik. A
ritkítási kapcsoló korábbi kiadása már éles (a futó image-ek ellenőrizve).
Az új fáziscsempe telepítéséhez még helyi sudo-futtatás kell.

**Ritkítási kapcsoló előkészítve, 2026-11-16:** elkészült a
[tesztelt kiadás](../maintenance/utility-p1-thinning-20261116/README.md).
A Utility P1-panelben megjelenő kapcsoló alapból KI, továbbra is teljes
mentéssel. A nyolc megadott tesztküszöb mezőnként az utolsó sikeres mentéshez
viszonyít, saját kötelező mentési idővel. A negyedóraváltás két oldalán lévő
valós minták és a mérő-/adatérvényességi állapotváltozások megmaradnak.
A 069 additív migráció és a backend/ingest/frontend kiadása még nincs élesítve;
helyi sudo-futtatás szükséges. A ritkítást az éles adatokon nem kapcsoltuk be.
A mezőelemző v3 külön kezeli a ritkított, részleges sorokat; azok mintaszáma
nem azonosítható a teljes MQTT-üzenetszámmal.

**Mezőszintű változásstatisztika, 2026-11-16:** elkészült és élő adatokon
lefutott a [72 mezős olvasható/CSV/JSON riport](../maintenance/utility-p1-change-stats-20261116/README.md).
A közvetlen MQTT-próba 10 és 20 s körüli váltakozó csomagközöket látott;
a 574 mintás, 2 óra 23 perces DB-ablak átlaga 14,953 s, ebből kb. 5778
üzenet/nap becsülhető. Ez még nem teljes napos mérés. Új CLI-opció:
`--format markdown|csv|json`; a 24 órás elemzés később újrafuttatható.
A riport minden mezőnél változásszámot, változásnagyságot és megfigyelt
változatlan időszakot ad; a teljes mintamentés továbbra is aktív.

**Kézi villanyóra-rögzítés átrendezése előkészítve, 2026-11-16:** a
[tesztelt frontendkiadás](../maintenance/utility-electricity-manual-20261116/README.md)
a kézi villanyórához tartozó csempét, beállításokat, összesítéseket,
rögzítősort, előzményeket és havi grafikonokat közös, alapból összecsukott
panelbe teszi az oldal legalján. A gázóra részei láthatók maradnak;
a fáziscsempék, az élő energiagrafikon és a P1 teljes rögzítése megmarad.
A külön összecsukható P1-adatpanel előző kiadása már éles (futó image
ellenőrizve). Az új kézi panel telepítéséhez még helyi sudo-futtatás kell.

**P1-rögzítés, 2026-11-16:** új felhasználói kérésre átmenetileg minden
megjelenített P1-adatot mentünk minden friss mintából. A 72 mezős kijelzés
már éles; a külön adatbázisos [rögzítő kiadás](../maintenance/utility-p1-recording-20261116/README.md)
éles és aktív, `full` módban. Egy MQTT-csomag egy adatbázissor;
retained visszaküldés kimarad, a mentés szüneteltetése megőrzi a korábbi adatokat.
Ez külön telemetriatábla, a kézi villany/gáz leolvasásokat nem módosítja.

**Mentési ütem előkészítése:** most minden új élő mintát továbbra is mentünk,
akkor is, ha az értékek változatlanok. A [csak olvasó változási riport](../maintenance/utility-p1-analysis-20261116/README.md)
megmutatja a mezőnkénti változások gyakoriságát és nagyságát. Ez alapján később
eltérő mentési ütemeket választhatunk; a szabályterv egyelőre nem aktív.
Nincs automatikus ritkítás vagy törlés. Az alábbi korábbi, mentés nélküli
P1-előkészítési feljegyzéseket ez a két aktuális döntés felülírja.

**Új elrendezés éles, 2026-11-16:** a felső óraállások után a három
fázis feszültség/áram csempéi jönnek, majd a 24 órás fogyasztási grafikon,
azután a részletes P1-tábla. A [tesztelt frontendkiadás](../maintenance/utility-p1-layout-20261116/README.md)
már települt; a P1 teljes mentési módját nem változtatja.

**Következő pontosítás éles:** az [öt egységes csempét és a P1
hálózati görbéket adó kiadás](../maintenance/utility-p1-grid-20261116/README.md)
a villany/gáz/L1/L2/L3 adatokat közös csempesorba teszi. A 24 lezárt órás
nagy grafikon a P1 vételezését és visszatáplálását is mutatja, külön
kapcsolható vonalakkal, a mentett számlálókból. A hálózati adatsorok a
rögzítés kezdete óta elérhető órákban láthatók; a korábbi órák hiányzók.
Ez a kiadás már települt, a backend és frontend image-e is ellenőrzött.

**Az aktuális óra és frissítés javítása előkészítve:** 13:42-kor az utolsó
12:00-s oszlop a 12:00–13:00 lezárt órát jelentette, miközben az API friss
volt. Az [új grafikonjavítás](../maintenance/utility-energy-live-20261116/README.md)
az aktuális órát is mutatja, folyamatban jelzéssel és az utolsó sikeres
frissítés idejével. A frissítés gomb tényleges újraszámítást kér, az
automatikus frissítés 30 másodperces. A javítás már éles;
a P1-rögzítés változatlanul teljes módban fut.

**Összecsukható P1-panel éles:** a [következő frontendkiadás](../maintenance/utility-p1-collapse-20261116/README.md)
a „Villanyóra · P1-adatok” részletes panelt alapból csukva jeleníti meg.
A fejléc kattintással és billentyűzettel is nyitható, az adatfrissítés
megtartja a nyitott állapotot. Ez a P1-panel már éles.

A Utility fül közvetlenül a Climate után jelenik meg a közös navigációban.
Kezdetben két üres regiszter van: villanyóra (kWh, vételezés) és gázóra (m³).
Új villanyregiszterként külön felvehető például visszatáplálás vagy H tarifa.
Gázból nem számolunk automatikusan kWh-t vagy költséget.

## Kétirányú villanyóra

A fő villanyóra rögzítősora: **1.8.0 – Vételezés (kWh) | 2.8.0 – Visszatáplálás (kWh) | Leolvasás dátuma**.
A két számláló ugyanazon fizikai mérő egyetlen, közös dátumú bejegyzése.
Egy mentés mindkettőt együtt írja; hibás vagy hiányzó állásnál egyik sem változik.
A nulla érvényes állás, a korábbi, ismeretlen 2.8.0 adat nem lesz nullának tekintve.
A vételezés és visszatáplálás külön időszaki összesítést és havi grafikont kap.
Az 1.8.0 hálózati vételezés napelemes háznál nem a teljes házfogyasztás.
A regiszterek jelentése az [E.ON leolvasási segédletében](https://www.eon.hu/content/dam/eon/eon-hungary/documents/pest-megyei-halozat/tudnivalok/fogyasztasmerok/Kisfogyasztoi%20elektronikus%20villamosenergia%20fogyasztasmerok%20%287%29.pdf) ellenőrizhető.

Óracserénél a felső sor az új mérő két induló értéke; külön kell megadni
a régi mérő mindkét záróértékét. A fogyasztási folytonosság ellenőrzése mindkét
regiszterre kiterjed, javításkor és törléskor is. Ismeretlen korábbi óracserén
nem vezetünk át visszatáplálási különbséget.

Más villanyórán a „Kétirányú mérő: 1.8.0 + 2.8.0” beállítással választható ez
a mód. Meglévő egyregiszteres mérőknél a korábbi működés megmarad;
új villanyóra alapértelmezésben kétregiszteres. Mentett 2.8.0 adatok mellett
a mód nem kapcsolható ki. A gázóra továbbra is egy állást kér.

A bővítés külön `066_utility_electricity_dual.sql` migrációval települ, a már
futó 065-ös sémára. A korábbi értékeket megőrzi. A képből nincs automatikus
óraállás- vagy gyáriszám-rögzítés. Telepítő: `maintenance/utility-dual-20261110/README.md`.

## Használat

1. A villanyóra rögzítője alatt közvetlenül látható a gázóra saját űrlapja is.
   A gázhoz egy óraállást (m³) és a leolvasás dátumát add meg, majd a saját
   mentésgombjával rögzítsd. A villanyóra kétregiszteres kézi bevitele megmarad.
   Az egyik mérő mentése nem törli a másik űrlap be nem küldött adatait.
   Magyar tizedesvessző és tizedespont is használható, legfeljebb három tizedesjeggyel.
2. A második leolvasástól megjelenik az időszaki fogyasztás és a napi átlag.
   Régi leolvasások visszamenőleg is felvehetők és javíthatók.
3. A havi, naptári éves és elszámolási éves nézethez válassz egy dátumot
   az adott időszakon belül. A teljes nézet minden rögzített leolvasást összesít.
4. A mérő beállításainál külön megadható az elszámolási év kezdete és a havi
   emlékeztető napja. A kikapcsolás csak az emlékeztetőre vonatkozik.
5. Óracserénél egy bejegyzésben add meg a régi mérő záró és az új mérő induló
   állását, a csere napjával. Előbb legyen egy korábbi leolvasás a régi mérőről.

A leolvasások naphoz kötöttek; mérőnként egy napra egy bejegyzés van.
A napi dátum alapja Europe/Budapest. Jövőbeli leolvasás nem menthető.
Az aktuális gyári szám a mérő beállításaiban szerkeszthető; a cserélt mérő
azonosítója a cserebejegyzés megjegyzésében őrizhető meg.

A rögzítők alatti előzménylista **Villany** és **Gáz** pipákkal szűrhető.
Alapból mindkettő be van kapcsolva; ilyenkor minden leolvasás közös dátumsorrendben,
a mérő nevével és saját mértékegységével jelenik meg. Csak az egyik pipával az
adott mérőtípus adatai látszanak. A különbségek minden esetben az adott mérő
saját előző leolvasásához tartoznak. Javítás és törlés a sor szerinti mérőt célozza.
A gáz mentése nem választja ki automatikusan a gázmérőt, ezért a villanyhoz
tartozó összesítések és grafikonok nem cserélődnek le. A pipák mentéskor
megmaradnak; az oldal újranyitásakor mindkettő alapból be van kapcsolva.
Kiadás: `maintenance/utility-history-filter-20261110`.

A külön **Gázfogyasztás** grafikon a gázóra teljes ismert előzményét mutatja,
akkor is, ha a villanyóra van kiválasztva vagy a gáz előzménypipája nincs bejelölve.
Egy oszlop két tényleges leolvasás közötti fogyasztás m³-ben; a kezdő és záró dátum,
a napok száma és a napi átlag a részletekben látszik. Nem osztja szét a fogyasztást becsült
naptári hónapokra. A felső időszakszűrő a kiválasztott mérő összesítésére és
a villanygrafikonokra vonatkozik; a gázpanelen a teljes előzmény szerepel.
Kiadás: `maintenance/utility-gas-chart-20261110`.

A Utility grafikonjai a HC közös `StatBarChart` SVG-oszlopdiagramját használják,
a Solar/Climate/Performance nézetek keretével, tengelyeivel és rámutatási
adatlapjával. Vételezés: kék, visszatáplálás: zöld, gáz: piros. A részletek
koppintással és billentyűzetes fókusszal is előhívhatók. A havi becsléseket
halvány, szaggatott keretű oszlop és ≈ jelzés különbözteti meg; a hiányzó
hónapok helye megmarad. A gáz legutóbbi időszakának összegzése a grafikon alatt
állandóan látható. Kiadás: `maintenance/utility-hc-charts-20261110`.

## Számítások és emlékeztetők

A fogyasztás a két óraállás különbsége, óracserénél a régi záróállásig,
majd az új kezdőállástól. Negatív különbség nem menthető. Beszúrás, javítás és
törlés esetén az egész mérősorozat ellenőrzése egy tranzakcióban, mérőzár alatt
történik. Egymással versengő kérések nem kerülhetik meg ezt az ellenőrzést.

Ha egy leolvasáspár átnyúlik egy hónap vagy a választott időszak határán,
a fogyasztást a napok arányában osztjuk fel. Ezek az értékek **≈** jelölést
és a grafikonon halvány, szaggatott keretű oszlopot kapnak. A teljes leolvasáspár különbsége mért összeg,
akkor is, ha a havi felosztás becsült. A mért lefedettség és a leolvasásokkal
le nem fedett eltelt napok külön látszanak. A napi átlag csak a lefedett napokra
vonatkozik; a legutóbbi leolvasás utáni időre nincs előrevetítés.
Egyetlen leolvasásból még nincs fogyasztási adat; a mért nulla külön érték.

Az emlékeztető az utolsó esedékes hónapnaphoz viszonyít. Az esedékesség napján
vagy utána rögzített leolvasás teljesíti az adott ciklust. A korábban elvégzett
leolvasás nem teljesít egy később esedékes ciklust. A 29–31. nap rövidebb
hónapban annak utolsó napjára esik; február 29-i évforduló nem szökőévben 28.
Az emlékeztető az alkalmazás minden fülén látható; nem zárható be kézzel.
A jelzés percenként, lapra visszatéréskor és mentés után frissül.
Ez alkalmazáson belüli emlékeztető, nem külső push vagy e-mail.

A gázóra havi esedékessége a beállított napon reggel **06:00-kor**, budapesti
idő szerint kezdődik. A korábbi hónapból megmaradt jelzést ez az időkapu nem
rejti el. A jelenlegi éles beállítás: gáz minden hónap **9. napján**, villany
emlékeztető **kikapcsolva** a későbbi P1 automatizálás miatt. A reggeli időkapu
és a minden fülön megmaradó sáv kiadása: `maintenance/utility-alert-20261110`.

## Adattárolás és telepítés

Az új, additív `infra/db/065_utility_meters.sql` explicit migráció hozza létre a
`hc.utility_meter`, `hc.utility_reading`, `hc.utility_schema_version` táblákat.
Nem része a korábbi HC-07 migrációs naplónak, és nem fut induláskor.
A kezdeti mérők egyszer kerülnek be; újrafuttatás nem írja felül az átnevezést.
A runtime hc_app nem kap séma- vagy migrációs írásjogot; hc_lab csak olvashat.
Az adatok a szokásos teljes PostgreSQL-mentés részei.

API: `GET /api/utility?period=month|year|billing|all&anchor=YYYY-MM-DD`,
`GET /api/utility/reminders`, `POST /api/utility/meters`,
`PUT /api/utility/meters/<id>`, és az adott mérő `/readings` POST,
`/readings/<id>` PUT és DELETE végpontjai. A lekérdezések nem írnak adatot.

A befagyasztott telepítőcsomag és a visszaállítás leírása:
`maintenance/utility-20261110/README.md`.

A két rögzítőt egyszerre megjelenítő frontendfrissítés:
`maintenance/utility-gas-20261110/README.md`. A gázmérő kézi leolvasásos marad;
a megrendelt GreenHESS ADA P1 olvasó integrációja későbbi feladat.

**2026-11-15:** a 2026-11-16-ra várt ADA P1 Meterhez elkészült a helyi
mintavételi ellenőrző és a [beüzemelési terv](ada-p1-meter.md).
Az automatikus telemetria és a napi Utility-beírás még nincs bekapcsolva;
a kézi előzmények megmaradnak.

**P1-adatpanel:** a Utility tetejére elkészült a kapott mérések külön panelje,
kiemelt L1/L2/L3 feszültségkártyákkal és a többi ismert mező táblázatával.
A felhasználó először az adatokat szeretné látni és értelmezni; a panel nem
számol fogyasztást és nem ír automatikus leolvasást. A tesztelt, még nem éles
kiadás és helyi telepítő: `maintenance/utility-p1-20261115/README.md`.

**Rögzített irány:** jelenleg nincs akkumulátor; később a Growatt-termelést
és a P1-adatokat együtt használjuk, a gépenkénti fogyasztás a külön
fogyasztásmérőkből érkezik. Első körben csak az érkező adatokat jelenítjük meg,
új történeti P1-mentés nélkül. Tartósan később a kiválasztott adatokat mentjük;
az átmenetileg minden mérést rögzítő elemzési kapcsoló egyelőre későbbi ötlet.
A részletes [felhasználási és mentési terv](ada-p1-meter.md) rögzíti ezt.

**2026-11-16:** a felhasználó az ADA kapcsolatát MQTT-n kéri. A tesztelt
MQTT-megfigyelő, retained-jelzés és külön jelszavas adapterlistener kiadása:
`maintenance/utility-p1-mqtt-20261116/README.md`. Az ADA `192.168.1.137`,
DHCP-foglalással. Új történeti mentés továbbra sincs; a csomag még nincs élesítve.
A V1-2.4.5 beállítófelület alapján a firmware saját topicot választ; ezt a
broker az ADA külön névterébe irányítja, a Utility innen fogadja a méréseket.

**2026-11-16, későbbi pontosítás:** az MQTT-kiadás már települt. A felhasználó
az ADA számára hitelesítés nélküli kapcsolatot kér a külön 1882-es porton.
Az [új javító](../maintenance/utility-p1-mqtt-anonymous-20261116/README.md)
tesztelt, élesítéséhez helyi sudo-futtatás kell. A topic-elkülönítés megmarad;
a Utility-nézet és a történeti mentés ezen nem változik.

**Élő ADA-adatok:** a névtelen MQTT-kapcsolat már éles, a Utility 47 alapmezője
valódi adatot kap. Az ellenőrzött [72 mezős bővítés](../maintenance/utility-p1-fields-20261116/README.md)
hozzáadja a korlátokat, az ADA negyedórás számításait és az adapterállapotokat;
a fáziskártyákon az áram is megjelenik. Ez a bővítés már éles.
A negyedórás előrevetítés külön becslés; a teljes rögzítő ezeket a kapott
adatokat is elmenti minden új élő mintából.

## Havi gázcsempék — 2026-12-15

A felső gázcsempék a beállított havi diktálási naphoz (jelenleg 9-e) igazodnak:
legutóbbi óraállás, előző lezárt havi fogyasztás, aktuális havi fogyasztás az
utolsó időközi leolvasásig, következő/esedékes diktálás. A korábbi teljes
időszaki összeg és lefedettségnapok kikerültek ebből a csempesorból.
A forduló rövid hónapban a hónap utolsó napjára esik. Pontos fordulós leolvasás
hiányában csak két ismert leolvasás között becsülünk, látható ≈ jelöléssel;
adatrésen és az utolsó leolvasáson túl nincs kivetítés. Új időközi adat nélkül
az aktuális hónapnál nem nulla, hanem adathiány jelenik meg.

A havi csempék függetlenek a régi éves/időszaki előzményszűrőtől. Rögzítés,
óraállások, mérőcsere-kezelés, emlékeztető és történeti grafikon nem változik.
A végleges frontendforrás, 27 teszt, asztali/mobil ellenőrzés és élesítési
bizonylatok: `maintenance/utility-gas-monthly-20261215/`.


### Napi átlag a havi gázcsempéken — 2026-12-15

Mindkét havi fogyasztási csempe mutatja a saját időszakának napi átlagát
(m³/nap). Lezárt hónapnál a teljes diktálási ciklus napjai, aktuális hónapnál
csak az utolsó időközi leolvasásig eltelt napok az osztó. Adat nélkül nincs
kivetített átlag; becsült forduló esetén az átlag is ≈ jelölést kap.
Aktuális frontend és ellenőrzési bizonylatok:
`maintenance/utility-gas-daily-average-20261215/`.
