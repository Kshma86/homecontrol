# Négy tervezési funkció közös jelöltje – 2026-12-03

A felhasználó által kért négy rész implementálva és ellenőrizve, még nem éles.
A meglévő közös tervező bővítése; nem általános automatikus vezérlés.

1. Két mentett fogyasztói feladat közös tervének explicit mentése, páronként
   lapozható archívuma, megnyitása és eredeti bemenetekből történő ellenőrzése.
   Az új hc.energy_joint_plan hozzáfűzhető tábla tárolja a teljes két tervezetet,
   kontextust, előrejelzést, választott tarifát és számítási eredményt. UUID-alapú
   idempotens mentés; más tartalmú kérésazonosító újrahasználata409. A mentés
   szerveroldali aktuális bemenetből újraszámol és egyező ajánláshasht kér.
   Azonos kérés újrapróbálása az eredeti archívumot adja új időjárás/óra mellett is.
2. Egységes fogyasztói teljesítmény-visszamérés: a konfigurált egyetlen power_w
   vagy power kulcsot olvassa. Kettős/hiányzó mapping esetén ismeretlen, nincs
   összeadás vagy fallback. A PC/Tuya alap mintaköz60s, Zigbee becslési policy600s,
   ez utóbbi a megfigyelt ~5perces mintákat kezeli. Csak két igazolt nemretained
   minta között integrál; nincs peremkitöltés, nagy rés áthidalása, duplázott idő,
   forrásváltás átugrása vagy teljes időre felszorzás. A mapping a jelenlegi
   konfigurációból származik, történeti konfiguráció/fizikai idő nem igazolt.
3. Választható költség szerinti közös terv: kizárólag explicit szerződés/verzió/SHA
   szerveroldali tarifaverzióból. Bruttónál növekvő importköltség + elmaradó export
   ellenértéke, terhelési és árhatárnál is szétvágva, két terhelés együtt számolva.
   Negatív konfigurált ár is támogatott; a költségoptimum importja lehet nagyobb.
   A változatlan fix díjat nem optimalizálja. Szaldónál egy teljesen lefedő,
   egyáras időszakban azonos energia időzítési költségeltérése0; az éves maradvány
   nélkül abszolút díjat nem talál ki. Többáras nettóidőszak nem támogatott.
   Hiányzó/nem fedő ár hibát ad, nem nulla. Max96árintervallum,9216időpontpár.
   Alapértelmezés marad a tarifa nélküli többletimport-cél. Nincs éles díjbeírás.
4. Mentett közös terv eredményességi panelje: mindkét fogyasztó javasolt és első
   megengedett időszakát visszaméri. Natív energiaszámláló, HC-számított energia
   és teljesítményintegrál külön csatorna. Pending/no_data/partial/complete/ismert0
   nem cserélhető fel. Két megfigyelt időszak energiaeltérése csak teljes
   lefedettségnél számolható; ez nem oksági baseline vagy megtakarítás.
   Igazolt energia/pénzbeli megtakarítás továbbra null, feladatvégrehajtás nem
   bizonyított. Nem összegezzük a csatornákat vagy az eltérő fogyasztói periódusokat.

## Ellenőrzések

141backendteszt a kész jelölt image-en (26új és115korábbi tervezési/visszamérési
próba),99kritikus Utility/P1-regresszió,725frontendteszt/build (717+8),38kiadási
helperteszt. Teljes app-import, új route-ok regisztrációja hálózat nélküli konténerben
sikeres. A tesztkonténerben a jelölt /app moduljait használtuk, nincs forrásoverlay.
181backend- és77frontend-disthash, változatlan imageconfig/szülőrétegek igazoltak.
181backend/260frontendforrás reprodukálható restore;785eredeti forrás változatlan.

Valódi HTTP→PG16→hc_app→React/Chromium1440/390px: tarifa nélküli és választott
bruttó árverziós számítás, mentés, retry,409azonosító-újrahasználat,403CSRF,
archívum/verify/evaluation, pending→lezárt Zigbee-mérés, reload és megváltozott
előrejelzés utáni eredeti replay sikeres. Nincs API/statikus injektálás, JS-hiba
vagy oldalkilógás; a mobilos táblázat saját görgetése megmarad. Képek átnézve.
12párhuzamos append egy UUID-val egyetlen új sort hozott létre; keysetlapozás,
integritásellenőrzés és runtime/tulajdonosi update/delete/truncate tiltása igazolt.
Teljes laboros hc-séma+adat mentés/új adatbázisos restore után a2archívum UUID/SHA
azonos. A rollback hozzáfűzött táblát megtartó logikáját a helper hibapróbája ellenőrzi;
tényleges éles rollback még nem történt. Nincs session/publisher a laborpróbában.

Valódi éles readonly készenléti próba külön Python-folyamatban: a PC eredeti
0,0651601899kWh/1788,183802s/116mintás eredménye változatlan. Az első fényfüzér
korábbi16–18CET periódusa power kulcsról23mintával0,000343414kWh/6805,343s részleges
becslést ad. Ez nem a holnapi mentett feladat végrehajtási bizonyítéka. Nem cseréltünk
éles Python-modult, nem írtunk profilt, tervet, árat vagy eszközállapotot.

Korábbi próbák megőrizve: a kezdeti tesztindításban /app elfedte a csatolt jelölt
modulokat, ezt külön /source munkakönyvtárra állítva, majd a kész image-en újrafuttatva
rendeztük. Egy generált API-behúzási hiba teszt előtt javítva. Az első böngészős
kiválasztó a beágyazott summarykat is elérte, ezt :scope > summary-ra szűkítettük.
A végleges logok sikeresek. A korábbi build/böngészős körök külön könyvtárban maradnak.

## Kiadás és folytatás

[Teljes kiadási csomag](../../energy-release/planning-completion-20261203/README.md).
Új adatbázistábla, backend/frontendimage-csere szükséges; védett-env teljes root
preflight és élesítés/független átvétel még nincs. Az ingest/timer/Play/site/auth/Grott
nem része a kiadásnak. A PC és programgépek kapcsolási engedélye változatlanulfalse.
A felhasználói valós díjak később; a megfigyelt különbség nem igazolt megtakarítás.

A meglévő forecastrekord külön csak olvasó folytatása az új image után:
`python3 -B docs/audit-evidence/energy-development/planning-completion-20261203/review_forecast.py --output /tmp/hc-forecast-review-after-planning-completion`
Az eredeti23célórás rekordot nem módosítja, teljes időszak december4.19:00CETután.
