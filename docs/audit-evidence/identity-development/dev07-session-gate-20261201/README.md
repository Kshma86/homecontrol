# DEV-07 – Izolált principal/session-tár és első API-jogosultsági határ

Az első implementációs egység elkészült: **50 új auth-teszt + 24 meglévő regressziós eset**, valódi PostgreSQL és meglévő Flask-kezelők mellett. Ez izolált fejlesztési jelölt; **nem telepített belépés, nem élesíthető auth-release és nem G01/G02-lezárás**. A [korábbi terv](../dev07-foundation-20261201/IDENTITY_PLAN.md) érvényes; Grott halasztott, szolgáltatói eszköz kizárva.

## Konkrét kód

Hét hozzáadott fájl, a 868 szülőforrás változatlan; [875 hash](source-manifest.json). A [payload](payload/infra/backend/identity_store.py) külön /tmp munkafában állítható vissza, meglévő alkalmazásfájl nem íródott felül.

- `identity_store.py`: PostgreSQL principal, explicit szerep/erőforrás-kötés, hash-elt session és külön service token; 256 bites véletlen azonosítók. Nyers cookie/CSRF/bearer nem kerül táblába vagy bizonyítékba. 30 perc idle, 8 óra abszolút lejárat, 5 perc friss hitelesítési ablak; DB-idő, minden feloldásnál aktív principal/verzió/generáció/lejárat/jogok. Két tárobjektum és önálló Python-folyamat is ugyanazt a sessiont olvassa és a visszavonást látja. Ez nem tényleges Gunicorn-restart próba.
- `identity_http.py`: első request hook, rögzített HTTPS-origin, biztonságos `__Host-hc_session` cookie; cookie-s módosításnál pontos Origin és session-CSRF. Hiányzó session 401, tiltott scope 403, tárolási/audit-hiba 503. Nincs owner fallback. Payload-/header-actor nem hiteles állítás. Auditdöntés a handler előtt, titkok és teljes requestbody nélkül; ez még nem teljes műveleti eredmény- és identitás-életciklusnapló.
- `identity_policy.json` és `identity_slice_rules.json`: a terv zárt action-katalógusa és szerepplafonjai; **21 explicit szabály** az admin-, network-credential- és SQL-csoportban. Service principal nem örököl emberi szerepet; csak explicit, megengedett gépi action/scope érvényes. Ismeretlen route/action/resource tiltott. HEAD a GET kapuján megy át, OPTIONS ebben a laborban tiltott, nincs általános kivétel.
- `identity_resources.py`: szerver által adott registry a konténerhez, hálózati célhoz, eszközhöz, évszakdomainhez és jobhoz. Eltérő installation, ismeretlen cél és owner nélküli/idegen job tiltott. A registry laborban szintetikus; éles domain-store feloldás külön integrációs feladat.
- `infra/db/candidates/082_identity_foundation.sql`: **csak izolált SQL-jelölt**, nem bekötött production migráció. Öt tábla a `hc_identity` sémában: principal, binding, session, service_token, event. Nincs jelszó- vagy invite-tár, sémafrissítési/restore/rollback eljárás. A 082 név nem éles migrációs foglalás; kiadáskor újra egyeztetendő.

**Fontos API-határ:** az `issue_session()` és `issue_service_token()` belső, megbízható hívónak szánt tárolási művelet. Nem ellenőriznek jelszót, nincs hozzájuk HTTP-végpont. A labor szintetikus principaljait a külön admin-kapcsolat készíti. Nincs gyári account, belépési kerülőút vagy éles bootstrap. Friss hitelesítés/kiadás valódi loginból történő bekötése még hiányzik.

## Végrehajtott ellenőrzés

A [tesztleltár](test-inventory.json) 50 új és 24 meglévő esetet tartalmaz. Anonim és vendég végigpróbálja a 21 explicit szabályt; owner mind a 21 meglévő kezelőt eléri a laborban; minden módosító cookie-s szabálynál igazolt a CSRF hiányának tiltása. Külön scope-, expiry-, revokáció-, gépi/emberi namespace-, tokenhash-, Origin-, friss hitelesítés-, job- és fail-closed tesztek. A tiltás még a későbbi startup-spy előtt történik.

A meglévő admin/SQL/network regisztrálók ténylegesen futnak tesztszolgáltatásokkal. Két app.py-ban lévő radiator handler változatlan AST-kiemeléssel regisztrált; **a teljes app.py nem importálódik, nincs production runtime url_map-átvétel**. A hostops/Docker/MQTT helyén spy/fake van. A meglévő restart-allowlist és SQL-szolgáltatáshiba továbbra is érvényesül. Fizikai eszközvezérlési próbát ez nem helyettesít.

A PostgreSQL ténylegesen elkülönített, RAM-beli labor. A szintetikus runtime role nem módosíthat principal/binding táblát, és az event táblán csak INSERT joga van; az ingest/SQL tesztszerepek az auth-táblákat nem olvashatják. **Ez a labor szerepkiosztásának bizonyítéka**, nem az éles role-ok módosítása vagy átvétele. A SQL-jelölt alapból nem oszt runtime jogot; a runner a saját laborrole-jait külön készíti.

Rögzített image-ek és tényleges könyvtárverziók a [candidate eredményben](candidate-result.json). Belső Docker-hálózat, publikált port és production mount nélkül, read-only konténer, eldobott capabilityk, korlátos CPU/memória/pids. A test `/tmp` tmpfs végrehajtható, mert a meglévő backup-fixture ott indít szintetikus CLI-segédeket. Az első noexec-hiba laborbeállítás volt, az alkalmazáskódot nem módosítottuk miatta. A végleges [első futás](candidate-tests.log) és [friss restore futás](restored-tests.log) ugyanazt a 74 egyedi tesztet igazolja, nem 148 külön esetet.

## Visszaállítás és ismétlés

A csomag SHA256SUMS fájlját ellenőrizni kell, a szülőnek a korábbi 868 fájlos manifesttel egyeznie kell. A cél és az eredménykönyvtár új, /tmp alatti út legyen. A runner minden 875 forrás hash-ét ellenőrzi és a végén eltávolítja saját laborját; helyi Docker-hozzáférés és a rögzített két image szükséges, nincs image-pull.

```bash
cd /srv/docker/homecontrol/docs/audit-evidence/identity-development/dev07-session-gate-20261201
sha256sum -c SHA256SUMS
python3 restore.py --parent /tmp/hc-utility-periods-restored-20261201 --destination /tmp/hc-identity-recheck
python3 run_lab.py /tmp/hc-identity-recheck /tmp/hc-identity-recheck-results
```

Ha a szülő scratch már nincs meg, a korábbi [Utility-csomag](../../energy-development/utility-period-boundaries-20261201/README.md) restore-lánca szükséges. A csomag nem támaszkodik hardlinkre vagy produkciós forrásfelülírásra. Az `ops/preserve_probe.py` a végrehajtott, rögzített helyi megőrzési ellenőrzés archivált eszköze; nem deploy helper.

## Nyitott következő egységek

1. Jelszó-/credential-tár, ellenőrzött login és anonim challenge/login-CSRF, lokális egyszeri owner-bootstrap, meghívás, logout/saját sessionkezelés és friss újrahitelesítés. KDF/rate-limit több worker között és kapacitásmérés. A jelenlegi belső tokenkiadást nem szabad közvetlen HTTP-payloadra kötni.
2. Production domain-erőforrások és az összes HTTP/WS/SSE/Context/projekció jogosultsági bekötése; mower superuser wiring és static-átfedés rendezése. Identitáskezelésnél admin delegálási plafon/owner-védelem külön végrehajtandó; jelenleg nincs ilyen HTTP-művelet.
3. HTTPS/direct-backend/proxyhatár, UI és tényleges Gunicorn/WS/worker/safety folytonossági próba. A labor nem igazol éles TLS-t vagy MQTT-kiesésmentességet.
4. Recovery, külső generáció-életciklus és DB-restore/rollback. A generációváltás elutasítását teszteltük; a DB-től független friss generáció előállítása és readiness-kapcsolata még nincs implementálva. Session/role visszaállásból eredő jogosultság-visszahozás teljes kezelése nyitott.

A [34 tervbeli elfogadási pont](acceptance-matrix.json) kapott részleges laborteszt-hivatkozást, ahol releváns. **Egyik sem lett teljes termékelfogadásként lezárva.** Nincs kiadási/deploy parancs. [Megőrzés](preservation.json): négy éles konténer healthy/restart0 és ID-változatlan, Compose és eredeti 785 forrás változatlan, becsült Energy API működik, fizikai site off.
