# Nyílászárók gyorsabb állapotfrissítése — 2026-11-08

**Munkafabeli fejlesztés, még nincs élesítve.** Az aktuális nyitva/csukva
állapot a desktop, mobil és tablet Home nézetekben, valamint a Statistics és
Climate pillanatképtábláiban **5 másodpercenként**
frissül, külön, **2 másodperces szerveroldali cache-t** használó lekérdezésből.

A Home eddig is 5 másodpercenként kérte a statisztikai contextet, de annak
hosszabb cache-ideje az aktuális kontaktállapot megjelenését is késleltette.
Az új `/api/context/opening_sensors` szekció kizárólag az aktuális
`hc.entity_state` adatokat, a szenzorbeállításokat és az esőszenzor jelenlegi
állapotát olvassa. Nem számol újra grafikonokat vagy nyitástörténetet.
A meglévő statisztikai válasz is ugyanazt az állapotlekérdezőt használja.

A frontend közös `useOpeningSensors` hookja kezeli a Home nézeteket, valamint a
Statistics és Climate pillanatképét. Az első válaszig használhatja a már betöltött
statisztikai állapotot, utána a külön aktuális válasz az irányadó. Egy sikeres
üres lista is felülírja a régi listát. Háttérben lévő böngészőlapon nincs
polling; visszatéréskor újra lekérdez. Az adminmódosítások az új szekciót is
invalidálják. A Statistics és Climate kézi Refresh gombja az aktuális kontaktadatokat is
frissíti, automatikus pollhiba esetén pedig hibajelzést ad.

A szenzorok rádiós jelentési gyakorisága nem változik. A meglévő ingest a
kontaktváltozást a ritkítási szabályok előtt kezeli, rövid debounce után
menti. A frontend az adatbázisba már beérkezett eseményt tudja megjeleníteni;
a szenzor vagy a hálózat hibája esetén nem garantálható 5–10 másodperces
teljes fizikai reakcióidő. Az esemény eredeti időbélyegét megőrizzük.
A klíma- és biztonsági automatizmusok késleltetéseit nem módosítottuk.
A történeti grafikonok és a nyitástörténet saját frissítési menete megmaradt.

**Ellenőrzés:** 49 backend- és 117 frontendteszt sikeres, összesen 166
tesztvégrehajtás, 0 hiba és 0 kihagyás. A production frontendbuild sikeres,
offline, a megőrzött nyilvános npm-cache-ből. Az új próbák ellenőrzik, hogy
nyitás/zárás a következő öt másodperces pollnál látható, miközben a történeti
snapshot cache-ben marad; továbbá a HTTP-útvonalat, az esőjelzést, az üres
szenzorlistát és a háttérben szünetelő frissítést.

[Naplók és gépi összesítés](audit-evidence/opening-refresh-20261108/summary.json).
A tesztek hálózat nélküli, izolált konténerekben, szintetikus adatokkal futottak.
Az első backendpróba a tesztimage korábbi `/app` modulját importálta; a naplója
megmaradt. A végső futás ellenőrzötten a módosított `/src` forrást használta.
Éles DB-módosítás, szolgáltatásrestart és fizikai nyitáspróba nem történt.

**Kiegészítés — minden előfordulás:** a szenzortábla és a House Status panel
összes hívóhelyét ellenőriztük. A Climate táblájának nyílászáróit is átvezettük
az 5 másodperces közös hookra; a desktop Home (mindkét változat), Mobile,
Tablet és Statistics nézetek már ezt használták. A Climate történeti adatainak
30 másodperces frissítése megmarad, a kontaktállapot ettől függetlenül frissül.
Az ehhez tartozó új frontendtesztek/build naplói a
[külön bizonyítékmappában](audit-evidence/opening-refresh-all-views-20261108/summary.json)
szerepelnek; élesítés ebben a kiegészítésben sem történt.
