# DEV-07 – Közös azonosítás és jogosultsági határ

## Hatókör és jelenlegi bizonyíték

Ez végrehajtható tervezési csomag, nem bekötött auth-rendszer. A felhasználó a DEV-07 folytatását kérte: előbb útvonalleltár, emberi/gépi szerepek és első API-határ, utána külön implementációs és kiadási egység. G01/G02 ettől nem zárható le. Grott a korábbi felhasználói döntés szerint halasztott, szolgáltatói adminnal vagy új hardverrel itt nem számolunk.

A leltár az éles backend-image 18 fájljával és az éles frontend Nginx-konfigurációjával hash szerint egyező forrásra épül. **193 deklarált bejegyzés, 196 explicit metódusszabály, három WebSocket.** A szám tartalmazza a Flask automatikus statikus útvonalát; az explicit metódusok mellett HEAD/OPTIONS is keletkezik. A szolgáltatásmentes Flask-rekonstrukció 193 rule-t, 105 HEAD- és 193 OPTIONS-bejegyzést ad. Ez nem a ténylegesen futó HC `url_map` lekérése vagy a HC alkalmazás importja; feltételes regisztráció és teljes runtime-egyezés külön integrációs kapu.

Minden deklarált metódusszabályhoz készült jogosultsági követelményjavaslat. A 19 jelölt dispatch/projekciós esetnél további domainfeloldás szükséges: egy dinamikus `<action>`, parancspayload vagy Context-szekció nem jogosíthatja fel saját magát. A JSON/CSV **nem telepített policy**. Új vagy fel nem ismert útvonalhoz nincs megengedő alapértelmezés. A szerveroldali, kérésenkénti ellenőrzés és az alapértelmezett tiltás az [OWASP Authorization](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html) ajánlásával egyezik.

## Meglévő védelmek és hiányok

- Az `app.py` globális request hookjai kapacitást, háttérfolyamat-indulást és mérést kezelnek; nincs közös emberi principal/membership határ.
- A mower útvonalai helyenként ellenőrzik az Origint, kezelői auth-ot és natív műveleti feltételeket, de az alkalmazás `MowerOperatorAuth(superuser=True)` példányt ad át. A `authenticated()` itt igazra tér vissza: ez nem tényleges böngészős belépés. A remote rover token ettől külön gépi hozzáférés, nem HC-felhasználói identitás.
- A hálózati credential-mentés Origin- és méretellenőrzése meglévő részvédelem, nem személyazonosítás. A restart-allowlist, hostops peer-UID, SQL read-only szerep, firmware-session/hash/állapotgép és release-policy szintén külön védelmi rétegek; egyik sem lesz kiváltva egy owner szereppel.
- A három WS: mower kézi vezérlés, irrigation pump-current és Xiaomi live. A Context events SSE és az AI stream hosszú HTTP-kapcsolat; a jogosultság nem merülhet ki a kezdeti GET-ben.
- A GET `/api/mower/v3/motor-test/reconcile` tartós művelet egyeztetését hívja. A terv ezt `mower.configure` követelményhez köti, nem egyszerű megtekintéshez. Cél a külön POST+CSRF átmenet, meglévő UI/firmware-kompatibilitással.
- A Flask alapértelmezett `/static/<path:filename>` és az alkalmazás saját `/static/<path:path>` útja azonos URL-alakra illeszkedik. A rekonstrukcióban a framework handler kapja a `/static/admin.js` kérést. Ez runtime-ellenőrzést és rendezést igényel; a saját handler 410 ágára nem építünk védelmet. A tervezett release a backend alapértelmezett statikus kiszolgálását kikapcsolja, az engedélyezett frontend login/asset fájlokat az Nginx szolgálja ki. A Flask automatikus regisztrációját a [hivatalos API](https://flask.palletsprojects.com/en/stable/api/#flask.Flask) is leírja.

Nincs éles tiltási/vezérlési próbálgatás vagy sérülékenységkihasználás. A megállapítások forrás-, image- és izolált regisztrációs bizonyítékok.

## Emberi és gépi principal

Helyi `installation` UUID és helyi identitástár; központi felhő nem szükséges. A principal típusa `human` vagy `service`, állapota aktív/letiltott, külön hitelesítési verzióval. A membership, szerepkötés és erőforrás-hozzárendelés szerveroldali adat. A kliens küldte actor/role/principal/scope mező nem hiteles állítás.

| Szerep | Tervezett feladat | Kötelező korlát |
|---|---|---|
| owner | Telepítés, meghívások, identitás, adminisztráció és tulajdonosváltás | Friss hitelesítés és domainvédelmek kötelezők; nincs általános fizikai superuser-kivétel. |
| admin | Delegált rendszer-, integráció-, backup- és eszközadminisztráció | Nem hozhat létre ownert, nem módosíthat owner credentialt/membershipet, nem adhat saját delegálási plafonján túli jogot. |
| family | Jóváhagyott napi megtekintés és vezérlés | Explicit helyiség/eszköz-kötés; összesített adathoz külön telepítési jog/projekció. |
| guest | Kijelölt megtekintések | Eszközre szűkített és lejáró kötés; nincs admin/SQL/firmware/hostjog. |
| support | Tulajdonos által engedett diagnosztika | Emberi fiók, lejárat, kijelölt scope; secretértékek nem olvashatók. |
| service principal | Meghatározott gépi műveletek | Nincs emberi szerepöröklés vagy alapjog; külön, konkrét operation/resource grant és visszavonható token. |

A részletes javaslat az [identity-contract.json](identity-contract.json). A permission-lista név szerint zárt, nem role-nevek alapján ad korlátlan wildcardot. Az owner/admin grant sem kerülheti meg az interlockot, firmware-állapotot, release-tiltást, eszközengedélylistát vagy a mérési eredet/idő kapuját.

Erőforrást a szerver old fel: entity→device→installation, meter ID, zóna, konfigurált mower/robot kötés, note vagy job/request tulajdonosa. A path/payload azonosítójának létezése nem hozzáférési bizonyíték. Régi művelet owner hiányánál nincs kitalált tulajdonos: adminisztratív/legacy megosztási szabály kell, nem az első lekérdező tulajdonjoga. SQL továbbra is privilegizált adatlekérdezés; a read-only DB nem védi meg önmagában más felhasználók adatait.

## Munkamenet és titkok – konkrét javaslat

A böngésző 256 bites véletlen, jelentés nélküli sessionazonosítót kap; szerep és engedély nincs a cookie-ban. A szerveren tokenhash, principal, credential-verzió, létrehozás/utolsó aktivitás, lejárat és visszavonás van. PostgreSQL-tárat használunk, nem workerfolyamatonkénti memóriaszótárt. Ezzel több Gunicorn worker és restart után is közös a visszavonás. A szerveroldali állapot és lejárat alapját az [OWASP Session Management](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html) foglalja össze.

Kiinduló, implementációban mérendő szabály: 30 perc inaktivitás, 8 óra abszolút lejárat; restart/shutdown, credential, firmware és identitásművelet előtt legfeljebb 5 perces friss hitelesítés. Logout, jelszó-/szerepváltozás és admin visszavonás a következő HTTP-döntésnél érvényesüljön. A scope-cache legfeljebb revízióhoz kötött lehet, nem egy korábban aláírt szerep végleges elfogadása.

Cookie-javaslat: `__Host-hc_session`, `Secure`, `HttpOnly`, `SameSite=Strict`, `Path=/`, Domain nélkül. Éles böngészős auth előtt működő HTTPS-origin és ellenőrzött proxy/direct-backend határ kell. **A mostani HTTP-s működést nem állítjuk át**, és nem készül automatikus Secure-cookie/HTTP downgrade. A forwarded fejléceket a közvetlenül elérhető backend nem fogadhatja el hiteles TLS-/személyazonossági bizonyítéknak. Cookie- és CSRF-szempontok: [Flask Security](https://flask.palletsprojects.com/en/stable/web-security/).

Jelszóhash-javaslat a meglévő Werkzeug használatával: explicit `scrypt:32768:8:3`, egyedi sóval. Ez az [OWASP scrypt](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html) egyik felsorolt paraméterváltozata; release előtt az aktuális lockkal CPU/memória és párhuzamos login-terhelés mérendő. Nincs plaintext jelszó vagy közös adminjelszó a konfigurációban. A login-próbák és drága KDF-kapacitás több worker között is korlátos; hibaüzenet nem árulja el, létezik-e a név.

Minden cookie-auth állapotmódosítás sessionhöz kötött CSRF-tokent és pontos Origin-ellenőrzést igényel. Login-CSRF ellen rövid életű anonim challenge + Origin-ellenőrzés szükséges. A SameSite önmagában nem CSRF-rendszer. A régi GET reconcile nem kaphat általános „safe method” kivételt.

A service bearer token külön namespace, 256 bites véletlen secret, tárolt hash, lejárat/verzió és konkrét grant. Nem használható böngészős sessionként. A meglévő MQTT/HA/rover credentialök ettől elkülönülnek; nem változtatjuk meg és nem emeljük az ismeretlen P1 publisher-auth eredetet measured/authenticated állítássá.

## Első implementációs egység és későbbi teljes határ

**Az első egység izolált labor:** principal/session-tár, `RequestActor`, token/cookie-feloldás, CSRF, zárt action-katalógus és kérés előtti guard. Konkrét első vertikális szelet: `/api/admin/*`, `/api/debug/network/credentials/<target_id>` és `/api/sql-lab/*`. Ezeknél anon→401, rossz scope→403/objektumelfedő404, lejárt session→401, auth-tárhiba→503. Tiltott kérésből nem lehet DB-/hostops-/MQTT-művelet. A domainhibák eddigi státuszai megmaradnak a jogosultsági kapu után.

A login/session/logout és saját sessionkezelés új, megnevezett auth-utakat kap; ezek nincsenek a jelenlegi 196 szabály között. A régi mower login/status adaptere a közös actorból dolgozzon, a `superuser=True` wiring megszűnjön. Egyetlen régi cookie vagy gépi rover token sem adhat általános adminjogot.

A részleges vertikális szelet **nem G01-lezárás és nem „védett termék” kiadás**. Éles teljes auth-release előtt minden HTTP/WS/SSE útvonalhoz végleges követelmény, erőforrás-feloldó és tényleges runtime `url_map` egyezés kell. HEAD a megfelelő GET jogát örökli; OPTIONS nem általános auth-bypass. Az előzetes public allowlist a minimális root/liveness; az új login/challenge/session protokoll kifejezett kivételeit külön hozzá kell adni. `/health`, ready/workers részletes válaszai infrastruktúra-hozzáférést kapjanak, a frontend nyilvános health-proxyja ne szivárogtasson belső adatot.

Az auth-kapu a jogosulatlan kérés által kiváltott lazy workerindulás és hosszú request-erőforrásfoglalás elé kerüljön. Egészségellenőrzés, auth-store indulás és tulajdonosi bootstrap nem függhet emberi sessiontől vagy az összes MQTT worker indulásától. Hiányzó séma/tár/kulcs nem válhat nyílt API-vá vagy owner fallbackká.

## Hosszú kapcsolatok és gépi folytonosság

WS: handshake-kor actor, Origin, pontos subprotocol és device/action scope; vezérléskor minden üzenetnél érvényes grant és lejárat. Visszavonás/kapcsolatvesztés leállítja a mower-relayt a meglévő lease/watchdog szerződésén belül. Adat-WS/SSE kapcsolatnál legfeljebb 5 másodperces hitelesítési heartbeat, scope-vesztéskor kapcsolatbontás és a sorban álló tiltott adat eldobása. A későbbi elfogadásnak igazolnia kell a tényleges időkorlátokat; ezek most nem mért runtime-tulajdonságok. [OWASP WebSocket Security](https://cheatsheetseries.owasp.org/cheatsheets/WebSocket_Security_Cheat_Sheet.html).

Context-cache belső, megosztott eredménye után actor szerinti projekció kell minden lekérésben és eseményben. Admin-cache nem adható nyersen vendégnek; ugyanígy az AI csak az actor számára látható kontextust kapja. Az összesített energy/utility végpontok jelenleg telepítési hatókörűek, nem automatikusan szobára szűrt DTO-k.

Az ingest, Growatt-poller, eszközbridge-ek, watchdog és kötelező biztonsági leállítás nem böngészős sessionnel fut. Emberi logout nem állíthatja le őket. Az automatizmus saját execution-grantet kap; létrehozási és végrehajtási jog külön. A szerző jogvesztése/revokáció az új, mérlegelhető beavatkozásokat tiltsa, az önálló biztonsági megállítás maradjon működőképes. Ehhez külön végrehajtási actor/audit bekötés szükséges.

## Tárolás, audit, bootstrap és restore

Javasolt külön bővítő táblák: `auth_principal`, `auth_user_credential`, `auth_session`, `auth_role_binding`, `auth_service_token`, `auth_invite`, `auth_event`. A migrációszámot a következő implementáció aktuális sémaleltára alapján kell lefoglalni; itt nincs létrehozott SQL vagy schema. Ingest/SQL-lab szerep nem olvashat credential/session/token táblát. Backend csak szükséges jogot kap, audit append-only. Actor, effektív végrehajtó, művelet, cél, döntés, eredmény és korreláció kerül a naplóba; secret, raw cookie/token, jelszó és teljes requestbody nem.

Első owner: külön helyi, egyszer használatos, lejáró bootstrap; atomikus „még nincs owner” feltétel, nem globális távoli superuser-jelszó. Nincs gyári account. Recovery helyi operátori eljárás és naplózott visszavonás, nem bárki által elérhető HTTP-kapu.

DB-restore előtt/után az auth-visszaállási eljárás érvénytelenítse a régi session/service tokeneket és vizsgálja felül a visszahozott membershipet. A generáció/kulcs frissítése nem állhat vissza a régi DB-mentéssel együtt; readiness előtt új, lokálisan előállított generáció kell. Ez külön elfogadási kapu, jelenleg nincs implementálva. Release-rollback nem nyithatja ki észrevétlenül újra a privilegizált API-t; a hozzáférési korlátozásnak a régi runtime mellett is meg kell maradnia.

## Elfogadás és kiadás

A [34 konkrét elfogadási eset](acceptance-cases.json) még **nem futott le**: nincs mögöttük új auth-implementáció. A 12 sikeres teszt a leltározó szintaxis-/alias-/Blueprint-/metódus-/WS-/implicit-static védelmeit teszteli; a kilenc konzisztenciakaput szintén nem nevezzük bejelentkezési tesztnek.

Végrehajtási sorrend:

1. Izolált PG session/principal-tár és a kijelölt három érzékeny API-csoport mockolt külső szolgáltatásokkal; tényleges 401/403/CSRF/revokáció/scopetesztek.
2. Erőforrás-feloldók, 19 dispatch/projekciós eset, teljes route/implicit method/WS/SSE és auth-API coverage; mower adapter és static-overlap rendezés.
3. TLS/direct-backend/proxyhatár, UI login/logout/lejárat/recovery mobilon és desktopon; kétworker-es tartós revokáció, KDF/rate-limit és kapacitásmérés.
4. Valódi izolált HTTP/MQTT/worker és fizikai domainvédelmi kompatibilitás; backup/restore/rollback és bootstrap-próba. A biztonsági elfogadási mátrix minden kötelező sorának tényleges bizonyítéka.
5. Külön konkrét kiadási csomag, mentés, nyugalmi kapu és átállási terv. Éles védelmet csak ennek teljesülésekor állítunk.

Nyitott kiadási előfeltétel tehát a TLS-origin és edgehatár, a tartós séma, a tényleges authorizer és UI, a teljes runtime-regiszter és a gépi/safety folytonosság. Ezek hiánya nem akadálya az első izolált egység implementációjának. Ebben a körben nincs új account, token, DB-, app-, router-, firmware-, broker-, image- vagy éles konfigurációváltozás.
