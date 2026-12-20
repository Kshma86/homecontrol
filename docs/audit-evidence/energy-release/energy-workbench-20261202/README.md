# Energy funkciólánc – kiadási csomag

Öt összekötött funkció első közös változata: fogyasztói profil, átütemezési
szimuláció, helyi történeti előrejelzés, ajánlás/eredménykövetés és felügyelt
árnyéküzem + explicit üreskonnektor-pilot. Fejlesztési/tesztbizonyíték:
`energy-development/energy-workbench-20261202/README.md`.

## Telepítés

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/energy-workbench-20261202/release.py deploy --accept-maintenance-window
```

Root nélkül nincs végrehajtás. A sudo innen jelszót kér, ezért a szerver saját
terminálja szükséges; jelszó csak ott adható meg. A parancs friss teljes,
védett-envet is feloldó preflightot, aktív vezérlési ellenőrzést és root-only
Compose/HC-séma mentést készít. Két új, additív tábla/funkció/trigger után csak
a backend és frontend image-ét cseréli. Várható rövid1–2perces megszakítás.
Az ingest, Growatt-poller, P1-napi timer és a többi14konténer változatlan.

A két új backend envkulcs: `ENERGY_WORKBENCH_ENABLED=1`,
`ENERGY_MANAGER_PILOT_ENTITY_ID=867`. A meglévő legacy_shared kezelői határ marad.
Nincs új loginrendszer vagy más fogyasztó automatikus jóváhagyása. A szigorú
site/power/storage flag-ek továbbra off. A kijelölt üreskapcsoló-próba külön,
látható, explicit kezelői művelet, nem a fizikai energiamérleg aktiválása.

**Telepítéskor nincs kapcsolás.** A Utility új Energiatervező panelje jelenik meg;
a fogyasztói korlátok továbbra tervezetek. A Második fényfüzér üres konnektorát
csak az ürességet megerősítő külön jelölő és indítógomb adja át15perces próbára.
Az eredeti17–23budapesti ablak és a domain futáskorlátok megmaradnak. Kézi ON nem
oldható fel innen; új kézi beavatkozás átvételt okoz. Nincs automatikus appliance
profil vagy valódi pénzügyi megtakarítási állítás.

## Visszaállítás

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/energy-workbench-20261202/release.py rollback --accept-maintenance-window
```

Aktív vagy ismeretlen pilotnál a helper nem indítja újra az alkalmazást.
Előbb az eszköz állapotát és vezérlési tulajdonát kell rendezni. Hiba esetén
a telepítő rollbacket kísérel meg. Közben szerkesztett Compose-ot nem ír felül.
Az additív táblák/ajánlások/események rollbackkor megmaradnak; nincs adatdobás.
Ez az elfogadott tarifa-kiadási helper célzott forkja,21új helperteszttel.
Végrehajtási állapot: `maintenance/energy-workbench-20261202-state` (root-only).

## Átvétel és korlátok

A jelölt173backendhash/77frontendasset,51új magteszt,99kritikus regresszió,
675frontendteszt/build,21helperteszt, ténylegesPG16/HTTP/SQL/1440–390px labor és
teljes app-import alapján előkészített. A pontos séma/jogosultság-ujjlenyomat a
laborban létrehozott tényleges migrációból származik. A napi gyűjtő9függősége
változatlan. A csak olvasó szerkezeti preflight nem helyettesíti a root teljes
preflightot; ezt a deploy parancs frissen, írás előtt végzi el.

Az előrejelzés3lezártUTC-nap történeti becslése, időjárás nélkül. A szimulátor
órán belüli egyenletes nettó hálózati forgatókönyvet használ, nem fizikai
finomfelbontású mérést. Most importenergia alapján rangsorol; tényleges díjak
és éles Ft-rangsorolás később. Valódi fogyasztói teljesítmény/korlát továbbra
kezelői adat. A pilot visszajelzése friss megfigyelt állapot, nem eszközkorrelált
parancsnyugta. Ismeretlen kimenetnél nincs vak retry vagy általános kényszer-OFF.
Az üres konnektor valós próbája és hosszabb üzemi megfigyelés még hátravan.
