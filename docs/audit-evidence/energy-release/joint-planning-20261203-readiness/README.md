# Közös tervezés – csak olvasó kiadási ellenőrzés

Az első lezárt joint-planning-20261203csomag preflightja megállt az időközben
változott XiaomiStartedAt miatt; a külön readonly leltár a HomeAssistant
StartedAt-eltérését is rögzíti. Mindkét ID/image/restarts változatlan,
Xiaomihealthy, HArunning. A régi csomag változatlanul megmaradt.

A külön joint-planning-final-20261203csomag az aktuális14nem érintett
konténerhez kötve saját CLI szerkezeti preflighton ok, öt quiet0.
Ez nem teljes root/védett-env ellenőrzés: protected_env_resolved=false és
release_ready=false szándékos. Teljes friss ellenőrzés a deploy része.
A sudo -n true jelszót igényel, ezért saját szerverterminál szükséges.
Nincs telepítés vagy adatbázismódosítás.

A meglévő23célórás forecastrekord külön kompatibilis olvasóval ellenőrzött,
recordsha egyezik, adatgyűjtése9READ ONLY query, app/Compose/konténerek
változatlanok. Eredmény még nem teljes; a korábbi rögzítés nincs felülírva.
