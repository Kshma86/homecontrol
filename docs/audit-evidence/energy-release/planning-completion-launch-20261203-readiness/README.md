# Sudo utáni OFF-indító éles readonly vizsgálata – 2026-12-03

Az eredeti user deploy energy_pilot1 kapun elutasítva; readonly visszaolvasás
szerint a867-es OFF203s, így a120s kapun kívüli. Ezt rögzítettük, újOFF-ot
itt nem küldtünk. A24tesztes indító a sudo után küldi a korábban engedélyezett
kéziOFF-ot, majd az eredeti lezárt telepítőt futtatja, kapumódosítás nélkül.

Az indító szerkezeti preflightja ok=true; időközben power_sessions1 lett,
mert a Nyestriasztó normál39perces ciklusa elindult. A helyi3000port GET-
útvonalak valódi olvasása is sikeres: pontos867kötés/disabled/manualOFF,
PCON, elsőfüzér4. Ezért a következő konkrét parancs a külön,16tesztes várakozó
indító, amely ezt a csomagot érintetlenül hívja. Nincs vak parancsismétlés.
