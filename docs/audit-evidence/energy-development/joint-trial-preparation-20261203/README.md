# Közös használati próba előkészítése – 2026-12-03

Csak olvasó éles API/SQL-lekérdezés, hc_app szereppel, repeatable-read/read-only
tranzakcióval és 3 másodperces SQL-korláttal. Nincs tervezetmentés, kapcsolás,
telepítés vagy alkalmazás-újraindítás.

A PC (123) mentett tervezete továbbra is revision1, 128±72 W, 30 perc,
2026-12-04 10:00 CET határidővel; can_start/can_stop/interruptible=false.
A vizsgált második fogyasztóknak (7,8,140,867) nincs mentett feladatuk.
Hatórás mintáik megvannak, de mind 0 W értéket jelentenek. Ebből nem
szabad egy későbbi bekapcsolt feladat teljesítményét nullának tekinteni.
A PC 1197 mentett mintája 57,3–174,5 W között volt; ez tartomány,
nem új becslés vagy feladatfutás-bizonyíték.

Az első lekérdezés csak power_w kulcsot keresett, így a Zigbee power
mintáit kihagyta. A javított readiness.py/readiness.json mindkét kulcsot
külön kezeli. A korábbi felhasználói kérdés „nincs minta” állítását
kommentárban pontosítottuk: minta van, a vizsgált időszakban minden érték 0.

Következő: a kezelő adja meg a második készüléket, névleges teljesítményt,
futásidőt és időablakot. Ezekig nincs kitalált vagy elmentett második feladat.
A közös számítás végig kapcsolás nélküli marad. A 867-es régi fizikai
pilotját nem indítjuk újra, és nem helyettesítjük annak kézi kezelését.

Külön követendő: a jelenlegi mentett teljesítményből visszamérő modul
power_w kulcsra készült; a Zigbee power-kulcsú visszamérés általánosítása
külön, ellenőrzött fejlesztés szükséges, ha ilyen fogyasztóval mérünk vissza.
Ez a mostani tervezési számítást nem változtatja meg.
