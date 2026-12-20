# EN-03 – hozzáfűzött árverziótár és elszámolási időszak választása

2026-12-02, PROD-LOG-071. **Izolált fejlesztés, nincs élesítve.** A korábbi tarifa-/költségmodul két fájlja változatlan hash-sel átvett; három új fájl a tároló, valódi PostgreSQL-teszt és telepítetlen SQL. Az auditban a korábbi tarifa-alap külön PROD-LOG-070 azonosítót kapott, mert párhuzamos kazánfunkció-bejegyzés is PROD-LOG-069 lett. A már lezárt tarifa-alap csomag eredeti69-es címe történeti, nem módosult.

## Működés

- Szerződésenként monoton revízió, előző revízió, normalizált teljes tarifasnapshot, tartalom-SHA256, pontos időszak, szerveroldali aktor/indok, kérés-UUID és DB-időpont. Ez konfigurált ár, nem igazolt szolgáltatói szerződés. Actor-hitelesítés a későbbi szerveradapter feladata, nem új jogosultságrendszer.
- CAS-ellenőrzés és szerződésenkénti tranzakciós advisory lock: két párhuzamos első mentésből egy sikerül; azonos UUID és azonos tartalom idempotens. Eltérő tartalom/aktor/indok ugyanazzal az UUID-val konfliktus. Régebbi kérés újraküldése későbbi revízió után is a saját eredeti nyugtáját adja.
- Új kapcsolat, autocommit=False, explicit READ COMMITTED író tranzakció, 1,5s lock-timeout és 5s statement-timeout; commit-hibánál rollback és garantált kapcsolatlezárás. A factory új psycopg dict_row kapcsolatot adjon, aktív/reused tranzakciót nem fogad el. DB-kiesést vagy lock-timeoutot nem fed el sikernek.
- Tábla elsődleges/egyedi kulccsal és metadata/JSON-azonossági CHECK-ekkel. UPDATE/DELETE/TRUNCATE tiltott statement triggerrel, PUBLIC táblajog és függvényvégrehajtás visszavonva. Explicit nem tulajdonos szerepkörnek csak SELECT/INSERT kell. A SQL nem validálja a teljes tarifadokumentum üzleti tartalmát vagy annak SHA-ját; az alkalmazás mentéskor teljes validálást, minden olvasáskor új validálást és hash-/metadata-ellenőrzést végez. Hibás tárolt sorból nem számol.
- A resolver **a teljes, pontosan egyező elszámolási időszakot** választja. Nincs aktuális időből kitalált időszak, legfrissebb ár automatikus kiválasztása vagy részidőszaki arányosítás. Több javított változatnál explicit revízió kell, opcionális elvárt SHA-val. Nem létező/részleges időszak404, többértelmű verzió409.
- A `estimate` a konkrét tárolt revízióból számol, visszaadja a revízió/hash/kérés/idő referenciáját. A snapshot hash-e egyezik a számítás tarifahash-ével. A régi időszak nettó számítása a későbbi bruttós snapshot után is reprodukálható. Más időszakokra érvényes szaldó és bruttó egymás mellett tárolható. Átfedő javítások megengedettek, feloldásuk explicit választás; nincs aktivált verziót kijelölő tábla.
- Előzmények legfeljebb100-as, csökkenő revíziós lapozással. A számítás eredményét ez a modul még nem tárolja; a hívó később a teljes eredményt és snapshot_ref-et együtt őrizheti meg.

## Bizonyíték és reprodukció

**74 sikeres teszt, 0 hiba, 0 kihagyás**, ebből47 korábbi kalkulátorteszt és27 új tároló/PG-integrációs teszt. [Végleges eredmény](checks-final/result.json), [napló](checks-final/tests.log). A végleges ötfájlos payload hash alapján új `/tmp` könyvtárra visszaállítva.

Valódi, eldobható PostgreSQL16, tmpfs, belső Docker-hálózat; nincs éles DSN/env, hostport vagy adatbáziskapcsolat. Rögzített meglévő PG/backend image-ek, nem tulajdonos writer és külön read-only reader. A labor végül eltávolítva. Eredeti785forrás és négy éles alkalmazáskonténer a labor előtt/után egyezik; a futás elején ténylegesen látott backend már a külön kazán-grafikon kiadásd27be43c… image-e volt, ezt a labor nem cserélte. A tesztkonténer a rögzített fe4f64b1… backend image Python/psycopg környezetét használta, explicit candidate modulmounttal; nem új kiadási image-átvétel.

Próbák: normál mentés/olvasás/proveniencia, idempotencia és kéréskulcs-ütközés, régi kérés ismétlése, CAS/párhuzamosság, namespace, pontos időszak/offset, többértelmű verzió és hashpin, történeti eredmény módváltás után, diszjunkt jövőbeli bruttós időszak, lapozás, actor/input validálás, autocommit/reused kapcsolat elutasítása, reader írásjog hiánya, runtime nem owner/minimális jog, owner mutáció elleni trigger, tárolt hash korrupció, DB metadata CHECK, valódi lock-timeout és valódi deferred triggerrel kiváltott commit-hiba.

Az első74tesztes futás sikeres volt, de a commit-hibánál psycopg kapcsolatlezárási ResourceWarning jelentkezett. A végleges tranzakciókezelő finally ágon is lezárja a kapcsolatot; az új próba ezt explicit ellenőrzi. A végleges futás figyelmeztetés nélkül sikeres.

```sh
python3 -B docs/audit-evidence/energy-development/tariff-store-20261202/restore.py --output /tmp/hc-tariff-store-new
python3 -B docs/audit-evidence/energy-development/tariff-store-20261202/run_checks.py --payload /tmp/hc-tariff-store-new --output /tmp/hc-tariff-store-checks-new
```

A két célkönyvtár új legyen. A második parancs Docker-hozzáférést és a rögzített helyi image-eket igényli. Új erőforrásigényes futás előtt legyen kapacitás; ennél a futásnál26GB elérhető RAM/70GB tárhely volt. A payload-manifest és SHA256SUMS megőrzi a tesztelt tartalmat.

## Következő

P1-adapter, amely megőrzi a mérési/óra-/proveniencia-/lefedettségi határokat, majd a szerver megbízható DB/actor bekötése, tarifaeditor és olvasó becslési API/UI. A jelenlegi tényleges szaldós szerződés díjai, pontos időszaka és a jövőbeli bruttóváltás dátuma/szabályai továbbra is hiányoznak; nincs beállított éles tarifa vagy implicit ár. Nincs éles migráció, route-regisztráció, becslés automatikus tárolása, eszközvezérlés vagy fizikai site-aktiválás. EN-03/EN-08 teljes lezárása nincs.
