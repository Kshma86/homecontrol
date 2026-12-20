# Rendszeres P1-napi bizonyítékgyűjtés – 2026-12-02

Előkészített host timer, még nem telepített éles szolgáltatás. A már éles
tarifaeditor/napi bizonyítéktár mellé kerül; az app image-e és Compose-a nem változik.

## Működés

- Óránként UTC szerint a20.percben, legfeljebb2perc véletlen késleltetéssel fut.
  `Persistent=true`: kimaradt időzítés után újra ellenőriz.
- Csak legalább1órája lezárt UTC-napot kezel. Egy nap első automatikus mentése
  legkorábban a következő nap01:20UTC körül történik. Nem helyi naptári nap.
- Indulás:2026-12-01, forrás:esp-p1-1. A már éles december1-i pontos pin kötelező;
  bootstrapkor azt újrahasználja. Futásonként legfeljebb7napot pótol, naponként
  legfeljebb40000sor/3s olvasás, nem csonkolt adathalmaz. Összfutás max10perc.
- Minden nap önálló append-only tranzakció. A NOLOGIN/NOINHERIT, SELECT/INSERT-only
  szerep csak a tranzakció idejére létezik, commit előtt törlődik. A hc_app továbbra
  csak SELECT jogot kap a napi tárra; nincs gyűjtőjelszó vagy új alkalmazásjog.
- Mentés előtt tartósan rögzíti a pontos függő dokumentumot/pint. Bizonytalan
  commit-válasz után ugyanazt ellenőrzi/próbálja újra; nem számol új változatot
  az időközben változott nyersadatból. Egy már mentett napot nem frissít önkényesen.
  Több meglévő változat vagy eltérő pin esetén megáll, kézi felülvizsgálat szükséges.
- A részleges/hiányzó adat részleges marad; üres nap0s lefedettséggel ismeretlen.
  Az éjfélen átlógó számlálóél nem számít bele a napon belüli igazolt lefedettségbe.
  Nincs kitöltés, fizikai mérési idő igazolása, díjírás vagy pénzügyi eredmény.

## Fejlesztés és telepítés

A futtató és konfiguráció root tulajdonú másolata:
`/usr/local/lib/homecontrol-p1-daily-20261202`.
Az időzítő nem a felhasználó által írható munkafából fut. A teljes runtime
hashpecsétje ellenőrzött. Az éles backend9szükséges modulját és a három tarifaséma
pontos struktúráját/jogait ellenőrzi; más funkciók vagy a frontend változása nem
blokkolja. E9modul vagy a tarifaséma megváltozásakor a gyűjtő illesztését az adott
kiadásban újra kell ellenőrizni. Új login/jogosultságrendszer nem készül.

Telepítés a szerver saját termináljában:

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/p1-daily-20261202/install.py install --enable
```

Root nélkül még telepítés előtt megáll. A munkamenet sudoja jelszót kér;
a jelszó kizárólag a saját terminálba kerülhet. A telepítő hashpecsét-ellenőrzés,
éles read-only preflight, célütközésvizsgálat, root-only másolás és natív unitverify
után bootstrapet futtat, majd engedélyezi a timert. Appkonténert nem indít újra.
A Compose és az összes futó konténer ID/image/indulás/restartszám változatlanságát
is ellenőrzi. Azonos telepítési fájlok mellett megismételhető; más fájlt vagy
unitfelülírást nem cserél le. Új fájlok telepítési hibájánál visszavonja őket;
a már appendált napi bizonyítékot és haladást megtartja.

## Üzemeltetés

```bash
systemctl status hc-p1-daily.timer hc-p1-daily.service
sudo journalctl -u hc-p1-daily.service -n 20 --no-pager
```

A oneshot service két futás között rendesen inaktív; a timernek aktívnak kell lennie.
Hiba esetén a service hibás státuszt ad, a következő órás futás a függő pint folytatja.
Nincs e-mail/külső üzenetküldés. Privát állapot:
`/var/lib/homecontrol-p1-daily` (0700); fájlok0600:

- `progress.json`: következő feldolgozandóUTC-nap.
- `pending.json`: csak a függő nap teljes dokumentuma/pinje.
- `YYYY-MM-DD.json`: sikeresen visszaolvasott nap hash/minőségi összesítője.
- `last-success.json`: utolsó sikeres futás és maradék lemaradás.
- `installation.json`: telepítési nyugta.

Leállítás, az adatok megőrzésével:

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/p1-daily-20261202/install.py disable
```

Az alkalmazás API `collection_enabled=false` mezője az alkalmazáson belüli gyűjtés
tiltását jelzi, ezt a host timer nem írja át. A hostgyűjtés állapotát a timer,
journal és a fenti nyugták mutatják. Nincs új API-írási végpont vagy háttérszál.

## Ellenőrzések

32célzott teszt: UTC/óraeltérés/DST/1órás türelmi idő, hétnapos korlát, seedpin,
függő és bizonytalan commit helyreállítása, üres/részleges nap, határél,
duplikáció/variánsütközés, state-symlink, root/explicit-enable, atomi célfájl,
telepítési sorrend és sikertelen aktiváláskor fájlvisszaállítás/progressmegőrzés.

`lab-result.json`: tényleges PG16+éles backend image izolált, hálózat nélküli
laborban. A nyers P1-view read-only tranzakciót követel. Valódi snapshot/INSERT/
guarded readback, elveszett commit-válasz+utólagos adat, ismétlés, üres nap,
szerepütközés/retry,40001sor elutasítása és7napos pótlás sikeres;11napi artifact
maradt, átmeneti szerep nem. Az első laborfixture full módban túl ritka300s
adatot adott; az adatminőségi védelem helyesen elutasította, ezt megőriztük a
`lab-attempt-01.json` fájlban. A javított fixture checkpoint módot használ.
A termelési algoritmus nem lazult. A jövőbeli napokhoz csak laborban injektáltunk
órát. A natív systemd249 unit/calendar ellenőrzés sikeres; a tényleges host
aktiválás és első időzített futás csak telepítés után igazolható.

Az eredeti785forrás és a korábbi lezárt csomagok változatlanok. Éves szaldóforduló
augusztus28.; valódi díjak, konkrét év és későbbi bruttóváltás továbbra későbbi
beállítás. Grott/auth halasztott, fizikai site off. Teljes EN-03 lezárás és hosszabb
megfigyelés nincs állítva.
