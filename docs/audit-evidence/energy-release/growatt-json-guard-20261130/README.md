# Első kis kiadásjelölt – Growatt JSON-védelem

2026-11-30. [PROD-LOG-018](../../../../HC_PRODUCT_READINESS_AUDIT.md#prod-log-018).

**Élesítve 2026-11-30-án 14:36-kor (Europe/Budapest). A kezdeti, három ciklusos átvétel 14:38-kor sikeres.** A felhasználó engedélyére és saját sudo-termináljából futtatott helperrel megtörtént a kizárólagos pollerfrissítés; az agent függetlenül ellenőrizte az új image-/forráshash-t, health/ready állapotot, három 60 s-os publikálást és az API-n a harmadik ciklus utáni tárolási időt. Restart 0, más konténer nem változott. A következő napig tartó megfigyelés még nyitott; élő rollbackre nem volt szükség. [Kiadási nyugta](../growatt-json-guard-20261130-execution/deployment-receipt.json), [kezdeti átvétel](../growatt-json-guard-20261130-execution/initial-acceptance.json), [PROD-LOG-020](../../../../HC_PRODUCT_READINESS_AUDIT.md#prod-log-020).

## Hatókör és eredmény

Kizárólag a `homecontrol-ha-growatt-poller` egyetlen Python-fájljának javítása kerül az új image-be. A nem véges szenzorérték kimarad, a többi mérés megmarad; hibás meta nem vihet NaN/Infinity értéket a JSON-ba. A HA-megfigyelési idő nem lesz fizikai mérésidő. Nincs új Energy-adatbázis, frontend, backend, firmware vagy vezérlés. [Fejlesztési előzmény](../../energy-development/dev06-pv-wire-20261130/README.md).

| Ellenőrzés | Eredmény |
|---|---|
| Futó poller forrása ↔ auditált kiinduló forrás | SHA-256 egyezik |
| Új image-ben lévő `/app/ha_growatt_poller.py` | 25 teszt sikeres |
| Régi image a jelölt előtt / után | 18 / 18 teszt sikeres |
| Kiadási ellenőrző negatív esetei | 4 teszt sikeres |
| Image-konfiguráció, függőségek, requirements | Változatlan; egy új COPY-réteg |
| Compose jelölt / visszaállítás | Kizárólag a kijelölt szolgáltatás image-mezője változik / az eredeti modell áll vissza |
| Teljes Compose env-feloldás és futó környezettel összevetés | **Sikeres**, a felhasználó által bemásolt root preflight-kimenet szerint |
| Éles átállás / élő rollback | Átállás sikeres, kezdeti átvétel sikeres / élő rollback nem történt |

Az image-próbák hálózat nélkül, read-only fájlrendszerrel, 256 MB RAM / 0,5 CPU / 64 PID korláttal, éles titkok és mountok nélkül futottak. A teszt a **beépített `/app` modult** importálja; a bemountolt forrás kizárólag tesztbemenet. A 3 backendmodell és az ingest fájl csak szintetikus adapter-/AST-ellenőrzéshez szükséges, nem kerül az új runtime image-be. Az első próba hiányzó AST-bemenet miatt megállt; a bemenet pótlása után mindhárom végleges image-próba sikeres.

A régi image ismételt tesztje eldobható környezetben végzett visszatérési próba; nem bizonyít végrehajtott éles konténercserét. A korábbi 425 offline teszt bizonyítéka megmarad, ebben a körben nem futott újra.

## Rögzített állapot

- Új image: `sha256:88fcb50d3677eb4d418552203daa61186d6c28ea0c0d4385403ea69f1d96a05a`.
- Előző image: `sha256:5e6f122dab8e7b79ce169fc0dcc5806495977cce9a733a52e9232fa783ae2a93`.
- Kiinduló konténer: healthy, restart 0, indulás 2026-11-13. A kiadás-előkészítés alatt nem cserélődött.
- A meglévő ciklus 60 s. A megfigyelt három friss publikálás 26/27 metrikát küldött, fetch-hiba nélkül. A hiányzó metrika nem válik nullává; nem követelmény az összes 27 entitás rendelkezésre állása.
- A hoston kb. 26 GB elérhető RAM és 170 GB szabad Docker-tárhely volt. A teszt kizárólag a kis, korlátozott profilra kapacitásbizonyíték.

[Manifest](release-manifest.json), [image-próbák](image-check-summary.json), [futó alapállapot](runtime-baseline.json), [image/Compose/health vizsgálat](release-inspection.json), [kapustátusz](release-status.json).

Ez helyi, azonosítóval rögzített image; nincs registry-publikálás vagy hordozható image-archívum. Az előző image/tag és az új image megőrzendő, kiadás közben image-prune nem végezhető. A build meglévő helyi image-re, letöltés és RUN/pip-lépés nélkül készült. A buildcontext tartalma két fájl. A rögzített alap runtime pip-verziója 26.3, a requirements fájlban 26.2.2 szerepel; ez a korábbi runtime állapota, az új image változatlanul örökli. Nem állítunk friss lockból végrehajtott dependency buildet.

## Teljesült végellenőrzés – kiadás előtti bizonyíték

A felhasználó a szerver termináljában rootként lefuttatta a teljes ellenőrzést; sikeres eredménye rögzítve. Az agent korábbi, jogosultság miatt megállt próbája a kaputörténetben megmarad. Az alábbi ellenőrzés az eredeti, még nem élesített alapállapotra vonatkozott; a friss kiadássegéd az átállás előtt újra sikeresen lefuttatta. Élesítés után már más a Compose-/konténerazonosság, ezért ezt a preflightot új kiadásként nem kell és nem szabad változatlan alapállapotot feltételezve újra felhasználni:

```bash
cd /srv/docker/homecontrol/docs/audit-evidence/energy-release/growatt-json-guard-20261130
sha256sum --quiet -c SHA256SUMS
sudo python3 -B preflight.py
```

A sikeres teljes ellenőrzés `"release_ready": true` választ ad. Titkos értékeket nem ír ki és nem tárol; a feloldott Compose-környezetet csak memóriában hasonlítja a futó polleréhez. Ellenőrzi a csomag/hash-ek, a kiinduló Compose/konténer/forrás, a friss worker health, a két helyi image és a kizárólagos image-változás egyezését. A `--structure-only` kapcsolóval elérhető szerkezeti siker **nem** ad release_ready státuszt.

Eltérésnél a kiadást újra kell egyeztetni; az ellenőrzés nem írja át vagy javítja automatikusan az éles állapotot. A végellenőrzés friss futása és az átállási ablak elfogadása nélkül a következő szakasz nem hajtható végre.

## Végrehajtott élesítés – indítóparancs és működés

A felhasználó „ok csináld” utasítása engedélyezte a rövid poller-átállást. Az agent nem interaktív sudo-hozzáférése nem használható, ezért a felhasználó a saját szervertermináljában az alábbi parancsot futtatta. **Már végrehajtott művelet; ne indítsd újra.** A második deploy-próbát a helper megőrzött mentés miatt elutasítja:

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/growatt-json-guard-20261130/deploy.py deploy
```

A parancs ellenőrzi a teljes csomag sealjét és a friss teljes preflightot, root-only mentést készít a Compose-ról a `maintenance/growatt-json-guard-20261130-state` könyvtárba, megőrzi annak tulajdonosát/jogait, atomikusan csak a rögzített image-mezőt cseréli, majd `--no-deps --no-build --pull never` mellett kizárólag a pollert hozza újra létre. Image-/forrás-/health/ready- és futtatási konfiguráció-ellenőrzés után titokmentes nyugtát ír a szomszédos `growatt-json-guard-20261130-execution/deployment-receipt.json` fájlba. A teljes env csak memóriában hasonlítódik össze.

Indulási vagy konfigurációs hiba esetén a mentett fájl és a korábbi image visszaállítását megkísérli. Más folyamat közben létrehozott Compose-módosítását nem írja felül. Hibás vagy félbeszakadt próbát nem indít újra vakon; a nyugta és szükség esetén a külön `deploy.py rollback` művelet alapján folytatható. Későbbi rollbackhez ugyanennek a helpernek a `rollback` argumentuma használható rootként. A 7 új teszt szintetikus fájlokon/fake Docker-engine-en ellenőrzi az átállást, indulási hibát, env-eltérést, konkurens fájlmódosítást, sikertelen preflightot, explicit rollbacket és a parancs egyetlen szolgáltatásra korlátozását; ez nem végrehajtott élő rollback.

Az indulási siker után az agent külön ellenőrizte mindhárom új pollciklust és az API-n keresztül látható tárolási idő frissülését; a kezdeti átvétel sikeres. A következő napig tartó megfigyelés még nyitott. Újraküldendő jelszó nincs; a sudo-jelszót csak a saját szerverterminál kéri.

## Kézi kiadási eljárás – előzmény és helyreállítási referencia

A mostani kiadást a fenti helper már elvégezte; az alábbi kézi parancsok referenciák, újbóli futtatásuk nem szükséges. A poller rövid újraindítását a felhasználó engedélyezte; nulla adatvesztést nem állítunk. Nincs egyidejű másik karbantartás. Az alábbi parancsok a production Compose-t és a kijelölt konténert módosítják.

1. A rögzített Compose-hash ellenőrzése és a fájl friss, root által olvasható mentése az átállás előtt. A manifestben az eredeti és az új Compose SHA-256 is szerepel. A DB-hez ez a csomag nem nyúl; a 2026-11-28-i DB-restore történeti bizonyíték, nem most végzett friss DB-mentés.
2. A kizárólagos image-csere tartós átvezetése a `promote-compose.patch` segítségével. Előbb `--dry-run`, majd tényleges patch; az előkészítés során csak a dry-run futott, a tényleges kiadásban a helper ugyanazt az egymezős változást atomi fájlcserével hajtotta végre. A Compose-fájl új hash-ének egyeznie kell a manifest `promoted_compose_sha256` mezőjével. A teljes fájl felülírása más karbantartás változásait nem írhatja felül.

```bash
sudo patch --dry-run --batch --forward -d /srv/docker/homecontrol -p1 -i /srv/docker/homecontrol/docs/audit-evidence/energy-release/growatt-json-guard-20261130/promote-compose.patch
sudo patch --batch --forward -d /srv/docker/homecontrol -p1 -i /srv/docker/homecontrol/docs/audit-evidence/energy-release/growatt-json-guard-20261130/promote-compose.patch
sudo docker compose -p homecontrol -f /srv/docker/homecontrol/infra/docker-compose.yml --profile ha-growatt config --quiet
sudo docker compose -p homecontrol -f /srv/docker/homecontrol/infra/docker-compose.yml --profile ha-growatt up -d --no-deps --no-build --pull never --wait --wait-timeout 120 homecontrol-ha-growatt-poller
```

3. Ellenőrizni kell az új image-ID-t, health és worker ready állapotot, legalább három új 60 s-os pollciklust, a friss publikálások darabszámát és a fetch-hibákat. Az ingest által tárolt Growatt-adat frissülését is ellenőrizni kell a meglévő olvasó felületen; a publish log önmagában nem bizonyít DB-beérkezést. A többi szolgáltatás konténer-ID-ja/indulási ideje változatlan maradjon. Kezdeti megfigyelés után a következő napig követni kell az adatfrissességet és hibákat; teljes átvétel addig nincs lezárva.
4. Kiadásról és elő-/utóállapotról külön, titokmentes nyugta készítendő. A base Compose tartós image-cseréje megakadályozza, hogy egy következő normál Compose-indítás véletlenül visszaállítsa az előző image-et. A mellékelt két override összehasonlításhoz szolgál, nem helyettesíti a tartós átvezetést.

## Visszaállítás – előkészített, élőben nem végrehajtott

Indok: a szolgáltatás nem indul/healthy/ready, ismétlődő új fetch/publish-hiba, tartós adatfrissességi romlás vagy sérült wire-szerződés. Átmeneti upstream kiesést a régi alapállapottal össze kell vetni; az új kód nem játszik vissza hiányzó adatot.

A `rollback-compose.patch` csak a pontosan rögzített új image-állapotból állítja vissza a régi image-mezőt. Eltérő Compose-fájlt tilos vakon felülírni. Nem kell DB-visszatöltés, a régi image-ben sincsen új Energy-funkció.

```bash
sudo patch --dry-run --batch --forward -d /srv/docker/homecontrol -p1 -i /srv/docker/homecontrol/docs/audit-evidence/energy-release/growatt-json-guard-20261130/rollback-compose.patch
sudo patch --batch --forward -d /srv/docker/homecontrol -p1 -i /srv/docker/homecontrol/docs/audit-evidence/energy-release/growatt-json-guard-20261130/rollback-compose.patch
sudo docker compose -p homecontrol -f /srv/docker/homecontrol/infra/docker-compose.yml --profile ha-growatt up -d --no-deps --no-build --pull never --wait --wait-timeout 120 homecontrol-ha-growatt-poller
```

Ezután a régi image-ID, health/ready és új pollciklusok ellenőrzése ugyanúgy kötelező; az átállás közben kiesett minták automatikus pótlása nincs igazolva.
