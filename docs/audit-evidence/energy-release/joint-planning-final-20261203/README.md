# Két fogyasztó közös tervezése – kiadás,2026-12-03

Új lenyitható „Két fogyasztó közös energiatervezése” panel. Két mentett
feladat teljesítményét/futásidejét/időablakát közösen számolja a becsült
hálózati mérleghez, a többletet egyszer használja. Max9216időpontpár,
15perces rács/24horizont/6hfeladat. Csak számítás; nincs kapcsolás,
időzítés vagy automatikus ajánlásmentés, igazolt megtakarítás sem.

168backend/99Utility/717frontend/38helperteszt, valódi HTTP/SQL asztali–mobil
próba sikeres.177backend/77distimagehash és változatlan config/alaprétegek
ellenőrzött. A PC-hez van mentett feladat; második feladat még kitöltendő.

## Telepítés

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/joint-planning-final-20261203/release.py deploy --accept-maintenance-window
```

A sudo innen jelszót igényel, saját szerverterminál szükséges. Friss teljes
preflight/védett-env/source/Utility/sémaellenőrzés és külön Compose/sémamentés
után csak backend/frontendimage-frissítés. Kb.1–2perc alkalmazásmegszakítás,
DB-módosítás/ingestfrissítés/új időzítő vagy PC/eszközparancs nincs. Meglévő
vezérlési karbantartási kapuk megmaradnak; aktív vezérlésnél a helper megáll.
Hiba esetén célzott rollback; saját maintenance/joint-planning-final-20261203-state.
Visszaállítás: ugyanez rollback --accept-maintenance-window.

Ha külön energy_pilot=1jelenik meg, a régi867pilot rendezett OFF-visszajelzése
lehet elavult: Play/Karácsony/Másodikfényfüzér/Kézikapcsolás/Kikapcsolás
frissítheti ennek a külön konnektornak az OFF-visszajelzését. A PC-hez
emiatt nem kell nyúlni. Más aktív vezérlést a helper nem állít le/kerül meg.

Postdeploy kapu a joint_simulation capabilityt és a meglévő háromcsatornás
PC-visszamérést/planning_onlytilalmat is ellenőrzi. Utána külön readonly
éles UI-átvétel következik. A második valós feladat kitöltését nem találjuk ki.

A már előre rögzített forecastpróba az új image mellett is ellenőrizhető a
fejlesztési csomag review_forecast.py eszközével; a forecastkód változatlan.
Szerkezeti preflight külön readiness-csomagban; a teljes root/védett-env
ellenőrzés és tényleges deploy még hátravan.

## Friss kiadási alapállapot

Az első lezárt joint-planning-20261203csomag szerkezeti preflightja helyesen
észlelte két nem érintett szolgáltatás időközbeni újraindulását. A Xiaomi
és HomeAssistant konténer/imageazonosítója és restartszáma változatlan,
StartedAt eltér. Xiaomihealthy, HomeAssistantrunning/healthchecknélküli.
Ez a külön új csomag friss readonly pillanatképhez köti mind14nem érintett
konténert. Egyiket sem módosítottuk. A régi csomag/seal/preflighteltérés
megmarad. A két jelöltimage és168/99/717/38teszt bizonyítéka változatlan,
csak az alapállapot/kiadásnév és az elkülönített stateútvonal frissült.
A korábbi forecastrevieweszköz azonos image-/forráshash alapján továbbra
kompatibilis ezzel a végleges csomaggal.
