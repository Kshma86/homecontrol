# ADA P1 Meter – HomeControl integráció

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

**Legújabb mentési döntés, 2026-11-16:** a felhasználó átmenetileg minden
megjelenített adatot menteni kér minden friss MQTT-mintából. Ez felülírja az
alábbi korábbi, mentés nélküli üzemet. Elkészült a
[teljes P1-rögzítő kiadás](../maintenance/utility-p1-recording-20261116/README.md),
72 mezőre, eredeti értékekkel, külön mérő- és fogadási idővel, hitelesítők
nélkül. **A teljes rögzítő éles és aktív**, a futó ingest `enabled=true`,
`mode=full` állapota és a tényleges adatbázissorok igazolják. A pause/resume
nem töröl adatot.
A 100 másodperces élő mérésben 7 teljes csomag érkezett 10–20 másodperces
időközökkel, átlagosan kb. 15 másodpercenként; minden csomag ugyanazt a
71 kitöltött mezőt hozta. A 72 mezős Utility-bővítés közben élesítve lett.

**Következő döntés előkészítése, 2026-11-16:** egyelőre minden új élő mintát
továbbra is teljes egészében mentünk, változatlan értékeknél is. Elkészült a
[mezőnkénti változáselemző és a későbbi mentési szabályok terve](../maintenance/utility-p1-analysis-20261116/README.md).
Az elemző csak olvas: az érkezési időközöket, mezőváltozásokat, azok nagyságát
és az adatkimaradásokat méri a tárolt mintákból. A mezőnként eltérő későbbi
időközöket/küszöböket ezek alapján választjuk majd ki. **Nincs bekapcsolt
ritkítás, automatikus szabályválasztás vagy törlés.** A szabályterv nem aktív
konfiguráció; bevezetése későbbi külön implementáció és kiadás.

Az alábbi beüzemelési és mentés nélküli előkészítési szakaszok történeti
feljegyzések; az aktuális mentési módot a fenti két döntés rögzíti.

**Utility-elrendezés, 2026-11-16:** elkészült és tesztelt a
[fáziscsempék és a grafikon átrendezése](../maintenance/utility-p1-layout-20261116/README.md).
Az új sorrend a felső óraállások után: három fáziscsempe feszültséggel és
árammal, fogyasztási grafikon, majd részletes P1-adatok. Ez csak frontend-
kiadás, a teljes történeti rögzítést nem módosítja. Ez a kiadás már éles,
a futó frontend image-e a `utility-p1-layout-20261116` kiadásé.

**Egységes csempesor és hálózati grafikon, előkészítve:** a következő
[Utility-kiadás](../maintenance/utility-p1-grid-20261116/README.md) az öt
óraállás/fáziscsempét közös formátumban, asztali nézetben egy sorba teszi.
A nagy energiagrafikon két külön kapcsolható, órás kWh-görbét kap a P1
vételezési és visszatáplálási számlálóiból. A csak olvasó számítás külön
kezeli az adatkimaradást, a számláló-visszaállást és a részleges órákat.
A minden új mintát mentő rögzítő változatlan. Ez a kiadás már éles.

**Grafikonfrissítési javítás előkészítve:** a korábbi grafikon csak lezárt
órákat mutatott, ezért 13:42-kor a 12:00–13:00 volt az utolsó oszlop. Az
[aktuális órát is megjelenítő javítás](../maintenance/utility-energy-live-20261116/README.md)
beérkezett mintákból, előrevetítés nélkül számol, folyamatban jelzéssel.
A frissítés 30 másodperces, a kézi gomb megkerüli az eredménycache-t;
a fejléc az utolsó sikeres számítás idejét is kiírja. Ez a kiadás már éles.
A teljes P1-adatmentést nem módosítja.

**Összecsukható részletek előkészítve:** a [P1-panel új frontendkiadása](../maintenance/utility-p1-collapse-20261116/README.md)
alapból összecsukja a részletes mezőlistát. A fejléc nyitja/zárja, a
kézi és automatikus adatfrissítés megtartja a nyitott állapotot. Ez a
kiadás még helyi sudo-élesítésre vár.

**2026-11-16 – MQTT-re pontosítva:** az adapter megérkezett, a felhasználó
megerősítette a **192.168.1.137** IP-címet és a DHCP-foglalást. A végleges
adatút MQTT; a korábbi HTTP-alapú panel csak előző kiadás. Elkészült az
[MQTT-kiadás és telepítő](../maintenance/utility-p1-mqtt-20261116/README.md),
amely az ADA-hoz külön **192.168.1.133:1882** listenert ad. A régi
1883-as öntöző-kivétel változatlan. A jelszavas MQTT-kiadás és az e-mailes
felhasználónév-javítás már éles, ezt a futó broker és image-ek igazolják.
A legújabb kérés szerint az ADA MQTT-kapcsolatához nem kérünk hitelesítést.
Elkészült és éles a
[névtelen MQTT-javító](../maintenance/utility-p1-mqtt-anonymous-20261116/README.md),
MQTT 5 névtelen feliratkozással is ellenőrizve. A korábbi fejezetek az
előkészítés menetét őrzik; az aktuális irányt ez a pontosítás írja le.

**Tényleges adatkapcsolat, 2026-11-16:** a készülék a belső
`homecontrol/tele/p1/ada-1/dsmr/00_70_07_E6_36_94` topicon küld. A Utility
47 alapmezője már élő adatot kap. Elkészült a
[72 mezős bővítés](../maintenance/utility-p1-fields-20261116/README.md):
korlátok, COSEM-név, ADA negyedórás adatok és adapterdiagnosztika. A valódi
mintán 71 érték érvényes, az üres érvénytelenségi ok hiányzóként szerepel.
A 72 mezős bővítés éles, a történeti mentés a fenti teljes módban aktív.

A megkapott képernyőkép firmware-verziója **V1-2.4.5**. A felületen az
**Egyedi** mód, szerver, port és felhasználónév/jelszó adható meg; topic és
kliensazonosító nem. A kész kiadás az automatikus topicot az adapter saját
`homecontrol/tele/p1/ada-1/` névterébe irányítja, a mérési üzeneteket ott fogadja.

A felület az e-mail mezőt is validálja. Korábbi kérésre **kshmagm@gmail.com**
lett az MQTT-név, az [e-mailes javító](../maintenance/utility-p1-mqtt-email-20261116/README.md)
élesítése megtörtént. A későbbi névtelen MQTT-kérés ezt felülírja: a broker
az ADA-listeneren sem felhasználónevet, sem jelszót nem ellenőriz majd.
A fiókmezők HMKE-alkalmazáshoz tartozása felhasználói feltevés; a dokumentáció
ezt a V1-2.4.5 firmware-re nem igazolja. A javító a névtelenül és a megadott
azonosítóval érkező klienst egyaránt kezeli. A saját P1-névtér változatlan,
forrás-IP-korlátozás ezen a porton jelenleg nincs.

Előkészítés: **2026-11-15**. Várható érkezés: **2026-11-16**, hétfő.
Állapot: helyi diagnosztikai eszköz és integrációs terv kész; készülékkel még
nem ellenőrzött. Automatikus adatgyűjtés és Utility-beírás még nincs bekapcsolva.

A felhasználó kérésére elkészült a Utility **kapott P1-adatokat megjelenítő
panelje**, külön L1/L2/L3 feszültségkártyákkal. A gateway által küldött ismert
mérési mezők eredeti értékét és egységét mutatja, további felhasználásukról
később döntünk. Kiadás, tesztek és helyi sudo-telepítés:
[utility-p1-20261115](../maintenance/utility-p1-20261115/README.md).
**A csomag még nem éles.** A backend `ADA_P1_HOST` beállításáig a panel várakozik.

## Rögzített felhasználási és mentési terv – 2026-11-15

A felhasználó pontosítása alapján:

- **Jelenleg nincs akkumulátor.** A későbbi házfogyasztás-számításhoz a Growatt
  AC-oldali termelését és a P1 vételezési/visszatáplálási adatait használjuk.
  Az időben összeillő mintákból az energiamérleg: házfogyasztás = termelés +
  vételezés − visszatáplálás. Ez még nem az első adatmegjelenítési kör feladata.
- **Gépenkénti fogyasztás:** az egyes gépek fogyasztásmérőiből érkezik.
  Később az azonos időszakhoz tartozó, egymást nem átfedő almérők összege
  összevethető a teljes házfogyasztással. A maradék a külön nem mért fogyasztást
  és a mérési/időzítési eltéréseket is tartalmazza; nem nevezhető automatikusan
  veszteségnek. Pillanatnyi W és időszaki kWh külön összehasonlítás.
- **Most minden érkező villanyóra-adat megjelenítése a cél**, különösen az
  L1/L2/L3 feszültségé. Az első valódi gateway-válasz alapján a még fel nem
  térképezett mérési mezőket is hozzá kell igazítani a panelhez. A hitelesítők
  nem mérési adatok és nem kerülnek a panelre.
- **Most nincs új történeti P1-mentés.** Az utolsó minta csak a megjelenítéshez
  marad memóriában. Nincs teljes payload-archívum, automatikus napi Utility-
  leolvasás vagy statisztikához indított adatgyűjtés. A már meglévő Growatt- és
  fogyasztásmérő-adatgyűjtési szabályok ettől nem változnak.
- **Később csak a kiválasztott, valóban használt adatokat mentjük tartósan.**
  A mezőlistáról, felbontásról és megőrzési időről az első adatok értelmezése
  után döntünk. Jelenleg nincs kijelölt, automatikusan mentendő P1-mezőlista.
- **Lehetséges későbbi elemzési kapcsoló:** külön bekapcsolva minden érkező
  mérési mező részletes rögzítése egy elemzési időszakhoz. Ez egyelőre terv,
  nincs implementálva és nem aktív. Megvalósításakor a mentés állapota,
  kezdete/vége, exportja és megőrzési ideje is meghatározandó. Kikapcsolása
  után az átmeneti teljes rögzítés megszűnik; a normál mentés a kiválasztott
  mezőkre korlátozódik, ha addig ilyen szabályt beállítottunk.

Ez a pontosítás felülírja a korábbi, automatikus napi regisztermentést vagy
teljes történeti P1-gyűjtést következő kötelező lépésként értelmező terveket.

## Azonosított villanyóra

A felhasználó megadta: **SX631/S34U18**, azaz **Sanxing SX631 S34U18**, háromfázisú
mérő. A GreenHESS ezt a konkrét típust kompatibilisként nevezi meg.

Az E.ON 2024-07-02-i P1-tájékoztatója alapján RJ12 csatlakozó, 115200 baud,
8N1 kommunikáció és 10 másodperces adatküldés várható. A leírt P1-táp +5 V,
folyamatosan 250 mA; az ADA tényleges tápigényét a hozzá kapott útmutatóval
ellenőrizzük. A soros illesztést az ADA végzi, a HC probe HTTP-n olvas.

A modell a dokumentum régebbi SMART adatlistájába tartozik: az 1.8.0/2.8.0,
import/export teljesítmény mellett mindhárom fázis feszültsége és árama,
valamint frekvencia is szerepel a listában. A ténylegesen küldött mezőket a helyi
szolgáltatói beállítás és az első telegram alapján ellenőrizzük.
A port működése és a mérő gyári száma még nincs igazolva.

## Az SX631/S34U18 teljes E.ON adatlistája

A felhasználó által megadott PDF **6–7. oldala** vonatkozik erre a típusra.
Az alábbi rövid OBIS-kódoknál a dokumentum azonosítói `1-0:<kód>.255`
alakúak, a külön kiírt `0-0:` azonosítók teljesek.

| Adatcsoport | OBIS-kódok |
| --- | --- |
| Óraidő; logikai készüléknév; gyári szám | `0-0:1.0.0.255`; `0-0:42.0.0.255`; `0-0:96.1.0.255` |
| Aktív tarifa | `0-0:96.14.0.255` |
| Megszakítóállapot; limiter | `0-0:96.50.68.255` vagy `0-0:96.3.10.255`; `0-0:17.0.0.255` |
| Összes és T1–T4 vételezés | `1.8.0`, `1.8.1`, `1.8.2`, `1.8.3`, `1.8.4` |
| Összes és T1–T4 visszatáplálás | `2.8.0`, `2.8.1`, `2.8.2`, `2.8.3`, `2.8.4` |
| Meddő import/export; QI–QIV energia | `3.8.0`, `4.8.0`; `5.8.0`, `6.8.0`, `7.8.0`, `8.8.0` |
| Kombinált hatásos energia | `15.8.0` |
| L1/L2/L3 feszültség | `32.7.0`, `52.7.0`, `72.7.0` |
| L1/L2/L3 áram | `31.7.0`, `51.7.0`, `71.7.0` |
| Összesített és L1/L2/L3 teljesítménytényező | `13.7.0`; `33.7.0`, `53.7.0`, `73.7.0` |
| Frekvencia | `14.7.0` |
| Pillanatnyi import/export teljesítmény | `1.7.0`, `2.7.0` |
| QI–QIV meddő teljesítmény | `5.7.0`, `6.7.0`, `7.7.0`, `8.7.0` |
| L1/L2/L3 áramkorlát | `31.4.0`, `51.4.0`, `71.4.0` |
| Utolsó havi tárolt adatok; szolgáltatói üzenet | `0-0:98.1.0.255`; `0-0:96.13.0.255` |

Ez a mérő **P1-kimenetének** listája. Az ADA JSON-kulcsait és azt, melyik
összetett objektumot továbbítja, a gateway mintájával kell összerendelni.
A jelenlegi probe az alább felsorolt alapméréseket ellenőrzi; a teljes fenti
lista még nem része az automatikus HC-feldolgozásnak.

Tervezési pontosítások:

- A fázisonkénti import/export teljesítmény (`21.7.0`/`41.7.0`/`61.7.0`, illetve
  `22.7.0`/`42.7.0`/`62.7.0`) a PDF 9. oldalán az **újabb** modellekhez szerepel.
  Ennél az óránál nem tekintjük garantált bemenetnek; az esetleges ADA által
  számított értéket külön kell jelölni.
- A `15.8.0` az import és export abszolút energiájának összege, nem a különbségük.
  Nem helyettesíti az 1.8.0 vagy 2.8.0 számlálót.
- A havi tárolt objektum tartalmát és időpontját külön kell értelmezni;
  nem azonos a HC napi mentésével vagy egy interpolált havi összeggel.
- A státusz és korlát itt kiolvasott adat; ettől a P1-kapcsolat nem ad
  megszakító- vagy teljesítménykorlát-vezérlést.

## Meglévő HC-kapcsolódások

- A Utility villanyórája két regisztert kezel: 1.8.0 vételezés és 2.8.0
  visszatáplálás, kWh-ban. A kézi állások dátumhoz kötöttek, mérőnként naponta
  egy bejegyzéssel; nem alkalmasak a tíz másodperces telemetria tárolására.
- A jelenlegi `apps/hc_ingest/mqtt_ingest_multi.py` feliratkozásai között
  még nincs ADA/P1 ág. A meglévő Growatt-adatok külön forrásból érkeznek.
- A lemezen lévő `infra/docker-compose.yml` szerint a hitelesített MQTT-listener
  hostoldali címe `127.0.0.1:1884`. Ezt egy Wi-Fi-eszköz közvetlenül nem éri el.
  Az 1883-as régi listener az öntöző kivétele; az ADA-t nem erre tervezzük kötni.
- A Compose másik, védett könyvtárból csatolja a broker konfigurációját.
  Az `infra/mqtt/config/mosquitto.conf` régi névtelen példánya nem az éles
  konfiguráció bizonyítéka, és nem telepítési alap.
- A mostani környezetben a Docker socket nem olvasható, ezért a futó konténerek
  és broker tényleges állapotát ez az előkészítés nem igazolja.

## Első beüzemelés holnap

1. Ellenőrizzük a Sanxing SX631/S34U18 típusjelölést, rögzítsük a gyári számot; nézzük meg,
   hogy a felhasználói P1-port használható-e. A megfelelő RJ12-kábelt és az
   esetleges kiegészítő tápot a kapott készülék útmutatója szerint válasszuk ki.
2. Csatlakoztassuk az ADA-t, majd a saját beállítófelületén adjuk meg a helyi
   Wi-Fi-t. Ellenőrizzük a Wi-Fi elérhetőségét az óraszekrénynél.
   A firmware-verziót és az ADA MAC-címét is jegyezzük fel.
3. A routeren az ADA tényleges MAC-címéhez válasszunk szabad DHCP-foglalást.
   A cím jelenleg nincs kijelölve. Ellenőrizzük, hogy a HC gép eléri ezt a címet.
4. Nyissuk meg a `http://<ADA_IP>:8989/` felületet, majd olvassuk a `/json`
   végpontot. Az első mintavételhez nem szükséges MQTT-hitelesítőt megadni.
5. Az alábbi probe-bal vegyünk legalább három mintát, kb. 15 másodperc eltéréssel.
   Vessük össze a két összesített kWh-értéket és a gyári számot a fizikai órával;
   a teljesítményirányt és nagyságrendet az óra/ADA kijelzésével.
   A forrásidő vagy más telegramfrissülési jel változása igazolja a frissülést;
   az állandó kWh vagy 0 W önmagában nem bizonyít hibát vagy friss adatot.
6. Csak ezután véglegesítsük az adatleképezést és a HC-adatgyűjtést. Ha a mezők
   eltérnek, az első minta alapján igazítjuk a leképezést; nincs automatikus
   kitalált mezőnév, tarifaösszegzés vagy hiányzó érték helyett nulla.

## Elkészült mintavételi eszköz

`scripts/ada_p1_probe.py`: kizárólag Python standard library, nincs telepítendő
függőség. Egyetlen HTTP GET-et végez a megadott privát IPv4 `:8989/json`
címén, vagy teljesen offline olvas egy fájlt. Nincs hálózatkeresés, átirányítás,
MQTT-publikálás, DB-írás vagy eszközparancs. A hálózati timeout 5 másodperc,
a válaszméret legfeljebb 128 KiB.

Offline próba a **szintetikus**, nem valódi órából származó mintával:

```bash
cd /srv/docker/homecontrol
python3 scripts/ada_p1_probe.py --file maintenance/ada-p1-prep-20261115/sample.synthetic.json
```

Holnap, az ADA tényleges IP-címével (a `192.168.1.50` itt csak példa):

```bash
python3 scripts/ada_p1_probe.py --host 192.168.1.50
```

A kimenet kizárólag ismert mérési mezőket, egységeket és diagnosztikai jelzéseket
tartalmaz. A `sample_valid=true` csak a támogatott mezők formai ellenőrzése;
nem bizonyítja a mérőazonosságot, frissességet vagy az órával való egyezést.
Kilépési kód: 0 = a négy alapmező érvényes és a jelenlévő opcionális mezők sem
hibásak; 2 = hiányos/hibás minta vagy olvasási hiba. Opcionális fázisok hiányozhatnak.

A nyers minta külön kérhető a `--save-raw /privat/uj-fajl.json` kapcsolóval.
A célkönyvtárnak léteznie kell; a fájl 0600 jogosultságú, meglévő fájlt nem ír
felül. A nyers ADA-válasz felhasználónevet és jelszóhash-t is tartalmazhat:
csak privát könyvtárba kerüljön, ne a docs, kiadási csomag vagy forrásexport alá.
A standard kimenet nem másolja ki ezeket, a gyári számot vagy a pluginadatokat.

## Előkészített adatleképezés

Az egységek a gyártó Home Assistant integrációjának jelenlegi forrásán alapulnak;
a tényleges firmware-rel még ellenőrizni kell őket.

| ADA JSON mező | HC-hoz előkészített mező | Egység / jelentés |
| --- | --- | --- |
| `active_import_energy_total` | `import_energy_kwh` | kWh, 1.8.0 vételezés |
| `active_export_energy_total` | `export_energy_kwh` | kWh, 2.8.0 visszatáplálás |
| `instantaneous_power_import` | `import_power_w` | kW × 1000 → W |
| `instantaneous_power_export` | `export_power_w` | kW × 1000 → W |
| a két teljesítmény különbsége | `net_grid_power_w` | pozitív: vételezés, negatív: visszatáplálás |
| `voltage_phase_l1/l2/l3` | `voltage_l1_v`, stb. | V, ha elérhető |
| `current_phase_l1/l2/l3` | `current_l1_a`, stb. | A, ha elérhető |
| `frequency` | `frequency_hz` | Hz, ha elérhető |

A nulla érvényes mérés. Hiányzó, üres, negatív, logikai vagy nem véges
alapérték nem válik nullává. A számok decimálisan, kerekítés nélkül kerülnek
az ellenőrző kimenetébe. A probe nem állítja be a mérő gyári számát a Utilityben.

## A következő implementáció menete

Az első ellenőrzéshez a helyi HTTP az egyszerűbb út: az ADA elérhetővé tehető
a HC számára új brokerlistener nélkül. Végleges szállítási módot a kézben lévő
firmware és a hálózati próba után választunk.

- **HTTP esetén:** csak olvasó lekérdezés; a hálózati és forrásidő külön
  kezelése az élő állapotban, kieséskor ismeretlen/elavult jelzés. A sikeres HTTP-válasz önmagában
  nem bizonyít friss P1 telegramot.
- **MQTT esetén:** dedikált ADA-identitás és szűk adat-topic ACL; ellenőrzött
  LAN-listener és firmware-kompatibilis port/TLS beállítás. A gyártói leírás
  szerint a készülék port alapján is választhat TLS-t, ezért az 1884-et nem
  szabad egyszerűen LAN-ra kinyitni és késznek tekinteni. A pontos topic és
  parancs/ack viselkedés a készülékkel ellenőrzendő. Az ingest feliratkozását és
  mezőleképezését is bővíteni kell. Retained minta nem bizonyít frissességet.
- **HC kijelzés:** a kapott P1-adatok és időbélyegek az élő Utility-panelen,
  új történeti mentés nélkül; a kézi Utility-előzmények megőrzése.
  Későbbi szelektív mentés és opcionális teljes elemzési mód csak a fenti
  felhasználási terv szerint. Napi automatikus regisztermentés most nincs kérve.
- **Számlálófolytonosság:** visszalépő kWh vagy megváltozott mérőazonosító
  diagnosztikai esemény; automatikus negatív fogyasztás vagy óracsere nincs.
- **Napelemes és almérőadatok:** akkumulátor jelenleg nincs; később a Growatt
  AC-termelése és a P1-adatok adják a teljes házfogyasztást. A gépek külön
  fogyasztásmérőinek adatait azonos időalapon, átfedés nélkül vetjük össze vele.
  Az első kör továbbra is a kapott adatok megjelenítése.

## Források

Ellenőrizve: 2026-11-15. A szállított firmware lehet eltérő.

- [GreenHESS integrációs áttekintő](https://www.greenhess.com/integrations)
- [GreenHESS – a Sanxing SX631 S34U18 kompatibilitása](https://greenhess.com/p1-meter-kompatibilitas)
- [E.ON P1 felhasználói tájékoztató, 2024-07-02](https://www.eon.hu/content/dam/eon/eon-hungary/documents/Lakossagi/aram/muszaki-ugyek/P1_port_felhasznaloi_interfesz_felhasznaloi_tajekoztato_%2020240702.pdf)
- [Gyártói Home Assistant integráció és mezők](https://github.com/greenhess/adap1meter/blob/main/custom_components/greenhess/product_config.py)
- [ADA P1 MQTT dokumentáció – adatok, retained, topicok, port/TLS](https://p1meter.eu/ada-p1-meter/mqtt)
- [ADA műszaki leírás – helyi JSON végpont](https://okosvillanyora.hu/dokumentumok/ada-p1-meter-muszaki-leiras.pdf)
- [Meglévő HC Utility működés](utility-meters.md)
