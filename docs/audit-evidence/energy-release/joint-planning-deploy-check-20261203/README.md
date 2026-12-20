# Közös tervezés telepítési megállás –2026-12-03

Felhasználói deploy-nyugta: active_control_cycle, csak energy_pilot=1.
Readonly ellenőrzés: régi867pilotunknown, Playenabledfalse/manualfalse,
online/actualOFF, de a valós nem retained OFF-minta226,64s régi.
A meglévő karbantartási kivétel legfeljebb120sfriss visszajelzést enged.
Nem új futó vezérlést találtunk, hanem régi bizonytalan eseményhez elavult
OFF-visszajelzést. Ezt nem töröltük vagy lazítottuk. A két régi élesimage
fut/healthy, a jelölt nem fut. Új élesítés nem történt a vizsgálatban.

Kezelői lépés: Play/Karácsony/Másodikfényfüzér/Kézikapcsolás/Kikapcsolás,
majd a friss OFF-visszajelzés után az eredeti jóváhagyott deploy azonnali
újrapróbálása. PC és más eszköz változatlan. Nincs új pilotindítás.
