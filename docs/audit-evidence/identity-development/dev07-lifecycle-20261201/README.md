# DEV-07 – Izolált jelszó-, meghívás- és munkamenet-életciklus

Elkészült az [előző belépési egység](../dev07-login-20261201/README.md) folytatása: saját jelszócsere, munkamenetlista és visszavonás, delegált meghívások, valamint korlátozott emberi fiókletiltás. **38 új + 114 korábbi = 152 egyedi teszt**, friss restore-ról is sikeres. Ez izolált fejlesztési jelölt: **nincs éles auth, account, DB-migráció vagy deploy; G01/G02 továbbra nyitott.** Grott halasztott, szolgáltatói eszköz kizárva.

## Konkrét változás

Négy új fájl, [884 hash](source-manifest.json); mind a 880 szülőforrás változatlan. Az új [store](payload/infra/backend/identity_lifecycle_store.py) és [HTTP-protokoll](payload/infra/backend/identity_lifecycle_http.py) az előző osztályokat bővíti, meglévő fájlt vagy `app.py`-t nem módosít. Az SQL084 csak `infra/db/candidates` alatt van, nincs migrációs runnerbe kötve vagy éles számként lefoglalva.

A saját sessionlista publikus UUID-azonosítókat, időpontokat és current/revoked állapotot ad; nyers cookie, tokenhash, CSRF és más principal sessionje nincs benne. A lista legfeljebb 100, jelenlegi generációhoz/hitelesítési verzióhoz tartozó sort ad. Célzott visszavonás csak saját principal alatt sikerül; idegen vagy ismeretlen session-ID 404. A „többi session” művelet a jelenlegit megtartja; saját aktuális session visszavonásakor cookie-törlés történik. Módosításhoz Origin, session-CSRF és legfeljebb ötpereces friss hitelesítés szükséges.

A jelszócsere saját jelenlegi jelszót és új jelszót kér. Ellenőrzi a korábbi scrypt-/hosszszabályokat, friss hitelesítést és CSRF-et. A DB-trigger növeli a principal `auth_version` értékét és visszavon minden korábbi sessiont, service tokent, valamint a principal függő meghívóit. Az új, sikeres saját session a régi abszolút lejáratot/létrehozási időt örökli; nem hosszabbítja a nyolcórás maximumot. Hibás jelenlegi jelszó nem változtat credentialt. Auditírási hiba a hash-, verzió-, revokáció- és sessionváltozást együtt visszagördíti. A közös KDF-kapu az előző loginokkal azonos PostgreSQL advisory lockot használja.

A meghívó 256 bites, egyszer használatos secret; a DB csak hash-t tárol. A nyers token kizárólag a jogosult létrehozó sikeres válaszában jelenik meg, nem listában, URL-ben vagy auditban. Nincs email-/üzenetküldés. Elfogadás: anonim böngésző, pontos Origin, saját login-challenge-cookie és hozzá tartozó CSRF, új név és jelszó. **Mindig új emberi principal készül**, meglévő név/fiók nem vehető át és nincs automatikus belépés. Névütközés 409, nincs orphan principal és a meghívó felhasználható marad új névvel. Két egyidejű elfogadásból egy sikeres; a másik elutasított vagy újrapróbálható busy választ kap.

A szerep admin/family/guest/support lehet, owner nem. Scope-ot szerveroldali registry old fel; a kliens nem adhat saját installationt vagy tetszőleges erőforrás-határt. A kért action-lista a cél szerepének és a meghívó effektív jogainak részhalmaza. Csak admin célhoz adható explicit wildcard; guest installation-scope sem kaphat. A meghívó `identity.users.manage` joga és minden delegált action/scope érvényessége a teljes delegált időszakot le kell fedje. Az admin nem terjeszkedhet a saját scope-ján/action-listáján vagy érvényességén túl.

A token legfeljebb 15 percig él, a tagságot a létrehozástól számítjuk: 60 másodperc–7 nap, guest/support legfeljebb 1 nap. Ezek a jelölt tudatos korlátai; **tartós admin/family meghívás nincs**. Az elfogadás nem tolja ki a tagság végidejét. Elfogadáskor a meghívó aktív emberi principalját, verzióját és tényleges jelenlegi delegálási jogait ismét ellenőrizzük. Jogvesztés, letiltás, lejárat, visszavonás, jelszóváltozás vagy generációeltérés esetén nincs új account. Létrehozó csak a saját meghívóit listázza/vonja vissza.

Az emberi fiókletiltás friss hitelesítés és installation-scope `identity.users.manage` mellett működik. Tulajdonos, saját principal, gépi principal és más installationhöz is kötött fiók nem tiltható le ezen az API-n. Admin a saját delegálási plafonján túli fiókot sem tilthatja le. Siker: active=false, verziónövelés, session/token/függő meghívó visszavonás és audit együtt. Gépi ingest/poller/safety principal és credential nem módosul.

## HTTP és DB-határ

| Út | Metódus | Művelet |
|---|---|---|
| `/api/auth/sessions` | GET | Saját sessionlista |
| `/api/auth/sessions/revoke` | POST | Egy `session_id`, vagy pontosan `{"others":true}` |
| `/api/auth/password` | POST | `current_password`, `new_password`; saját fiók |
| `/api/auth/invitations` | GET / POST | Saját meghívók / role, scope, actions, duration_seconds |
| `/api/auth/invitations/revoke` | POST | Saját `invitation_id` |
| `/api/auth/invitations/accept` | POST | Anonim challenge; token, username, password |
| `/api/auth/users/disable` | POST | Jogosultság szerint engedett `principal_id` |

Hét új path/nyolc metódusszabály a korábbi öt auth-szabály mellett. Az első request hook visszaadja a választ, a legacy startup/domain hook nem fut. Ismeretlen auth-path, HEAD/OPTIONS és nem deklarált metódus tiltott. A módosító cookie-s kérésekhez pontos HTTPS-origin, CSRF és friss hitelesítés kell; meghívóelfogadás az anonim challenge-et használja. Body JSON, legfeljebb 4096 byte, extra actor/role/principal mező nem válhat saját jogosultsági bizonyítékká. Bearer egyik új auth-végponton sem kap böngészős identitást. GET-nél idegen Origin/same-site vagy cross-site fetch-metadata tiltott. A válasz no-store; busy 429 + Retry-After.

**Új DB-képesség:** a store külön, kötelezően megadott identitásíró kapcsolatot kér; hiánynál nincs fallback. A normál login-kapcsolat nem kapott credential/principal/binding írást. A labor writer INSERT principal/credential/binding/invitation, UPDATE credential-hash, principal active/auth_version és invitation consumed/revoked jogot kap, a korábbi session/audit jogok mellett. Binding-szerepet, meghívó role/action/scope adatát nem módosíthatja, bootstrapot nem érhet el, auditot nem törölhet. A szerepdelegálás és owner-védelem **az alkalmazás hitelesített tranzakciójában** történik; ez nem DB-felhasználónkénti RLS vagy egy kompromittált backend elleni teljes védelem. A writer nem adható a domain/SQL-lab általános kapcsolatának.

A credential-trigger SECURITY DEFINER, rögzített `search_path=pg_catalog`, teljesen minősített táblanevek és PUBLIC EXECUTE nélkül; csak hashváltozáskor fut, caller-supplied SQL nincs. A labor owner postgres, production előtt dedikált, szűk séma-/függvényowner és role-kiosztás szükséges. A no-key principal lockok és a nem várakozó közös lifecycle-kapu a szolgáltatás műveleteit összehangolják. Ez nem teljes terhelés- vagy külső admin-SQL-konkurenciaátvétel.

Sikeres életciklus-audit actor-, action- és módosított principal/invitation/session célt tárol, titok nélkül. Hibás auditbeszúrásnál a módosítás visszagördül. A bemeneti/tiltott kérések teljes tartós auditja és az összes műveleti eredménykapcsolás még nyitott.

## Ellenőrzés és megőrzés

[38 új teszt](test-inventory.json), [152 eset eredménye](candidate-result.json), [napló](candidate-tests.log), [friss restore](restored-result.json). A korábbi 50 session/API-, 40 login- és 24 regressziós eset is sikeres; a restore ugyanazt a 152 esetet ismétli, nem 304 külön teszt. Valódi PostgreSQL/Flask, szintetikus fiókok, belső Docker-hálózat és RAM-adatbázis, publikált port és production mount nélkül. Nincs teljes `app.py`, valódi Gunicorn/WS/edge/browser vagy fizikai safety-próba. A célzott tiltás, scope/delegálás, token-replay/expiry, két párhuzamos elfogadás, owner-védelem, audit rollback, session-IDOR és jelszócsere érvénytelenítése ténylegesen lefutott.

A DB-role elzárás a labor kiosztásának bizonyítéka, nem az éles role-ok módosítása. A korábbi KDF-beállítás és serial benchmark megmarad, új full kapacitásmérést ez a kör nem állít. [Friss állapotfelvétel](preservation.json): eredeti785forrás változatlan, négy jelenlegi konténer healthy/restart0, becsült Energy API működik és fizikai site off. A korábbi auth-alaphoz képest három konténer és a Compose megváltozott: a PROD-LOG-052–055 köztes házbecslés/Shelly/kazángrafikon kiadásai dokumentáltak. Ez az auth-egység nem telepített éles változást. A 152 teszt a korábbi auth-szülőre érvényes; **nem bizonyítja az új éles forrás kompatibilitását**. A labor szintetikus accountjai és tokenjei a RAM-adatbázissal együtt törlődtek.

## Visszaállítás és következő egység

```bash
cd /srv/docker/homecontrol/docs/audit-evidence/identity-development/dev07-lifecycle-20261201
sha256sum -c SHA256SUMS
python3 restore.py --parent /tmp/hc-identity-login-restored-20261201 --destination /tmp/hc-identity-lifecycle-recheck
python3 run_lab.py /tmp/hc-identity-lifecycle-recheck /tmp/hc-identity-lifecycle-recheck-results
```

Új /tmp cél- és eredménykönyvtár, helyi Docker és rögzített image-ek szükségesek, pull nincs. A restore ellenőrzi a [szülőmanifest](parent-source-manifest.json) hash-ét és mind a 880 szülőforrást, majd külön másolja a négy payloadot. A runner minden 884 hash-t ellenőriz és a végén a saját laborját törli. Nincs hardlink vagy éles forrásfelülírás. Hiányzó szülő esetén az [előző restore-lánc](../dev07-login-20261201/README.md) szükséges.

Következő: a jelölt igazítása a dokumentált új éles alaphoz, majd a felülethez szükséges, installationre vetített felhasználói listanézet és az első login/fiók/session UI izolált bekötése. Nincs még általános user directory, szerepmódosítás, újraaktiválás, fióktörlés, admin-jelszóreset, ownership transfer vagy recovery. Ezek nem helyettesíthetők az owner-bootstrap újranyitásával. Teljes resource/HTTP/WS/SSE/Context/projekció, régi mower superuser/static-átfedés, HTTPS/proxy/direct-backend, tényleges Gunicorn/worker/fizikai safety, külső generáció/restore/rollback és külön kiadási átvétel továbbra szükséges. [Státusz](status.json), [34 részleges termékelfogadási pont](acceptance-matrix.json): teljesként egyik sincs lezárva, `release_ready=false`.

Ellenőrzött elsődleges leírások: [PostgreSQL16 UUID](https://www.postgresql.org/docs/16/functions-uuid.html), [CREATE FUNCTION és SECURITY DEFINER](https://www.postgresql.org/docs/16/sql-createfunction.html), [OWASP Authorization](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html). Ezek tervezési támpontok, nem tanúsítványok.

Az új teljes frontend forrását a [végleges kazánmérő-kiadás](../../../../maintenance/boiler-final-labels-20261201/README.md), a backend overlayt a [kazángrafikon-csomag](../../../../maintenance/boiler-play-chart-20261201/README.md) rögzíti. Ezek korábbi kiadásait nem írjuk felül az auth-szülő régebbi forrásával.
