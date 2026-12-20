# Mentett napi P1-adatok lefedettsége – 2026-12-03

Új, csak olvasó Energiatervező-nézet. A korábbi tarifa-, szaldó-, előrejelzési
és fizikai vezérlési működést megtartja. A lezárt UTC-napokra 7/14/31 napos
forrásválasztás, mentési állapot, ismert import/export és lefedett idő látható.
Nincs napi adatgyűjtést vagy eszközparancsot indító művelet.

## Számítási határ

A hc.energy_tariff_p1_day meglévő változatlan dokumentumait ellenőrzi.
Ismételhető, csak olvasó SQL-pillanatképben előbb a napi változatszámot,
aztán az egyetlen egyértelmű SHA-pint olvassa. Több változatnál nem választ
legújabbat. A tárolt SHA, forrás és dokumentum újraellenőrzött; hibás állapot
nem ad kWh-t. Legfeljebb 31 nap és naponta egy dokumentum, 3 s SQL-timeout.
A meglévő szigorú napi validator és assemble_period számol. A napkezdetet
átlépő szakasz kimarad; nincs arányosítás, hiánypótlás vagy becsült teljes nap.

Teljes / részleges / mentett, használható szakasz nélküli / hiányzó /
gyűjtési türelmi időre váró / több változat / ellenőrzési hiba külön állapot.
Hiányhoz nincs nulla érték. Az ismert nulla megmarad. Az aktuális UTC-napot
nem olvassa lezártként. A kWh csak az ismert szakaszok összege, nem teljes
napi számla vagy igazolt megtakarítás; fogadási időalap, fizikai mérési idő
és publisher-azonosság továbbra nincs igazolva. Helyi naptári Utility-nappal
nem keveri össze az UTC-bizonyítékot.

## Ellenőrzés

- 96 backendteszt a jelölt image-en: 73 örökölt + 23 új API/SQL/állapot eset.
- 99 kritikus Utility-regresszió ugyanazon image-en, nincs skip.
- 686 frontendteszt és offline build: 678 örökölt + 8 új modellteszt.
- Valódi HTTP → PostgreSQL → hc_app → React/Chromium labor 1440/390 px.
  7/14/31 nap és forrásváltás, részleges/hiányzó/többváltozatos/hibás/valódi
  nulla, frissítés ellenőrzött. Nincs API-injektálás, JS-hiba, oldalkilógás,
  íróművelet vagy adatbázissor-változás. A képek a browser-checks alatt.
- Valódi éles adaton külön csak olvasó modulpróba: két részleges nap,
  december 1. és 2. A december 2-i új lezárt napot a timer önállóan elmentette
  02:21:45 CET-kor; a 09:20-as natív service-futás is sikeres. A részleges
  bizonyítékot nem javítottuk át és nem számoltuk teljes napként.
- Restore: 174 backend- és 248 frontendfájl hash-egyező; az eredeti
  785 forrásfájl és a lezárt szülőcsomagok változatlanok.

Az első böngészőlabor-fixtúra séma-létrehozási hibája és logja megmarad a
browser-attempt-01-schema-setup alatt; a végső teljes labor sikeres.

## Kiadás

A két image és a telepítő a ../../energy-release/daily-coverage-20261203
csomagban. Nincs DB-migráció, adatgyűjtő- vagy hosttimer-módosítás, tarifaírás,
fizikai site-aktiválás vagy pilotindítás. A jelölt még nincs élesítve.
