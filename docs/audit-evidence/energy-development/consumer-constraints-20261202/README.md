# EN-04 – Fogyasztói korlátok verziózott tervezettárolója

2026-12-02, PROD-LOG-062. Izolált fejlesztési egység, **nincs élesítve**.
A már éles olvasó profil-API/UI változatlan. Az eredeti forrásfájlok helyett
az új modul és a telepítetlen SQL külön payloadban található.

## Elkészült

- Szigorú `hc.energy.consumer.constraints.draft.v1` szerződés. Ismeretlen
  mezők és hiányzó kulcsok hibák; az explicit `null` megmarad ismeretlennek.
- Teljesítmény mért/becsült/ismeretlen eredettel, W és abszolút W-bizonytalanság.
  Ez megadott profiladat, friss mérési bizonyítékot nem helyettesít.
- Min/max be- és kikapcsolási idő, szükséges futásidő (másodperc), explicit
  időzónás indítási/határidő, indíthatóság/leállíthatóság/megszakíthatóság,
  visszaigazolási timeout, prioritás, komfort- és biztonsági megjegyzés.
- Tartomány-, típus- és egyszerű ellentmondásvizsgálat: min > max,
  futásidő > időablak, nem megszakítható futás > max bekapcsolás,
  megszakíthatóság explicit leállíthatóság nélkül. NaN/Inf, bool helyetti
  számok, szám helyetti bool, túlméret és hibás UTF-8 szöveg elutasított.
- PostgreSQL új, hozzáfűzött verzió minden mentéshez; tartalom-SHA256,
  előző verzió, kezdeményező azonosító, indok, DB-időpont és kérés-UUID.
  Elavult verzióra mentés 409; entitásonként tranzakciós zárolás.
  Azonos kérés újraküldése ugyanazt a nyugtát adja, eltérő tartalom/aktor/
  indok/verzió ugyanazzal a kulccsal 409. A kéréskulcs entitáson belül egyedi.
- Csökkenő verziószám szerinti, legfeljebb 100-as lapozás; a következő lap
  határa explicit. Korábbi tartalom és indok megmarad.
- SQL-trigger tiltja az UPDATE/DELETE/TRUNCATE műveletet, FK tiltja a
  hivatkozott entitás törlését. Tranzakciós hibánál teljes rollback.

## Ellenőrzés és reprodukció

**35 sikeres, 0 hiba, 0 kihagyás**, a hash alapján külön könyvtárba visszaállított
végleges payloadból: [eredmény](checks-final/result.json), [tesztnapló](checks-final/tests.log).
Valódi, eldobható PostgreSQL 16, belső Docker-hálózat, tmpfs adatkönyvtár,
read-only tesztkonténer a jelenlegi backend immutable image-ével.
A labor nem kap éles DSN-t, env-fájlt vagy publikált portot; végül eltávolítva.

A próbák tartalmaznak két párhuzamos első mentést, két párhuzamos azonos
kérést, elavult mentést, régebbi kérés újraküldését új verzió után, lapozást,
DB-séma/immutabilitás/FK ellenőrzést, commitkor bekövetkező valódi DB-hibát,
csak olvasó szerepkört és autocommit elutasítását. A korábbi 34-es futás
`checks-restored` alatt megmaradt; a végleges futás hozzáadja az SQL CHECK
hiányzó/null/hibás sémájának negatív próbáját.

```sh
python3 -B docs/audit-evidence/energy-development/consumer-constraints-20261202/restore.py --output /tmp/hc-constraints-new-copy
python3 -B docs/audit-evidence/energy-development/consumer-constraints-20261202/run_checks.py --payload /tmp/hc-constraints-new-copy --output /tmp/hc-constraints-new-checks
```

Mindkét célkönyvtár legyen új. A második parancs Docker-hozzáférést igényel,
a rögzített PostgreSQL/backend image-eknek helyben rendelkezésre kell állniuk.
A payload három fájljának hash-e a `payload-manifest.json` fájlban szerepel.
A csomag SHA256SUMS fájlja a bizonyítékokat is lezárja.

Eredeti **785 forrásfájl** és a négy alkalmazáskonténer ID/image/restart/
StartedAt értéke változatlan a labor előtt és után. Négy korábbi lezárt
csomag összesen **251 fájljának** hash-e egyezik: [megőrzés](preservation.json).

## Határ és következő rész

A modul csak tervezetet tárol, minden nyugtában `state=draft`,
`energy_control_approved=false`, `can_issue_energy_commands=false`.
Nincs API-route, UI-szerkesztő, migrációregisztráció vagy runtime-grant.
Az SQL még nincs az éles DB-ben; ez a csomag önmagában nem élesíthető kiadás.
Az olvasó leltár, meglévő domainautomatika és szigorú fizikai site változatlan.

A szöveges komfort/biztonsági megjegyzés nem géppel végrehajtható korlát
vagy tulajdonosi jóváhagyás. A tervezetben leírt képesség nem írja felül a
leltárt, adaptert, domainvédelmet vagy kézi felülbírálást. Az `actor` értéket
a hívó adja: a tároló nem hitelesíti. Éles író út előtt megbízható kezelői
határ és külön jogosultságellenőrzés szükséges; anonim író API nincs hozzáadva.
Kapcsolatgyártó: új psycopg kapcsolat, `dict_row`, `autocommit=False`.
DB-hiba továbbterjed, sikeres nyugta csak sikeres commit után tér vissza.
Az append-only védelem normál DB-műveletekre vonatkozik; superuser/DDL-owner
továbbra is képes sémát módosítani, nem külső manipulációbiztos auditnapló.

Következő egység a korlátok szerkesztési/ellenőrzési folyamata és a jelenlegi
leltárral/domainkorlátokkal összevetett, csak szimulációs megvalósíthatóság.
Külön hátravan a jóváhagyott revízióhoz kötött tulajdonosi engedély,
a gépi komfort/safety szabályok és a kézi override/lejárat.
EN-04 nem lezárt. Jogosultsági fejlesztés félretett, Grott halasztott,
fizikai site off; éles DB-, image- vagy vezérlésváltozás nem történt.
