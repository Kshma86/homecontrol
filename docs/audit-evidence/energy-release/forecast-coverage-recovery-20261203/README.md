# Előrejelzési kiadás – telepítő-helyreállítás, 2026-12-03

A forecast-coverage-20261202 próbálkozás active_control_cycle miatt megállt.
A külön readonly vizsgálat régi backend/frontend konténereket és változatlan
Compose-ot igazolt. Nem futott vezérlési program; a kézi OFF-fal rendezett
korábbi unknown867 pilot OFF-visszajelzésének időbélyege okozta az elutasítást.

## Javítás

A PostgreSQL elhagyja a törtmásodperc záró nulláit. A host Python 3.10 csak
bizonyos törtmásodperc-hosszakat fogad el a fromisoformat hívásnál:
a tényleges `2026-12-03T08:56:57.12045+01:00` ValueError volt. A helper a
0–6 jegyes törtmásodpercet időpontváltoztatás nélkül normalizálja; időzóna kell,
Z is elfogadott. Hibás/naiv/future/stale idő, retained/offline/ON/kéziON és más
entity továbbra nem engedélyezett. A 120 s OFF-frissességi és összes vezérlési
korlát változatlan. Blokkoláskor a deploy ezentúl a számlálókat is kiírja.

38 helperteszt sikeres, a valódi 5 jegyes hiba és 0–6/Z formátumok regresszióival.
A szerkezeti readonly ellenőrzés mind az öt vezérlési számlálót nullának találta.
Ez nem teljes root/védett-env ellenőrzés, azt a deploy frissen végzi.

## Újrapróbálás

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/forecast-coverage-recovery-20261203/release.py deploy --accept-maintenance-window
```

A sudo innen jelszót kér, ezért saját szerverterminál kell. Külön új root-only
állapotkönyvtár: `maintenance/forecast-coverage-recovery-20261203-state`.
A régi könyvtárat/mentéseket nem módosítja. Friss preflight/mentés után ugyanazt
a már tesztelt két image-et telepíti; nincs image-újraépítés, új funkció, DB/env-
változás vagy eszközparancs. Kb. 1–2 perc backend/frontend megszakítás lehet,
14 további konténer változatlan. Új pilot nem indul. Hiba esetén célzott rollback;
az utólagos Compose-szerkesztést megőrzi. `rollback --accept-maintenance-window`
ugyanezen helperrel használható, ha szükséges.

A korábbi 73 backend-, 99 kritikus, 678 frontendteszt és asztali/mobil HTTP/SQL
labor azonos image-ekre vonatkozó bizonyítéka megmarad; ezeket nem futtattuk újra,
csak a módosított telepítő 38 tesztjét. A manifest azonos, kizárólag a kiadás
neve változott. A régi lezárt csomag változatlan, az unknown pilot naplója megmarad.
Sikeres telepítés után független API/UI-ellenőrzés kell; a fizikai próba külön.
