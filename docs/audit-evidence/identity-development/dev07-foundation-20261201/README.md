# DEV-07 – ellenőrzött identitási és jogosultsági terv

A felhasználó a következő hardverfüggetlen auditpont folytatását kérte. A [részletes terv](IDENTITY_PLAN.md) az éles image-ekkel egyező forráson alapul: **193 deklarált útvonal-bejegyzés, 196 explicit metódusszabály, három WebSocket**. 18 backendfájl és a frontend proxykonfiguráció hash-e egyezik. AST-kapuk: nulla fel nem oldott útvonal, nulla azonos explicit szabályduplikátum, egy normalizált static URL-átfedés; egy régi, nem regisztrált ADA-route külön marad.

Ez **tervezési és leltári átvétel**, nem működő vagy élesített auth. G01/G02 nyitott. A javaslat minden deklarált szabályhoz action/resource/audience követelményt ad; 19 dispatch/projekciós eset további domainmunkát igényel. A szerepek és sessionparaméterek kiinduló implementációs javaslatok. Nincs létrehozott felhasználó vagy token, új séma, middleware, image vagy éles beállítás.

Fontos konkrét megállapítások: az alkalmazás `MowerOperatorAuth(superuser=True)` módot ad át, tehát a mower auth-hívások nem bizonyítanak tényleges emberi belépést. A GET motor-test/reconcile állapotegyeztetést hív, és a framework `/static` átfed a saját legacy handlerrel. Ezeket a közös határnál külön kezelni kell. Az Origin, domain-interlock, release-policy, SQL read-only role és hostops peer-UID megmaradó részvédelem, nem általános felhasználói identitás.

**12 leltározó teszt sikeres, 0 failure/error/skip.** A hálózat nélküli Flask-rekonstrukció 193 rule-t, három WS-t, 105 HEAD- és 193 OPTIONS-szabályt validál. Ez szolgáltatásmentes regisztrációs próba, nem a futó HC url_map vagy auth-integráció. Kilenc tervkonzisztencia-kapu sikeres. A [34 specifikált jövőbeli auth-elfogadási eset](acceptance-cases.json) még nem futott le; azokat nem számoljuk bele a sikeres tesztekbe.

Az első következő implementációs egység izolált principal/session-tár és request-actor/CSRF/authorizer, a `/api/admin/*`, network credential és SQL-lab csoporttal. Ez a szelet önmagában nem elég G01-lezáráshoz vagy éles, védett termékhez. Teljes route/WS/SSE/implicit method coverage, erőforrás-feloldás, TLS/proxy/direct-backend határ, UI és gépi/safety folytonosság, valamint valódi restore/recovery/rollback kapu kell. A terv e lépéseket konkrétan rögzíti.

## Bizonyítékok

- [Éles image-beli forrásegyezés](image-verification.json), [19 bemeneti hash](input-manifest.json).
- [Deklarált route-leltár](routes-final.json), [követelmények JSON](route-requirements.json), [áttekinthető CSV](route-requirements.csv).
- [Emberi/gépi szerződésjavaslat](identity-contract.json), [kilenc konzisztenciakapu](plan-consistency.json).
- [12 leltárteszt naplója](inventory-tests.log), [Flask-rekonstrukció](flask-map-check.json), [validáció](validation.json).
- [Státusz és korlátok](status.json), [éles megőrzés](preservation.json).

Az `inventory.py` és `test_inventory.py` saját, hordozható offline eszközök. A bemenet a korábbi, checksumolt kiadásból visszaállított jelölt; appot/workerfolyamatot nem importálnak. Új outputot kell megadni, lezárt eredményt nem írnak felül:

```bash
python3 -B docs/audit-evidence/identity-development/dev07-foundation-20261201/inventory.py \
  --source /tmp/hc-utility-periods-restored-20261201 \
  --output /tmp/hc-identity-routes-repeat.json
python3 -B docs/audit-evidence/identity-development/dev07-foundation-20261201/test_inventory.py
```

Az `ops/` scriptjei a `/tmp/hc-identity-plan-20261201` konkrét vizsgálati munkatárhoz kötött reprodukciós nyugták. Új ismétléshez új scratch-környezet és a rögzített helyi image-ek szükségesek; a csomag nem telepítő és semmilyen ellenőrzést nem aktivál az éles alkalmazásban. Harmadik fél dokumentációját/forrását nem másoltuk ide; a tervben közvetlen hivatalos Flask/OWASP hivatkozások vannak.

A Grott halasztás és a korábbi [Utility időhatár-ellenőrzés](../../energy-development/utility-period-boundaries-20261201/README.md) változatlan. Az eredeti 785 forrás, a korábbi sealed bizonyítékok és az éles runtime megőrzése külön ellenőrzött. Új backend-/frontendregressziót nem állítunk: alkalmazáskód ebben a körben nem változott.
