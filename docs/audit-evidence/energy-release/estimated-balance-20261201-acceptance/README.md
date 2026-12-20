# Becsült közös mérleg – éles átvétel, 2026-12-01

A Grott előtti **1–4. pont a felhasználó által választott célzott hatókörben elkészült**. A negyedik pont külön, jelölt becsült/részleges megfigyelési mérleg; a szigorú fizikai ellenőrzés megmaradt. Ez nem igazolt fizikai házmérleg, teljes nap-/elszámolási időszak vagy a teljes Energy-termék átvétele.

## Telepítés és független átvétel

A felhasználó saját szervertermináljában indította a már engedélyezett [kiadást](../estimated-balance-20261201/README.md). A [bemásolt root JSON-nyugta](deployment-receipt.json) teljes preflightot (`release_ready=true`, `protected_env_resolved=true`), négy 0-s vezérlési darabszámot, Compose-mentést és `semantic_acceptance_passed` eredményt igazol. A manifest hash `5587be4afa7decd27114131e8b82a5fddd28a3e81e910e95c493524c2461c678` pontosan egyezik a helyi csomagéval. A backup a korábbi Compose `f3e6d94b…` hash-e, 20001 byte. Felhasználótól származó root nyugta; az agent nem állít saját root futtatást vagy root-only mentésfájl-olvasást.

A [független observer](../estimated-balance-20261201-execution/verify_deployment.py) új kimeneti útvonalra futott; [eredménye](independent-postcheck.json) sikeres. A backend `sha256:5ab83e44d943e8a55c86cb3a0623cc85b52c2bfbd18d0cf1ea4573c70efb73ca`, frontend `sha256:73db5b53d1c3ecdfff0c04f5a4ee82c37c0bd374cb18512ecebe01744d79d07d` image fut, healthy/restart0. A promoted Compose hash egyezik, nyolc backendforrás-/config- és 76 frontendfájl tényleges tartalma ellenőrzött. Az ingest konténer/image változatlan. A három strict API disabled, a négy fizikai site-flag off; site revision/sample/hour tábla továbbra is 0 soros. Nincs DB-migráció vagy fizikai site-aktiválás.

A napi P1-szaldó a deploykor +0,850, a külön observernél +0,860 kWh, a böngészőben kb. +0,873 kWh; a fázisminták 4767 → 4771, lefedettség 48372,099 → 48412,141 s. Mindkét P1-irányban 14 ismert órás bucket, éves szaldó elérhető, eltérő óraállás-időpont miatt közelítő jelzéssel. A számok különböző lekérések állapotai, nem egymással egyező mérési időszakok.

Az új monitor közös szakasza 2026-12-01 **12:29:44–13:23:28 Europe/Budapest**, 3223,685 s. Becsült PV ≈1,449118 kWh, import ≈0,116000, export ≈1,037865, ház ≈0,527253 kWh. Önfogyasztási arány ≈28,4%, önellátás ≈78,0%. Ez ugyanazon közös részidőszak, nem teljes napi házfogyasztás. `estimated=true`, `partial=true`, `physical_balance_verified=false`, fogadási megfigyelési időalap. Az ismeretlen PV-eredet/fizikai idő nem lett átminősítve.

## Éles felület és az első három pont

A [böngészős ellenőrzés](live-browser.json) **valódi éles statikus fájlokat és API-válaszokat** használt, nincs jelöltadat-injektálás. 1440×1100 és 390×844 nézetben a jelölt becsült kártya, saját részidőszak és grafikonháztotal látszik; a fogyasztói jelölők változtatása nem módosítja a házmérleget. A lenyitható strict diagnosztika továbbra is tiltott fizikai adatút állapotot mutat. Napi P1-kártya, éves szaldóblokk és friss fázislefedettség is megvan. Nincs JS-hiba, célzott HTTP-hiba vagy kártya-/oldalkilógás. Az ismert, független `/api/ai/status` 503 külön szerepel; minden író és külső HTTP-kérés tiltott. Képek: [asztali mérleg](live-monitor-1440.png), [mobil mérleg](live-monitor-390.png), [asztali grafikon](live-chart-1440.png), [mobil grafikon](live-chart-390.png).

Az [új NTP-próba](ntp-verification.json) szerint a host szinkronizált; két független válasz eltérése kb. +1,16 és +3,16 ms. Ez csak olvasó mérés, új óraállítás/konfigurálás nem történt. A hostszinkron önmagában nem hitelesíti az inverter vagy a P1 fizikai óráját.

A [Growatt-poller új megfigyelése](growatt-runtime.json) 1373 ciklus, kb. **22 óra 52 perc 23 s** falióra szerinti ablak; nincs fetch-hiba, üres ciklus, traceback vagy restart. 23–26/27 metrika, friss API követi a publikálást. A legnagyobb falióra-ciklusköz 82,825 s a korábbi hostórakorrekciót is tartalmazza; ez nem monotonic mérés. A poller változatlan, fizikai PV-idő továbbra sem igazolt. Az első három pont korábbi [üzemi átvétele](../energy-operations-20261201/README.md) ezzel megerősített, a teljes 24 órás vagy offline termékpróba nincs állítva.

A [státusz](acceptance-status.json) a négy pont kiválasztott hatókörét külön kezeli a nyitott teljes termékátvételtől. Az eredeti 785 forrásfájl hash-e változatlan. A korábbi sealed release, development és execution csomagok történeti állapotként megmaradtak, a sudo miatti megállás nyugtája nincs felülírva.

## Folytatás

A mostani deployt és a korábbi clock `apply` műveletet nem kell ismételni. Következő külön szakasz a ShineWiFi-X/Grott adatút előkészítése. Grott-, logger-, hálózati vagy firmware-módosítás ebben az átvételben nem történt. A szigorú fizikai mérleghez a PV tényleges idejét/eredetét és a mérési határt még igazolni kell; hosszabb napi/elszámolási megfigyelés is nyitott. A választott becsült monitor ennek közben működő, külön jelölt eredménye.
