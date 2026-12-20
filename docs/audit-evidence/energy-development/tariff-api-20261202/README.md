# EN-03 – szerveroldali tarifa-/költség API-adapter

2026-12-02, PROD-LOG-075. **Izolált fejlesztési jelölt; nincs az éles appba regisztrálva.** A korábbi14payloadfájl változatlan. Három új fájl: CostService/DayCatalogue, opt-in Flask Blueprint factory,26valódiPG/HTTPteszt.

## Elkészült HTTP-szerződés

| Művelet | Útvonal az `/api/utility/energy-cost` alatt | Hatás |
|---|---|---|
| GET | `/capabilities` | Bemeneti módok/korlátok; nincs gyűjtés, parancskiadás vagy automatikus eredménytárolás |
| GET | `/contracts/<contract_id>` | Árverzió-előzmények, defaulthead a szerkesztőhöz; nem automatikus árválasztás |
| POST | `/contracts/<contract_id>` | Új snapshot, CAS expected_revision, szerveraktor, indok és idempotens UUID |
| POST | `/contracts/<contract_id>/estimate` | Szerveroldali P1-/napiartifact bemenetből nem perzisztált költség-előnézet |
| POST | `/p1-days/catalogue` | Csak olvasó, lapozott napiartifact-metaadatok; nincs nyersadat- vagy dokumentumvisszaadás |

Az adapter nem importálja az éles appot, nem hoz létre táblát, nem indít munkát, és magától nem regisztrál route-ot. Meglévő megbízható szerveroldali `authorize(contract_id_or_None, action)` callback kötelező; szerveraktor vagy tiltás az eredménye. Ez nem új auth-/szerepkörcsomag. A callback feladata a meglévő hozzáférési/resource-/böngészős CSRF-határ betartatása, a kliens JSON-jából nem származhat actor. A későbbi appbekötésnek kell ezt az explicit határt biztosítania. A tesztfixture a szerver appkonfigurációjából ad aktort, POST-nál origin/egyediheader/Fetch-Site határral; ez nem éles belépési megoldás.

Minden válasz és hiba no-store. A mentés csak a route contract_id-jével egyező dokumentumot fogadja el. StrictJSON, duplikált kulcs/NaN/Inf/nemobjektum tiltva, legfeljebb1MB request és JSON content-type. Hiányos/ismeretlen mezők elutasítottak, a numerikus díjak továbbra is sztringek. GET query kulcsai is szigorúak, ismételt query-paraméter hiba. History1–100as limit/keysetlapozás; régi oldalon a latest=null, így az oldalszám első sora nem tűnik aktuális árverziónak.

## Becsülhető bemenetek

Minden számítás explicit tarifarevíziót és SHA-t kér. Nincs latest-price fallback vagy alapértelmezett forrás/díj. A route-hoz tartozó immutable tarifasnapshotot a szerver pontos időszakra oldja fel, hash-t ellenőriz, és csak ezután olvas mérési adatot.

- `raw_p1`: kötelező mode/source_id/start/end/tariff_revision/tariff_sha256. A P1TariffProvider a saját korlátos read-only query-jével olvas; max7nap/40000sor, eredeti quality/unknown/óra/context-határok megmaradnak. Bemeneti kWh vagy előre kiszámolt költség nem küldhető.
- `daily_artifacts`: ugyanezek és `daily_references` (UTCnap→konkrétartifactSHA vagy null). A szerver kanonikus manifestet épít, kizárólag létező és újraellenőrzött artifactokat olvas; max366nap/367referencia. Nincs kliens által küldhető napi dokumentum, nyers számláló vagy eredmény. Nullnap explicit hiány; hiányzó deklarált pin409, nem latest-fallback. A hosszú út net_period-ra korlátozott, a bruttó/idősávos allokáció külön explicit422. Az előző rövid bruttó út változatlan.

A preview visszaadja a tarifa- és inputreferenciát, kérés-SHA-t, kanonikus manifestet (ha van), modellkimenetet és adatminőségi bizonyítékot. A `generated_at` csak a válasz előállításának ideje, nem új mérési idő. `persisted=false`, `can_issue_energy_commands=false`, a modell becslés/nem számla/hiányjelzése megmarad. A nyers preview nem ment pillanatképet: később érkező történeti sor megváltoztathatja az inputhash-t. A rögzített napi manifest régi hash-ei új napiartifact után is ugyanazt a bemenetet választják. Manifest/eredmény perzisztens összekapcsolása továbbra is külön lépés.

A napi katalógus legfeljebb100metaadatrekordot lapoz (N+1 ellenőrzéssel), source és UTCbucket/időszak szerint, stabil(bucket_start,hash)kulccsal. Minden változat látszhat, nincs automatikus legfrissebb kijelölés. A katalógus nem igazolja újra a teljes dokumentumot és nem jelzi azt teljes mérésnek; a tényleges preview-olvasás validál és hash-t ellenőriz.

Az adatbázishibák503/Retry-After1 választ adnak, DSN/jelszó/query és nyers kivétel nélkül. Nem várt hibák általános500választ adnak. Az ismert validálási/CAS/hash/hiányhibák külön kódoltak, nem alakulnak nulla költséggé. Az estimate és catalogue POST módszerű kérése itt üzletileg csak olvas; nem indít materializálást/backfillt vagy új díjverziót.

## Ellenőrzés

**175teszt/0hiba/0kihagyás** a hash alapján külön/tmp példányra visszaállított17payloadfájlból:149korábbi+26újAPI/PGpróba. [Eredmény](checks-restored/result.json), [napló](checks-restored/tests.log).

A próbák valódiPG16/belsőhálózat/tmpfs mellett FlaskWSGI-t használnak. Külön **valódiTCPHTTP** próba a tesztkonténer saját127.0.0.1dinamikusportján: capabilitiesGET→snapshotPOST→P1szerverolvasás→estimatePOST200, kézi szintetikus75,00referenciával. Ez nem éles útvonal, teljes termékworkerstartup vagy böngészős/frontendteszt.

Mentési idempotencia és409, explicit szerveraktor/contract-egyezés, kötelező authorizer és resource/originhatár, strictJSON/requestlimit/query-paraméterek, valódiP1/hiányosadat, kötelező tarifahash/revízió és bemenetinjekció tiltás, napiartifactpin/hiány/hash-módosítás utáni reprodukció, hosszúbruttótiltás, lapozott többváltozatos katalógus és SQL-injekciós típusú source elutasítása, DB-/belsőhiba titokmentesítése és no-store ellenőrzött. Az előző366napos rawP1-jognélküli olvasóteszt is változatlanul sikeres.

Rögzített fe4f64b1… backend image környezetében candidate-modulmounttal futott, nem új immutable kiadási image-átvétel.26GBelérhetőRAM/70GBtárhely előtte, labor eltávolítva. Eredeti785forrás és négyélesalkalmazáskonténer a labor előtt/után egyezik; nyolckorábbibizonyítékcsomag és14átvettpayloadhash megmaradt. Nincs éles route-regisztráció/migráció/config/image/DB/eszközváltozás.

```sh
python3 -B docs/audit-evidence/energy-development/tariff-api-20261202/restore.py --output /tmp/hc-tariff-api-new
python3 -B docs/audit-evidence/energy-development/tariff-api-20261202/run_checks.py --payload /tmp/hc-tariff-api-new --output /tmp/hc-tariff-api-checks-new
```

A két célkönyvtár új legyen. A második parancs Docker-hozzáférést és a rögzített helyi image-eket igényli, élesDB/env/port nincs bekötve. A teljes csomag SHA256SUMS-szal lezárt.

Következő: a tarifaeditor/becslési felület, aktuális app/kezelői adapter bekötése, manifest/eredmény megőrzése és ellenőrzött explicit napgyűjtési/backfill folyamat. A tényleges szerződési díjak/időszak/bruttóváltási dátum még hiányzik. Éles migráció/kiadási csomag/preflight/rollback és átvétel külön szükséges; EN-03/EN-08 nincs teljesen lezárva, fizikai site off, auth/Grott halasztott.
