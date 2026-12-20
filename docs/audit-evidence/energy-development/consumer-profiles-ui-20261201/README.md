# Fogyasztóprofilok a Power Wall felületen

Az EN-04 csak olvasó profil-API-jához elkészült a frontendnézet. A forrás a
legutóbbi éles frontend teljes csomagjából származik:
`maintenance/boiler-final-labels-20261201/frontend`. Az auth-jelölt nincs
beemelve, a jogosultsági fejlesztés továbbra is félretett.

## Funkció

A Power Wall mindkét változatán lenyitható **Fogyasztóprofilok** blokk.
Megnyitáskor olvas, nyitva 30 másodpercenként frissít; bezáráskor a lekérdező
komponens megszűnik. Külön frissítésgomb, eszköztípus-szűrés és név/hely szerinti
keresés. Eszközönként látható a mérési kötés, a kapcsolási út, a már működő
automatika és bekapcsolt ütemezés esetén a meglévő időablak/futás-/állásidő.
A hiányzó korlát „Nincs beállítva”, nem kitalált alapérték.

A kapcsolójelölt nem kap Energy-jóváhagyást. A nézet nem tartalmaz kapcsolási
vagy profilmentési műveletet. A meglévő Power Wall kapcsolói és beállításai
változatlanok. A metrikakötés nem állít friss fizikai mérési értéket.

Hibánál, hibás/hiányos/eltérő szerződésnél a korábbi kártyák nem látszanak.
A leltár az eredeti HTTP-kérés kezdetétől számított monoton 60 másodperc után
helyben elévül. A rendszeróra eltérése nem fiatalítja meg a listát.
Ismeretlen jóváhagyási állapotot a v1 nézet nem fogad el. A számlálók a
validált sorokból készülnek. Üres leltár és szűrési találathiány külön jelzés.

## Ellenőrzés

- **602 frontendteszt**: 587 korábbi + 15 új modell/render eset,
  0 failure/skip, offline production build. A végleges forrás új könyvtárba
  visszaállítva futott: `checks-final/result.json`, `checks-final/tests-build.log`.
- **228 forráshash**, 223 szülőfájl, hét érintett fájl: négy runtime és három
  teszt/fixture. A forráspayload önálló, a szülő és minden jelölt hash-e rögzített.
  A visszaállítás másolatokat hoz létre, nincs közös inode.
- Valódi korlátozott PostgreSQL-app-role, explicit read-only tranzakcióval és
  3s query timeouttal előállított pillanatkép: **19 profil, 2 csak mérő,
  17 kapcsolójelölt**, mind Energy-jóváhagyás nélkül.
- Chromium **1440 és 390 px**: késleltetett megnyitáskori olvasás, 19 kártya,
  mindkét típusszűrő, kazánkeresés, hiba utáni kártyaeltűnés és visszaállás,
  üres lista, bezáráskor komponenseltávolítás, nincs vízszintes kilógás vagy
  JavaScript-hiba. `browser-accepted/browser-result.json` és képek.
- **A böngészős próba jelöltpróba**, nem éles átvétel: a statikus build és az új
  profil-API válasza injektált. A profilválasz a valódi read-only PG-pillanatkép;
  a többi GET az éles HC-ból jön. Minden író kérés blokkolt, köztük a meglévő
  automatikus oldalhasználati esemény. Az ismert `/api/ai/status` 503 külön
  rögzített; a profil-503 célzott hibaszimuláció. A valódi új backend HTTP-út
  a korábbi 62 tesztes csomagban Flask tesztklienssel ellenőrzött.
- Az első böngészőpróba címkézési problémát talált: a kereső/szűrő explicit
  akadálymentes nevet kapott. Egy későbbi próbában a teszt még a bezárási
  esemény befejezése előtt ellenőrzött; a várakozás javítva. Korábbi próbák a
  `browser-output-first` és `browser-output-final` mappában, a végleges elfogadott
  eredmény kizárólag `browser-accepted`. A `checks` build a címkézés előtti
  fejlesztési eredmény; a végleges a `checks-final`.
- Eredeti 785 forrás, Compose, négy éles alkalmazáskonténer változatlan.
  A konténerek egészségesek, újraindulás nincs. Az előző lezárt API-csomag
  SHA256SUMS fájljai változatlanok.

## Reprodukció

```sh
python3 -B docs/audit-evidence/energy-development/consumer-profiles-ui-20261201/restore.py --destination /tmp/hc-profiles-ui-new
python3 -B docs/audit-evidence/energy-development/consumer-profiles-ui-20261201/run_checks.py --source /tmp/hc-profiles-ui-new --output /tmp/hc-profiles-ui-new-checks
python3 -B docs/audit-evidence/energy-development/consumer-profiles-ui-20261201/run_browser.py --output /tmp/hc-profiles-ui-new-browser
```

A teszthez helyi rögzített Node image és korábbi npm-cache kell, internet nem.
A böngészőhöz rögzített helyi Chromium image, az itt megőrzött végleges build,
pillanatkép és futó helyi HC szükséges; ez továbbra is injektált jelöltpróba.
Az eljárások Docker-hozzáférést igényelnek. Új pillanatkép készítése csak új
munkapéldányban történjen a `capture_inventory.py` segítségével; lezárt
bizonyítékot vagy korábbi ellenőrzési kimenetet nem írunk felül.

## Kiadási állapot

**Nincs élesítve.** A nézet az előző, szintén még nem élesített
`consumer-profiles-20261201` backend API-ját igényli. Együtt kell backend/frontend
kiadási csomagot készíteni, rögzített runtime-kapukkal és visszaállási úttal;
önálló frontendfrissítés még hiányzó API-t eredményezne.
Nincs új schema, eszközbeállítás vagy Energy-vezérlés. A profilmentés,
jóváhagyott/verziózott korlátok és szimulációs megvalósíthatóság külön következő
feladat. EN-04 teljes követelménye nyitott. Grott halasztott, fizikai site off.
