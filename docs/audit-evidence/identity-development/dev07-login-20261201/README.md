# DEV-07 – Izolált credential, login és helyi owner-bootstrap

A [session/API-kapu előző egységére](../dev07-session-gate-20261201/README.md) elkészült a tényleges jelszóellenőrzés és a böngészős belépési protokoll: **40 új teszt + a korábbi 74 = 114 egyedi sikeres eset**, friss restore-ról is. Külön /tmp jelölt; **nincs éles auth, account, DB-migráció vagy deploy**. G01/G02 és a teljes auth-release nyitott, Grott halasztott.

## Elkészült működés

Öt új fájl és egy korábbi jelöltfájl módosítása, [880 forráshash](source-manifest.json). A production-források nem íródtak felül. A korábbi `identity_http.py` opcionális, pontos auth-diszpécsert fogad; ennek hiányában az előző 50 auth-teszt változatlanul fut. `app.py` nincs módosítva vagy bekötve.

- [LoginStore](payload/infra/backend/identity_login_store.py): explicit `scrypt:32768:8:3` hash, egyedi só; nincs plaintext jelszó. ASCII, normalizált 3–64 karakteres login-név; jelszó 15–128 karakter, legfeljebb 512 UTF-8 byte, Unicode-jelszó megengedett. A rövid/túl hosszú/hibás Unicode input tiltott. A jelszóváltoztatás, meghívás, kiszivárgott jelszavak tiltólistája és recovery még nincs ebben az egységben.
- Öt [auth-útvonal](payload/infra/backend/identity_login_http.py), a legelső request hookon belül kezelve, a legacy startup/capacitás/domain hookok előtt. Nincs általános public-prefix: ismeretlen auth-path és nem deklarált HEAD/OPTIONS/metódus tiltott. HTTPS és rögzített Host/origin kell; forwarded fejlécek nem adnak TLS-t, actort vagy rate-limit-forrást. A teszt WSGI-környezetet használ, nem valós TLS-edge-et.
- Belépési challenge: külön 256 bites HttpOnly cookie és külön CSRF, a DB-ben csak hash-ek, generáció és ötpereces lejárat. Egy helyes cookie+CSRF pár egyetlen jelszópróbára használható, sikertelen jelszó után is elfogy. A token nem szerepel URL-ben. Origin/JSON/méretellenőrzés előzi meg a credential-feloldást.
- Sikeres login: új opaque session és CSRF; a korábban beküldött session-cookie visszavonása, új `__Host-hc_session` Secure/HttpOnly/SameSite=Strict cookie. A session-CSRF HMAC-ként származik a 256 bites HttpOnly session secretből; a DB csak ennek hash-ét tárolja. Így a saját session státusza oldalújratöltés után is visszaadja a CSRF-et. A korábbi véletlen-CSRF labor-session nem kap automatikus protokollkonverziót.
- Saját session lekérése és CSRF-es logout; a másik store-példány azonnal látja a visszavonást. Újrahitelesítés ugyanazon principal jelszavával, CSRF+Origin mellett: új cookie/CSRF, régi session visszavonva; **a korábbi abszolút lejárat és létrehozás ideje megmarad**, tehát a nyolcórás maximum nem tolódik ki.
- Ismeretlen felhasználó, hibás jelszó és letiltott principal azonos 401/`invalid_credentials` választ kap; mindhárom jelszóellenőrzési költségű útvonalon halad. A dummy hash nem account. Hibás tárolt hash, store- vagy auditírási hiba nem ad sessiont. Login és bootstrap auditja a session-/owner-létrehozással egy tranzakcióban van; audit-hibánál a teljes módosítás visszagördül.
- Service bearer token egyik auth-végponton sem válhat emberi sessionné. A kliens nem választhat principal ID-t, szerepet vagy installationt; a login extra mezői tiltottak. Credentialhez véletlenül társított service principal jelszóval sem léphet be böngészőként.

## HTTP-szerződés a későbbi UI-hoz

| Út | Kérés | Válasz és korlát |
|---|---|---|
| POST `/api/auth/challenge` | JSON `{}`, pontos Origin | `login_csrf`, 300 s; külön `__Host-hc_login` cookie |
| POST `/api/auth/login` | JSON `username`, `password`; challenge-cookie és `X-HC-Login-CSRF`, pontos Origin | új session-cookie és session-`csrf`; challenge-cookie törlése |
| GET `/api/auth/session` | saját session-cookie | saját principal/kind/fresh és CSRF; idegen Origin/same-site vagy cross-site fetch-metadata tiltott, CORS nincs |
| POST `/api/auth/reauthenticate` | JSON `password`, saját cookie+`X-HC-CSRF`, pontos Origin | új session/CSRF; abszolút deadline változatlan |
| POST `/api/auth/logout` | JSON `{}`, saját cookie+`X-HC-CSRF`, pontos Origin | session visszavonva, cookie törölve |

Minden auth-POST JSON, legfeljebb 4096 byte. A válaszok `Cache-Control: no-store`; hiba esetén 400/401/403/413/415/429/503. A 429 válasz `Retry-After` értéke foglalt KDF-nél 1, limitnél konzervatívan 300 másodperc. Böngészőn kívül birtokolt raw token ugyanúgy hozzáférési secret; a fix Origin nem helyettesíti a tokent vagy a HTTPS-t.

## Közös korlátozás és mérés

A limit PostgreSQL-tábla és DB-idő alapján közös, nem workerfolyamatonkénti szótár. Ötpereces ablakonként login: globális 20, szerver által látott forrás 10, normalizált név 5; a sikeres próbák is számítanak. Challenge: globális 120, forrás 20. A táblában a név/IP helyett kulcshash van; lejárt challenge/rate sorok korlátos adagokban törlődnek. Ezek **kiinduló, éles terheléssel még nem kalibrált küszöbök**, NAT-os többfelhasználós használatot is külön át kell venni.

KDF előtt nem várakozó PostgreSQL transaction advisory lock enged egyszerre egy ellenőrzést. Kapcsolat- vagy folyamathalálkor a lock felszabadul, nincs lejáratlan memóriabeli lease. Valódi külön DB-kapcsolattal igazolt a foglalt kapu és a felszabadulás; külön Python-folyamat is a közös login-limitbe ütközik. Ez **nem tényleges Gunicorn/edge terheléspróba**, nem teljes DoS-átvétel vagy connection-pool méretezés.

A [10 mintás soros KDF-mérés](password-benchmark.json) 1 CPU/512 MiB korlátú, hálózat nélküli, rögzített backend-image-ben történt. Werkzeug 3.1.9; ellenőrzési medián 0,263879 s, maximum 0,269122 s; teljes folyamat peak RSS 72 596 KiB, KDF előtti peak 39 672 KiB, növekmény 32 924 KiB. Ez szintetikus mérés, nem éles belépési SLO vagy teljes runtime-kapacitás. A [mérőprogram](benchmark_password.py) nem ér el adatbázist, nem használ valódi jelszót.

## Helyi első tulajdonos

A [CLI-jelölt](payload/scripts/identity_bootstrap.py) **nem HTTP-végpont**, külön privilegizált operátori DB-kapcsolatot igényel. A runtime role nem olvashatja/módosíthatja a bootstrap táblát, nem írhat credential/principal/binding sorokat.

A `prepare` új, kizárólagosan létrehozott 0600 fájlba ír egy 15 perces, installationhöz és külső generációhoz kötött tokent; a DB-ben csak hash van. DSN és generáció szintén saját tulajdonú, privát, reguláris fájlból olvasandó, symlink tiltott. Nincs secret argumentum vagy token/jelszó a JSON-kimenetben. A `complete` jelszót kétszer kér a terminálban. CLI-t ebben a körben **csak laborban futtattunk**; nincs kiadott éles bootstrap-parancs.

A complete atomikusan ellenőrzi a tokent, a lejáratot és azt, hogy nincs korábbi owner; majd principal/credential/installation-scope owner-kötést és auditot hoz létre, a tokent elfogyasztja. Két egyidejű complete közül pontosan egy hoz létre ownert. Inaktív owner vagy elfogyasztott token nem nyit új bootstrap-utat. A lejárt, el nem fogyasztott kérelmet csak helyi operátor készítheti újra. Audit-hibánál owner és tokenfogyasztás is visszagördül.

A tokenfájl előállítása és a DB nem közös fájlrendszer-tranzakció: prepare utáni fájlírási hiba elveszett, lejáratig pending tokent hagyhat; nincs titokszivárgás vagy owner-fallback. A privát elfogyasztott tokenfájl megmarad, DB-ből újrahasználni nem lehet. A teljes recovery/operátori cleanup és production jogosultságkiosztás külön feladat.

## Bizonyíték és visszaállítás

[40 új teszt leltára](test-inventory.json), [114 teszt első végleges futása](candidate-result.json), [tesztnapló](candidate-tests.log), [friss restore-próba](restored-result.json), [megőrzés](preservation.json). A meglévő 50 auth és 24 regressziós eset is sikeres. A restore ismét ugyanaz a 114 eset, nem 228 külön teszt. A csomag saját runnerje minden 880 hash-t ellenőriz és friss, belső Docker-hálózatos, RAM-beli PG-labort használ; publikált port és production mount nincs. A végén a saját labor törlődik.

Az SQL `083_identity_login.sql` csak `infra/db/candidates` alatt van; a 082/083 számok nem éles migrációs foglalások. Nincs production runnerbe kötve. A laborban runtime/ingest/SQL tesztszerepek igazolják a jogosultsági elzárást; **ez nem az éles DB-role-ok átvétele**. A forráscsomag nem tartalmaz valódi accountot, jelszót, DSN-t, cookie-t vagy tokent. A tesztfájlban lévő jelszavak kizárólag eldobható, szintetikus fixture-ök.

```bash
cd /srv/docker/homecontrol/docs/audit-evidence/identity-development/dev07-login-20261201
sha256sum -c SHA256SUMS
python3 restore.py --parent /tmp/hc-identity-session-restored-20261201 --destination /tmp/hc-identity-login-recheck
python3 run_lab.py /tmp/hc-identity-login-recheck /tmp/hc-identity-login-recheck-results
```

A cél és az eredménykönyvtár új, /tmp alatti út; helyi Docker és a rögzített két image kell, pull nincs. A restore a [szülőmanifest](parent-source-manifest.json) hash-ét és mind a 875 szülőforrást is ellenőrzi, majd az öt új és egy módosított fájlt külön payloadból másolja. A szülő hiányában az [előző csomag restore-lánca](../dev07-session-gate-20261201/README.md) szükséges. Nincs hardlink vagy production-felülírás.

## Következő kapuk

Fiók-/jelszóváltoztatás, meghívás és delegálás, saját sessionlista/visszavonás; ezeknél owner-védelem és auth-verzió/session-visszavonás egy tranzakcióban. Ezután belépési UI és teljes alkalmazásbekötés: minden resource/HTTP/WS/SSE/Context/projekció, régi mower superuser/static-átfedés rendezése, tényleges Gunicorn/worker/fizikai safety-folytonosság. HTTPS/direct-backend/proxyhatár, recovery és DB-restore/generáció/rollback továbbra nyitott. A generáció itt kötelező külső bemenet, éles előállítása és restore-rotációja nincs megvalósítva.

A 34 termékelfogadási pont közül teljesként továbbra sincs lezárt sor; [részleges izolált bizonyíték](acceptance-matrix.json), [státusz](status.json). A kliens előtti bemeneti hibák nem mind kapnak tartós auditbejegyzést; a teljes audit/eredmény-/eseménykapcsolás még nyitott. Kiadási csomag, TLS/UI és teljes domainátvétel nélkül `release_ready=false`; az éles HC hozzáférése változatlan.

Az implementációhoz ellenőrzött elsődleges leírások: [Werkzeug jelszóhash](https://werkzeug.palletsprojects.com/en/stable/utils/#werkzeug.security.generate_password_hash), [OWASP Authentication](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html), [OWASP CSRF](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html). Ezek tervezési támpontok; nem tanúsítják a jelöltet.
