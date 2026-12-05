# Validatie alpha2

## 0.2.20-alpha3 — herstel na langdurige stop (4 december 2026)

- Ontbrekende `IDENTIFIER`-import in playbackherstel gereproduceerd als `NameError` voor `stalled` en `not-started`.
- Via lokale HTTP-routes: afspelen, expliciet stoppen, testklok acht uur vooruit, opnieuw starten en een herstelmelding aanbieden. Start/ACK lukten, maar sync gaf vóór de correctie HTTP 500. De bijbehorende status werd daardoor niet opgeslagen. Na de importcorrectie slaagt sync met HTTP 200 en wordt de actuele trackstatus bewaard.
- Vijf gerichte regressietests: beide herstelsoorten met idempotente herhaling, gezond hervatten, ongeldige fout-ID en behoud van expliciete stop. Vier tests reproduceerden de HTTP 500 vóór de runtimefix; alle vijf slagen na de correctie.
- Volledige lokale suite: 109 tests uitgevoerd, 107 geslaagd, 2 MariaDB-integratietests bewust overgeslagen wegens ontbrekende geautoriseerde testserver; geen fouten of mislukkingen.
- Productiesyntax en distributie-inhoud vallen onder de lokale tests. Docker-build/start, echte MariaDB-locking en een fysieke iPad-duurtest zijn niet uitgevoerd. De iOS-bronnen en bestaande IPA's zijn niet gewijzigd.

Onderstaande oudere resultaten blijven historische validatie van hun genoemde versies.

Uitgevoerd op 4 november 2026:

- 53 lokale tests tegen de volledige nieuwe Flask-routes, met een SQLite-testdatabase en de echte qrcode-package. Inclusief wachtwoorden van 8 tekens accepteren, 7 tekens weigeren en een nummerlink zonder playlist-ID herkenbaar afwijzen.
- Gelijktijdige startrequests geven één opdracht en één conflict, zonder een aanvraag te verbruiken.
- Gelijktijdige inwisseling van één QR geeft één gekoppelde player en één conflict.
- Getest: CRUD voor sites/accounts/events, leesbare rechten, intrekken tijdens een bestaande sessie, eventtokenisolatie, instelbare quota, wachttijd, stemgedrag, bevestigde playback, herhaalblokkade, idempotente beheeraanpassingen, verzoekverval, deviceprivacy, fallback, liveshow, offline en herladen via een nieuwe appinstantie.
- Crossfadevoorbereiding houdt het verzoek vast; mislukte overlap geeft gewone opvolging; bevestigde playback verbruikt het verzoek.
- Playertransport en command sequence/controlEpoch blijven idempotent over meerdere HTTP-requests.
- Python-syntax gecontroleerd voor 3.12, Jinja-muziektemplate gerenderd en het resulterende JavaScript met `node --check` gecontroleerd.
- Een echte openbare YouTube Music-zoekopdracht met ytmusicapi 1.12.1 slaagt zonder browsercookies of account.

Niet uitgevoerd: Docker-build/containerstart, schema-upgrade op jouw MariaDB, MariaDB-concurrencytest, browser-layoutcontrole, echte iPad/iPhone-playback en duurtest. Die horen bij de nu mogelijk gemaakte gebruikerstest. De alpha1-livecontroles uit de vorige ronde zijn geen livevalidatie van deze nieuwe release.

Er is tijdens de ontwikkeling niets naar de NAS gedeployed en geen bestaande serverdatabase gemigreerd. De oorspronkelijke IPA's en V0.5-serverbronnen zijn niet gewijzigd.

Update 0.2.2: geen publieke eventlijst; muziektemplate en primaire stylesheet overgenomen uit V0.5. Getest: oude fallback-API en zoekpagina, bezoeker/adminweergave en HTTPS-browser-origin achter HTTP-backend met afwijzing van een andere host. JavaScript-syntax gecontroleerd. Visuele vergelijking in een echte browser is nog niet uitgevoerd.

0.2.3: tests voor standaardevent kiezen/wissen, gastredirect zonder eventlijst, weigeren van een event uit een andere site, sitebeheerder versus eventbeheerder en automatisch opruimen bij eventverwijdering. Schema 3 gebruikt foreign keys met ON DELETE CASCADE. MariaDB-upgrade moet nog op de testinstallatie worden bevestigd.

0.2.5: aangepaste offlinetekst, HTML-escaping en terugvallen op standaardtekst getest.

0.2.6: tests voor behouden shuffle over requests en nieuwe appinstantie, shuffle-autorisatie en behoud van vastgezette/verstuurde opvolger met correcte cursor na bevestiging.

0.2.10: Nederlandse en Engelse paginaweergave, versiefooter, vergelijking van prereleases en caching lokaal getest.

0.2.12-alpha1: grootste beschikbare thumbnail geselecteerd, monitor vraagt grotere Google/YouTube-afbeelding op met oorspronkelijke afbeelding als browserfallback. Bestaande opgeslagen afbeeldingen worden bij monitorweergave opgewaardeerd. Pc-specifieke manual-pairroute en QR-kopieerknop uit 0.2.11 verwijderd.

0.2.12 layoutaanvulling: 61 tests inclusief eventkleuren, QR-doel en uitschakelen, revisieconflicten, ongeldige kleuren en eventisolatie. Browsercontrole op 390px bevestigt geen horizontale overflow; monitor met QR past op 1366x768. Paginascripts gecontroleerd in NL en EN.

0.2.13-alpha1: volledige fallbackplaylists verwijderd uit de periodieke statusresponse. De voorvertoning bevat alleen ID, titel en duur. Regressietest met 500 nummers controleert beide statusroutes en apart fallbackbeheer. In deze test daalt de overeenkomstige oude JSON-response van 65.607 naar 424 bytes bij een lege wachtrij.

0.2.14-alpha1: playlistinformatie met ingeladen aantal nummers, totale duur en YouTube Music-link. Beheerresponse bevat uitsluitend samenvattingen; polling blijft compact. Alle 62 tests geslaagd. Browsercontrole bevestigt openen/sluiten en mobiele weergave zonder horizontale overflow.

0.2.15-alpha1: globale Schermen-tab en Raspberry Pi-agent/master-imagebestanden opgenomen. Docker-buildcontext gecorrigeerd zodat raspberry-pi wordt meegenomen. Alle 63 tests geslaagd, inclusief registratie, authenticatie en eventtoewijzing van schermen. Python-syntax van alle pakketbestanden gecontroleerd voor 3.12. Docker-build en echte Pi-hardware niet beschikbaar in deze omgeving.

Klaargezet voor volgende build: monitorhoogte begrensd tot viewport, aparte footer-rij, tekst en QR schalen met schermhoogte, lange titels maximaal drie regels. Subtiele achtergrondgloed in eventkleuren. Browsercontrole met lange titel, vier aanvragen en QR: 1280x720 en 1920x1080 zonder horizontale of verticale overflow. Geen versieophoging of build gemaakt.

Klaargezet voor volgende build: vernieuwde schermkaarten met Pi-modelbadge, leesbare kerngegevens, uitklapbare technische details en compacte beheeracties. Laatst gezien toont relatieve tijd en lokale datum/tijd. NL/EN vertaald. Alle 63 tests geslaagd; browsercontrole van kaart en mobiele beheeracties zonder horizontale overflow. Geen nieuwe build gemaakt.

Klaargezet voor volgende build: jaarlijkse nieuwjaarscountdown per event met starttijd, tijdzone en duur (1–120 minuten), standaard uitgeschakeld. Monitor gebruikt serverklok en toont na middernacht HAPPY NEW YEAR met canvasvuurwerk. Grensmomenten, invoercontrole en autorisatie getest; browsercontrole countdown en vuurwerk op 1280x720. Monitor-JavaScript gecontroleerd met node --check. Geen build of versieophoging gemaakt.

Nieuwjaaraanvulling: countdowntekst instelbaar per event (maximaal 160 tekens, leeg is vertaalde standaardtekst), jaartal automatisch toegevoegd. Eventnaam verwijderd uit countdown en nieuwjaarswens. Tekst via textContent weergegeven.

Klaargezet: testknop in layoutbeheer voor alle monitors van het event (10 seconden countdown, 30 seconden nieuwjaarswens) en stopknop. Teststatus duurzaam in eventinstellingen, automatisch verlopen en beschermd met autorisatie, CSRF en revisiecontrole. Geen build gemaakt.

0.2.16-alpha1: gezamenlijke release van monitorindeling, schermkaarten, instelbare nieuwjaarsweergave en monitortest, plus de actuele Pi Openbox/X11-installatie en software-updateprocedure uit de gedeelde werkmap. Alle 66 tests geslaagd; paginascripts met node --check en Pi-shellscripts met bash -n gecontroleerd. Shellbestanden hebben LF-regelafbrekingen; Pi-versiebestand volgt de serverrelease. Docker-build en echte Pi-hardware niet lokaal gevalideerd.

Klaargezet voor volgende build: subtiel bewegende SVG-golflijnen over de volledige monitorachtergrond, in eventaccent- en gloedkleuren. Effect blijft zichtbaar naast het artworkblok; reduced-motion schakelt beweging uit.

0.2.17-alpha1: volledige monitorachtergrond met bewegende golflijnen; artwork en informatie blijven op de voorgrond. Monitor-template gerenderd en JavaScript gecontroleerd. Pi-bestanden gelijk aan 0.2.16-alpha1, met releaseversie 0.2.17-alpha1.

Klaargezet na 0.2.17: alle monitorachtergrondlijnen en de gloed staan stil. Vuurwerk beperkt tot één uitbarsting met 32 vonken, maximaal 20 fps en canvas maximaal 960x540. Losse HTML-demo bijgewerkt. JavaScript-syntax en gesimuleerde animatiegrenzen gecontroleerd; echte Pi-prestaties nog te beoordelen.

Vuurwerkaanvulling: afwisselend één en twee uitbarstingen, maximaal 64 vonken tegelijk; 20 fps en canvaslimiet behouden. Afwisseling met gesimuleerde animatie gecontroleerd.

0.2.17-alpha2: stilstaande achtergrondlijnen en gloed; lichter vuurwerk met afwisselend 1/2 uitbarstingen, maximaal 64 vonken, 20 fps en canvas maximaal 960x540. Actuele Pi-install.sh inclusief systemd-timesyncd/NTP opgenomen. Pagina gerenderd, JavaScript en Pi-shellsyntax gecontroleerd. Werkelijke prestaties en NTP-synchronisatie op Pi nog ter plaatse te testen.

0.2.18-alpha1: countdown met jaarlijkse of eigen planning, instelbare start/doeldatum en -tijd, eigen feesttekst en keuze tussen lokaal licht vuurwerk en extern ingebedde originele Firework-demo (experimenteel, internet vereist). Jaar alleen bij jaarlijkse planning; serverklok blijft leidend. 67 tests geslaagd, inclusief eigen planning, validatie van zomertijdmomenten en testconfiguratie. Templates/JavaScript en Pi-shellsyntax gecontroleerd; originele demo in browser geladen met eigen tekst. Actuele install.sh opgenomen. Geen Docker- of Pi-hardwaretest uitgevoerd.

0.2.18-alpha1 aanvulling: automatisch schermoverzicht (5/10/30/60 seconden) met behoud van invoer en actiestatussen queued/sent/running/succeeded/failed. Duurzame opdracht-ID en systemd-worker houden langlopende updates los van agent-heartbeats, slaan voortgang op en rapporteren echte fouten. Oude agents worden als niet-bevestigd weergegeven; bootstrap van jobs.py ondersteunt hun eerste software-update. 71 tests geslaagd; fragment- en pagina-JavaScript plus Pi-shellsyntax gecontroleerd. Browser bevestigt automatische verversing met behoud van onopgeslagen tekst. Nieuwe action_status-kolom wordt automatisch toegevoegd; echte Pi-upgrade nog te testen. Zelfde nog niet uitgerolde release opnieuw verpakt.

Klaargezet voor alpha2 (nog niet gebouwd): eigen datumvelden conditioneel, compacte effectnamen, zwaar vuurwerk visueel 1,3x ingezoomd. Legacy software-update wordt bevestigd door terugmelding van de doelversie (nieuwe opdrachten bewaren ook de eerdere versie). Regressietest voorkomt bevestiging bij ongewijzigde oudere versie of een herinstallatie zonder versieverschil. Bestaande alpha1-records ondersteund. Templates en JavaScript gecontroleerd.

Klaargezet voor alpha2: per-event schakelaar monitorachtergrondanimatie, standaard uit. Bewegende golflijnen en gloed alleen bij inschakelen; voorkeur voor minder beweging wordt gerespecteerd. Monitor neemt wijzigingen automatisch over. Gerichte test voor standaard uit, inschakelen en uitschakelen geslaagd. Geen build gemaakt.

0.2.18-alpha2: conditionele datumvelden, compactere effectnamen, 1,3x visuele zoom op zwaar vuurwerk, bevestiging van legacy software-updates via geïnstalleerde doelversie en optionele monitorachtergrondanimatie (standaard uit). Templates/JavaScript en Pi-shellsyntax gecontroleerd. Actuele Pi-bestanden opgenomen; Docker en echte Pi-prestaties niet lokaal getest.

Klaargezet na 0.2.18-alpha2: monitor toont artiest apart; metadata van bestaande nummers wordt eenmalig opgehaald en gecached. Bij pauze/stop verdwijnen hoes, titelmetadata en timing uit het huidige-nummerblok; statusmelding vervangt die. Tweede feestregel vrij instelbaar, leeg verbergt hem en {year} vult jaartal in. Bestaande jaarlijkse standaard blijft behouden. Templates/JavaScript gecontroleerd; 75 tests uitgevoerd, de aangepaste idle-status-test daarna opnieuw geslaagd. Geen build gemaakt.

0.2.19-alpha1: artiest onder de monitortitel, gewiste huidige-trackinformatie bij pauze/stop en aanpasbare tweede feestregel. Actuele standalone install.sh en alle Pi-bestanden opgenomen. Alle 75 tests geslaagd; templates/JavaScript en Pi-shellsyntax gecontroleerd. Python-pakketbestanden worden bij het verpakken op 3.12-syntax gecontroleerd. Docker-build en echte Pi-hardware niet lokaal gevalideerd.

Klaargezet voor 0.2.19-alpha2: apparaat verwijderen vanuit schermkaart met expliciete bevestiging. Bestaande globale beheerautorisatie en CSRF blijven vereist; verwijdering trekt de apparaatkoppeling in. Polling toont ook de lege toestand na verwijderen van het laatste apparaat. Geen build gemaakt.

Klaargezet voor alpha2: fallbackartiesten zonder browse-ID worden behouden; afspeelaantallen worden gefilterd. Artiestmetadata blijft bewaard bij bevestiging van een nummer. Monitorfallbacklijst toont artiest onder titel. Bestaande nummers gebruiken gecachte song/watch-metadata en bewaren gevonden artiest bij de playlist. Regressietests voor ID-loze artiesten en bestaande fallbacknummers toegevoegd. Geen build gemaakt.

Klaargezet voor alpha2: aparte ongecachete tijdmeting, RTT/midpoint-correctie met snelste recente sample, monotone lokale klok en renderen op gedeelde secondegrenzen. Speeltijd en serverTime worden na metadata-ophalen op hetzelfde moment berekend. Node-simulatie bevestigt gelijke PC/Pi-tijd ondanks lokale klokafwijking en verschillende symmetrische netwerklatenties. Templates/JavaScript gecontroleerd. Werkelijke scherm-/Pi-vertraging blijft hardwareafhankelijk; geen nieuwe build gemaakt.

Klaargezet voor alpha2: herstartopdracht en herstart na geslaagde OS-upgrade gebruiken een systemd-timer van 15 seconden. Statusmelding en tests aangepast. Hiervoor moet de Pi-software worden bijgewerkt; geen build gemaakt.
