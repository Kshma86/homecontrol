# Visszamérés mentett teljesítménymintákból –2026-12-03

A PC11:15–11:45CETidőszakában116teljesítményminta megvolt, de egyik
energiaszámlálóból sem volt mentett adat. Új harmadik csatorna:
power_w_integrated_kwh / saved_power_samples, külön becslésként.
Natív energiaszámláló és a HC mentett energiaszámlálója változatlan,
nincs csendes helyettesítés, összeadás vagy igazolt megtakarítás.

Csak a mentett power_w minták közötti bal oldali mintatartás,60smintaköz-
limittel. Nincs hiányzó szél kitöltése, külső horgony vagy felskálázás.
Ismert0/hiány/pending/részleges/teljes lefedettség külön. Duplikált időpont,
retained/igazolatlan meta, hibás/negatív/túl nagy teljesítmény megszakítja
az érintett párokat; forrásváltás és60snál nagyobb rés nem hidalható át.
Mikroszekundumos egész időösszeg és Decimal-integrál, max6h/40000sor,
3sSQL-timeout és korlátozott READ ONLY kapcsolat. Az eredeti archív ajánlás
SHA-ja és időszaka megmarad, le nem zárt időszakban nincs adatlekérdezés.

Az új csatorna opcionális v1-bővítés; korábbi kétcsatornás válasz továbbra
olvasható. A jelenlegi install harmadik adaptert köt be, a frontend mindhárom
forrást külön névvel/mintaszámmal/lefedettséggel mutatja. Más eszköz vagy
időszak nem választható önkényesen ezen a GET-végponton.

Ellenőrzés:145backendteszt az új image-en(20új power,125korábbi),99kritikus
Utility-regresszió,709frontendteszt/build(5új),38helperteszt. Valódi HTTP→
PostgreSQL16→hc_app→React/Chromium1440/390px: pending→lezárt, natív0teljes,
HC mentett0,03kWh/részleges és raw-power0,058kWh/1740s külön; nincs JS-hiba,
oldalkilógás, session vagy publikáltparancs. A helper első frontendfutása
még az előző704tesztszámot várta; az elkészült sikeres709teszt/build nyugtájának
számlálóellenőrzése javítva, alkalmazásváltozás és szükségtelen újrabuild nélkül.

Valódi PC/eredeti archív ajánlás readonly memóriás adapterpróbája:
két no_data számláló mellett0,0651601899kWh/1788,183802s/99,3435%/116minta,
issues0. A külön auditintegrállal1e-6kWh/1e-6s-on belül egyezik. Nem éles
route-telepítés és nem feladatvégrehajtási vagy oksági megtakarítási bizonyíték.

176backend/255frontend teljes restore-hash,176backend/77dist imagehash,
teljes Dockerconfig/alaprétegek és785eredeti fájl/lezárt szülők ellenőrzöttek.
Általános planning_only/PC-áramkapcsolási tilalom megmarad. Nincs DB-séma,
profil-, ingest-, timer-, Grott- vagy jogosultságváltozás. Külön kiadás kész,
a javítás még nem éles.
