# Changelog

## Unreleased

### Features
- Network map: each train is drawn as a train car (rounded nose, windscreen and windows) in the colour of its line, turned the way it runs, instead of a dot, so that its direction reads at a glance.
- GTFS (world) provider: any GTFS timetable of the [Mobility Database](https://mobilitydatabase.org) (about 2,800 networks in the world, starting with SNCB in Belgium), found by city, country (its English, French or local name, or its code) or network name from its public catalogue; the country of each network is shown by its name, with no account. The timetable must download with no key; the trip updates and service alerts the database lists for it are used when there are any (a timetable alone still gives the scheduled departures). Some of those feeds need a key (SNCB: `bmc-partner-key`): the key typed at setup is sent to them only, never with the timetable; without a key they are tried all the same (SNCB's feeds answer without one), and one that refuses is left out with no error. Real-time feeds written in the JSON form of GTFS-RT (SNCB) are read as well as protobuf ones. A key the server refuses is reported. The network map accepts timetables of up to 50,000 trips for this provider (SNCB has about 49,000; the map of other providers stays at 20,000).
- GTFS (world) provider: a network missing from the Mobility Database can be added by its URL: paste the address of a GTFS file in the search field, then give, if it has them, the addresses of its GTFS-RT trip updates and service alerts (protobuf or JSON). Nothing is asked of the catalogue, and the key typed at setup is never sent to these addresses.
- The search step of the French catalogue and the one of the Mobility Database each have their own text, in every language; the first step and the API key field tell what GTFS (world) is and when it needs a key.
- Whole network as an entry (ODPT, GTFS-JP, Seibu, JR East, Osaka Metro, Kobe subway, Subway open data): a third choice after the provider, **Whole network**, follows every line and station of one company or of several at once (Toei + Seibu + JR East, say), mainly for the network map card, with no stop and no departure. A sensor of each company (the number of stations of its timetable, with its lines, and for the companies read from timetable pages the pages of the network read so far) is what the map card's entity picker offers. The timetable of each company is kept loaded, and the reading of the whole network is on by default for the companies read from their pages; it is shared with the stops of the same company. Options: update interval, *Read the whole network*, pause, API key. The map card draws up to eight networks.
- Seibu and JR East (and the other companies read from timetable pages): the option *Read the whole network* of a station entry reads the pages of every station of the network in the background, after those of the followed stations and journeys, nearest first, at most 60 pages each time the stops are updated (one every 2 seconds), so that the network map shows departures at every station. For JR East this is some 9,000 pages and hours of reading. The pages are renewed when a week old, the timetable is made again at most every 15 minutes while it fills, and a refusal of the site (HTTP 403 or 429) still stops the reading for a day. Off by default.
- Journeys: a train that goes on from the rails of one company to those of another (a through train) is one leg with no change: a run that ends and a run of another company with the same train number and the same train name, beginning at a station of the same name within 800 m and leaving at most 10 minutes later, are joined. The leg lists every company it rides, and the network map marks each of their lines as ridden. A company read from timetable pages makes its timetable again when the way it is made changes, even when no page did.
- Seibu, JR East, Osaka Metro and the Kobe subway (the companies read from timetable pages): an optional fallback zip made on a PC by `scripts/build_fallback.py` from page files (`--read` reads the missing pages politely first) and copied by hand next to the timetable as `<provider>.fallback.zip` with its `.json`. Home Assistant keeps reading its pages as before and uses the fallback only when they do not give a timetable (a needed page unreadable while the site refuses, or more than 2 % of the network missing with the whole network option); a journey can then be created while the site refuses. The fallback is never written, renamed or deleted by Home Assistant, one for another address or that is not a GTFS zip is ignored with a warning, and the sensors of a whole network entry and the diagnostics show `timetable_source` (`pages` or `fallback`) with the fallback's date and revision.

### Fixes
- JR East: the loop of the Yamanote line (環状運転) has an English destination, *Loop*.
- JR East: the index of a station whose only line is closed for a while (every timetable greyed out, as on the Rikuu East Line in December 2026) is read as a station with no timetable, instead of warning at every update that it cannot be read.
- JR East: a timetable page with an hour no train leaves in (an empty cell, as at a station the rapids pass through at midday) is read, no longer refused.

## 1.14.0 - 2026-12-24

### Features
- ODPT provider: the trains and subways of Japan, from the Public Transportation Open Data Center. Toei works without a key; Tokyo Metro, Tsukuba Express, Rinkai Line, Tama Monorail and the Yokohama and Kyoto subways need a free ODPT key.
- Names in Japanese or English, following Home Assistant's language, read from the GTFS `translations.txt`; stops are found by their name in any language.
- GTFS-JP provider: ten small train and tram networks of Japan from the GTFS Data Repository, with no key (Konan Railway, Yamagata Railway, Toyama Chiho Railway city tram, Manyosen, Akechi Railway, Ise Railway, Asa Coast Railway DMV, Tosaden Kotsu tram, Kumamoto City Tram, Kumamoto Electric Railway). Real time for the two Toyama trams only, no alerts; the Toyama tram is shown as a tram, not a bus; names in Japanese, with the English ones where there are any; each network's credit and licence (CC0, CC BY 4.0, CC BY 2.1 JP) go with the data.
- Texts of the first step and of the operators in every language: the ODPT key is for ODPT (Toei apart), GTFS-JP needs none.
- Journeys (ODPT and GTFS-JP, Japan): follow the trains from one station to another with their changes, between the networks of several companies, of one provider or of both (the ODPT key is sent to `api.odpt.org` only; the texts of the steps say which companies need it). A menu after choosing ODPT or GTFS-JP offers a journey next to the departures at a station; choose the companies, then the departure and the arrival (stops of the same name close to each other are one station). The journey with the earliest arrival is shown — five minutes count for each change — then the next ones, with walks between stops (also from one company to another) and the real time (delays, cancelled trains, skipped stops, which can make a change fail).
- A device per journey with the next journey (departure, with its legs, and a `departures` list the card can show), its arrival, and a traffic alert on the lines it rides. Options: update interval, journeys kept, pause, API key. The timetables are shared with the stops of the same company.
- Seibu provider (Japan): the 92 stations and 12 lines of Seibu Railway, for departures or for journeys (changes to the ODPT and GTFS-JP networks included), with no key. Seibu publishes no open data: each installation reads the timetable pages of the official website, [seibu.ekitan.com](https://seibu.ekitan.com), for the private use of the household, only the pages a followed station or a journey needs, one request at a time and two seconds apart, kept on disk for 7 days and shared by all the entries; a refusal (HTTP 403 or 429) stops the reading for 24 hours, and a page that cannot be read keeps its last version. Scheduled times only (no real time, no alerts, no platform): the arrival at the end of a line is estimated from the running times of the other trains. Names in Japanese, English and kana, the coordinates of the stations from Wikidata (CC0). A new step shows the reading of the pages while a journey is added.
- JR East provider (Japan): the 1,674 stations of JR East and its lines and Shinkansen, for departures or for journeys (changes to the ODPT, GTFS-JP, Seibu and subway networks included), with no key. Like Seibu, JR East publishes no open data: each installation reads the timetable pages of the official website, [timetables.jreast.co.jp](https://timetables.jreast.co.jp), for the private use of the household, only the pages a followed station or a journey needs (a journey: the stations where it starts, changes and ends, and the directions along the way), one request at a time and two seconds apart, kept on disk for 7 days and shared by all the entries; a refusal (HTTP 403 or 429) stops the reading for 24 hours. The trains are joined exactly by the number of their page; the arrival of a train that ends at a station of the journey is read on the page of the train (12 pages a journey and a renewal at most, the choice kept on disk), else estimated from the running times of the trains of the same type; a train that does not run every day has the days of its page, or is left out. The month in the address of the pages is always read from the station's index. Scheduled times only; names in Japanese, English and kana, the English names and coordinates from Wikidata (CC0).
- Osaka Metro provider (Japan): the 114 stations and nine lines of Osaka Metro (the Midosuji line with the Kita-Osaka Kyuko stations it runs through, as on the website), for departures or for journeys, with no key. The timetable pages of the official website, [kensaku.osakametro.co.jp](https://kensaku.osakametro.co.jp/timetable/ja/sp/subway/dia/rail/10), are read by each installation for the private use of the household, the pages a followed station or a journey needs only, one request at a time and two seconds apart, kept on disk for 7 days and shared by all the entries; a refusal (HTTP 403 or 429) stops the reading for 24 hours. The pages give departures, not trains: they are joined from station to station where it is sure (the shared joining of the Nagoya subway, now in `train_join.py`, which also tells a station not read from the end of a line), the arrival at the end of a line is estimated from the other direction, and a line joined below 95 % is left as departures alone. The holiday timetable runs from December 30 to January 3, as the company announces it. Scheduled times only; names in Japanese, English and kana, the English names, kana and coordinates from Wikidata (CC0).
- Kobe Municipal Subway provider (Japan): the 27 stations of the Seishin-Yamate (with the Hokushin) and Kaigan lines, for departures or for journeys (a change from one line to the other is at Sannomiya or at Shin-Nagata), with no key. The timetable pages of the Transportation Bureau's website, [kotsu.city.kobe.lg.jp](https://kotsu.city.kobe.lg.jp/subway/timetable/), are read by each installation for the private use of the household, the pages a followed station or a journey needs only, one request at a time and two seconds apart, kept on disk for 7 days and shared by all the entries; a refusal (HTTP 403 or 429) stops the reading for 24 hours. A page holds both directions: which way a tab is comes from the stations its label names, and what a mark means from the legend under its table, never from a symbol. The departures are joined into trains from station to station where it is sure (the joining shared with the Nagoya and Osaka subways), a train does not go beyond its destination, and the English names of the destinations are the legends'. The holiday timetable runs from December 30 to January 3, as the Transportation Bureau announces it. Scheduled times only; names in Japanese, English and kana, the English names and coordinates from Wikidata (CC0).
- Subway open data provider (Japan): the subways of Fukuoka (Kuko, Hakozaki and Nanakuma lines, 36 stations) and Nagoya (Higashiyama, Meijo, Meiko, Tsurumai, Sakura-dori and Kamiiida lines, 87 stations), for departures or for journeys (changes to the ODPT, GTFS-JP and Seibu networks included), with no key. They come from the open timetables of the two cities (CC BY and CC BY 4.0, credited with the data): spreadsheets (`.xls` and `.xlsx`, read by the integration itself, with no new dependency), downloaded once a day (with their ETag, and once a month in any case), kept as a timetable of weekdays, Saturdays, and Sundays and holidays (Fukuoka) or of weekdays and the rest (Nagoya). Nagoya's files give the departures of each station, not the trains: they are joined from station to station where it is sure (99.4 to 100 % of the departures that go on, for each line), the arrival at the end of a run is estimated, the Meijo loop is cut where a train comes back to a station, and a line joined below 95 % would be left as departures alone. The date of each line's timetable (some are of 2023 and 2024, the city may have revised them since) and the share joined are in the diagnostics. Scheduled times only; names in Japanese and English, the coordinates of the stations and their English names from Wikidata (CC0).
- Alert sources chosen per entry (a stop or a journey), in its options: the network's own alerts (the default, so every existing entry works as before), none, **Ekispert** (駅すぱあと, paid key, the `rescuenow` traffic information), **NAVITIME** (direct contract, access limited by IP address) and the notifications of the phone (apps chosen, words by line, an alert of 2 hours or until 平常運転). Several sources can be ticked; the alerts are united, each with its `source` and a `stale` mark.
- One request per key for all the entries using it, every 30 minutes by default (5 at least), none during a pause; a source that is down keeps its last alerts, marked stale, without holding back the departures. The keys are password fields, kept out of the logs, the error messages and the diagnostics. A 403 from Ekispert says the alert function needs a paid key.
- Watch of a usual journey (off by default): days and a time range that may pass midnight, one check when it opens; outside it no source with a key is asked.
- The texts of the options in every language.
- **Network map card**: `custom:public-transport-map-card` draws the lines of one or several stops and journeys (or of the whole network, or the lines you choose) like a metro map, with the city beneath and dots that move as the trains do. A tap on a train gives the times of its next stations, a tap on a station its next trains; the map zooms and moves, and the Japanese stations have their name in both scripts. The positions are estimated from the timetable, corrected with the real-time delays where the network gives them. The city comes from Home Assistant's own map tiles (© OpenStreetMap contributors, Home Assistant 2026.12 or later; a plain ground before, or with `background: none`). No request to the transport network: the card shows what the integration already holds (of the companies read page by page, the pages already read only). Its header is the illustrated banner of the other cards (round train icon, title, a Real time / Timetable pill, the trains summary line, a rail scene by day or night; `show_scene: false` keeps a plain one, `show_title: false` hides the title), the zoom buttons staying on the map. It stops while off screen, and its dots jump every few seconds with reduced motion. It works with every network that has a local timetable (GTFS, GTFS-JP, ODPT, subway open data, Seibu, JR East, Osaka Metro, Kobe) and says so when a network has none. In the card picker, with its visual editor; labels in the 22 languages.

## 1.13.0 - 2026-12-24

### Features
- **Bike stations on more networks**: Vélib' (Île-de-France Mobilités), Vélo'v (TCL), Vélhop (CTS), and the bike-share systems of about 40 GTFS-RT networks (Toulouse, Bordeaux, Lille, Marseille, Montpellier, Nantes, Rouen, Nancy, Brest…). As on STAR, they are followed with a stop or on their own, with a sensor each and on both cards. The networks already added get them too, in their options.
- **Park-and-rides of Lyon and Strasbourg**: the free spaces of the TCL car parks that are counted and of those of the Eurométropole.
- Bikes of a GTFS-RT network followed on their own: its timetable is not downloaded.
- Setup and options: a long list of stations is a field to type in instead of hundreds of check boxes.

## 1.12.2 - 2026-12-24

### Fixes
- A timetable far larger than a real one is refused instead of filling the disk.

## 1.12.1 - 2026-12-23

### Fixes
- *Approaching* (*Now*) is only said of real-time departures: a timetable time stays marked *Timetable* in the next departure, the rows, the banner and the mini card, and counts down to *< 1 min* (#67).
- Two platforms of the same name: their tabs show the direction (*→ CH Dron*) instead of the same name twice, and too many tabs for the row are shortened rather than cut off (#67).
- GTFS networks: the link words that some timetables capitalise are in lower case (*Gare de Tourcoing*, not *Gare De Tourcoing*), for the stops already added too (#67).

## 1.12.0 - 2026-12-22

### Features
- Add detail to the transit stop in the illustrated header.

## 1.11.0 - 2026-12-17

### Features
- Pause polling per stop or station on selected weekdays, during a daily time range or between two dates (#60).

## 1.10.0 - 2026-12-16

### Features
- The banner follows the next departure’s line mode, including trains at mixed stops (#59).

## 1.9.1 - 2026-12-13

### Fixes
- The card takes the colour of the new integration icon's family (`#4396f1`, was `#00897b`): its header pastille and accent match the icon and the project's tile on the showcase site.

## 1.9.0 - 2026-12-13

### Features
- New icon, in the shared style of the ha-* integrations: a rounded tile in the colour of its family, a white pictogram that says what it does and a round badge for the detail (mdi:bus + mdi:clock-outline).

## 1.8.2 - 2026-12-10

### Fixes
- Translations: a card built while its language was still loading — not yet in the page (masonry view, a view kept in cache, a cold start of the iOS app) — is now redrawn in its language once the file is in, instead of staying in English. A language file that fails to load is fetched again after 1, 2, 4, 8 then 16 s, and the language picked in Home Assistant is fetched at once along with the page's.
- Visual editor: the option labels are translated again once the language's file is in.

## 1.8.1 - 2026-12-10

### Fixes
- Status pill: placed again whenever the card's width changes, even by a fraction of a pixel. The width was rounded, so a card crossing a CSS breakpoint by a quarter of a pixel kept the old placement, the title cut beside the label.
- Status pill: a title or a label cut by less than a pixel is now seen — the label's whole width is measured from its text (fractional) like the title's, not from the whole-pixel scroll and client widths, both to 0.05 px instead of half a pixel.

## 1.8.0 - 2026-12-07

### Features
- **Bike stations and P+R on their own** (#51): on a network that publishes them (STAR), the setup asks what to follow — *Departures at a stop* or *Bike stations and P+R*. The second one follows bike-share stations and park-and-rides with no stop: one entry per network, a *STAR bikes and P+R* device with a sensor per station, and its options to change the stations, the update interval and the API key. Neither departures, lines nor alerts are requested for it; it shares the network's updates with its stops.
- **Bikes and P+R card** (#51): `custom:public-transport-mobility-card` shows the stations without the departures — the bike station and the car park in the banner (as many bikes and cars as there are left), a status pill (*Available*, *Running low: n*, *Empty or full: n*, *Offline* when the figures could not be updated), and one row per station with its gauge: bikes and free docks, or free spaces with those for the disabled, electric cars and car-pooling. It finds every station sensor by itself; a tap on a row opens the sensor. In the card picker, with its own visual editor; labels in the 22 languages.
- Station sensors also carry `network`, `logo`, `config_entry_id` and `stale` (the last fetch of the stations failed: the previous figures are kept and a warning is logged, instead of a silent debug line).
- The refresh action's errors speak of data and entries, no longer only of departures and stops.

## 1.7.6 - 2026-11-27

### Fixes
- GTFS networks: the parsed timetable kept for the next start is plain JSON (`<network>.cache.json`) instead of a Python pickle; the old `<network>.cache` is deleted without being read. The first start after the update reads the GTFS zip once more.

## 1.7.5 - 2026-11-27

### Fixes
- Idle states use the theme's secondary text colour (`--secondary-text-color`), like every ha-* card.

## 1.7.4 - 2026-11-24

### Maintenance
- The frontend source is split into ES modules: `src/public-transport-card/` (entry `src/public-transport-card/index.js`), cut at its sections, with the translations in one file per language (`i18n/<lang>.js`). `scripts/build-frontend.mjs` assembles them, in their original order, into `custom_components/public_transport/frontend/public-transport-card.js`, no longer committed; the tests, the screenshots and the release build them first. The release zip is unchanged.

## 1.7.3 - 2026-11-22

### Performance
- Card picker: the previews are back (`preview: true`), and light. Each card's preview is drawn only once it scrolls into view of Home Assistant's card picker, which otherwise builds the preview of every card at once: until then it holds Home Assistant's state (no render, no history request, no animation). On a dashboard or in the card editor the card is drawn as before.

## 1.7.2 - 2026-11-22

### Performance
- Card picker: the cards no longer ask Home Assistant for a live preview (`preview: false` in `window.customCards`). The picker drew every card at once (history requests, animations), which made the list slow to open; it now shows each card's description instead.

## 1.7.1 - 2026-11-20

### Fixes
- The list of stops starting with Home Assistant is dropped once it runs (it was kept in memory for nothing).

### Maintenance
- Tests: the card resource moved to a new version and its duplicates removed, the fallback when the resources cannot be edited, an unreachable real-time feed, and the feed decoder on damaged data.

## 1.7.0 - 2026-11-20

### Features
- STAR bike stations and park-and-rides: the options of a STAR stop list the bike-share stations and park-and-rides nearest first (within 3 km, distance shown) to follow with it. Each one gets a sensor (bikes available, free spaces) with its free docks or free spaces by type (disabled, electric, car-pool), and the stop sensor lists them in a `nearby` attribute. They are fetched with the departures, only while one is followed.
- Card: *Around the stop* strip (option `show_nearby`, also in the visual editor) with one pill per station — bikes or free spaces, green, amber when few are left, red when none — and its detail on tap.

## 1.6.4 - 2026-11-20

### Fixes
- The status pill is placed from the card's first frame: it was measured before Home Assistant's `<ha-card>` had laid out its content (0 px wide), so for a frame it showed on the wrong line (under the title, or beside it when it belongs under it), sometimes changing the card's height, before jumping to its place. It is now fitted once the card is drawn.
- Card: folding back on a tap elsewhere now works on iOS (Safari and the companion app): a tap on something that is not clickable sent no click to the page, so the unfolded sections and the mini card's detail view stayed open. The press and the release are caught instead; a scroll does not fold anything, and keyboard clicks still work.
- Card: leaving the page (another dashboard view, a conditional card hidden) folds the sections and the mini card's detail view back.
- Card: the 15-second clock tick no longer rewrites a card whose content did not change, which restarted the banner's animations.
- Card: a state update patches the card in place instead of drawing it again — the banner's picture, the network logo and their animations keep their nodes, an unfolded section stays as it is, and the card keeps its height: a re-created card is laid out again, which can make the dashboard jump (scroll anchoring). Updates of other entities still touch nothing.

### Maintenance
- The commit-msg hook works again (the commitlint config is an ES module, as `package.json` declares).

## 1.6.3 - 2026-11-19

### Fixes
- Start: the stops of one network set up together wait for each other before their first update, whatever order Home Assistant sets them up in (the stops expected are taken when the integration starts), so the timetable is read once for all of them.

## 1.6.2 - 2026-11-19

### Performance
- **Faster start**: the stops no longer hold Home Assistant's start while their network's timetable is read — they are set up at once and their first departures are fetched in the background (the entities are unavailable until then; a network down at start no longer retries the setup, the polling reaches it).
- **GTFS networks** (transport.data.gouv.fr, e.g. the national SNCF timetable): the parsed timetable is kept on disk next to the zip and read back at the next start in a fraction of a second, until a new timetable is downloaded; the followed stops' timetable is read in the same pass over `stop_times.txt` instead of a second one.
- Several stops of one network starting together share a single reading of the timetable and a single first update.

## 1.6.1 - 2026-11-18

### Fixes
- Illustrated header: `auto` now follows the Home Assistant theme alone — a light theme keeps the day picture after sunset, a dark theme still shows the night one.

## 1.6.0 - 2026-11-17

### Features
- **Illustrated header, harmonized with the other cards**: both cards now open on a 90px banner (the mini card too) — the stop's name or the next departure on the sky at the left, a city stop at the right (buildings, the platform, the stop's display with the line and its countdown, and the bus, metro or tram in its line color), over a 10px road or rail strip running edge to edge, with day and night variants.
- **Status at a glance**: the round icon is green when the next departure is on time, amber when it runs late (2 min or more), red when the stop is disrupted (a disruption alert, stale or unavailable data) and grey with nothing announced; the stop's display adds an amber `+n'` tag or a red warning sign, blinks `▶` when the vehicle is at the stop and shows `--` with no departure.
- **`illustration_theme`** option (`auto`, `day`, `night`, also in the visual editor) to force the banner's day or night picture; `illustration: false` keeps a classic header, like `show_scene: false`.
- **Status pill** on the banner's title row, after the stop's name (full card) or the line and destination (mini card), with a dot in the icon's colour: Real time or Timetable, the delay (`+n min`, then not repeated under it), Disruption / Major disruption, Offline or No departure. It stays there only when the whole name (or line and destination) and its whole label fit (the name is never cut for it), else it takes a line of its own under the other lines (kept to one line); when even that does not fit in the banner, and on cards 200 px wide or less, only its dot stays. Measured on the rendered banner, so it holds in every language. The header buttons (refresh, expand / collapse) are 24 px frosted rounds on one line in the top right corner, and the text keeps clear of them. New label translated into the 22 languages.
- Night picture with the dark theme even while the sun is up (it used to wait for sunset when `sun.sun` exists).

### Documentation
- README: screenshots of the mini card expanded to the full card, light and dark.

## 1.5.0 - 2026-11-16

### Features
- **Board redesign of both cards**, in the style of the flight and train board cards: an illustrated banner with the stop's name, its number of departures and share of real time, and a street scene whose bus, metro or tram (line color and number) drives in and stops when it is close; the road or the track runs under the whole banner, with a night picture after sunset.
- **Next departure block** on the full card: line, destination, real time, the timetable time struck through, a big countdown with its state, and an **approach bar** where the vehicle reaches the stop as the countdown runs out.
- **Tabs** when the card shows several stops (*All*, then one per mode or stop), then the following departures — countdown, line badge, destination with its next times, and a state pill (approaching, delay, real time or timetable).
- **Mini card**: the banner now tells the next departure of all its stops (line, destination, countdown, real time, delay and the timetable time struck through), with its approach bar.

## 1.4.0 - 2026-11-15

### Features
- **Train number on departures**: the GTFS carries the run's own number (SNCF `trip_short_name`, or `trip_headsign` when it is a bare number). It is now kept and exposed as the `train_number` attribute of each departure, distinct from the line code.

## 1.3.5 - 2026-11-15

### Fixes
- **Network-wide alerts capped per stop**: some networks (SNCF) broadcast every regional disruption network-wide, with no line in the feed, so a single stop inherited hundreds of them. Alerts on a followed line are always kept; the network-wide ones are now capped (the gravest first).

## 1.3.4 - 2026-11-15

### Features
- **Bibus logo**: the Brest network (Bibus), reachable through the generic GTFS-RT provider, now ships its logo on the card and in the README.

## 1.3.3 - 2026-11-15

### Features
- **SNCF logo**: the national SNCF network (TGV, Intercités, TER — `horaires-sncf`), reachable through the generic GTFS-RT provider, now ships its logo on the card.

## 1.3.2 - 2026-11-15

### Fixes
- **GTFS destinations**: on feeds that carry the train number in the trip headsign (notably the SNCF TGV INOUI export), departures showed an opaque number ("8719") instead of a place. A headsign that is empty or a bare number now falls back to the trip's terminus (a real station name); the same applies to extra real-time trips and to the destination hints shown in the configuration form.

## 1.3.1 - 2026-11-15

### Removed
- **SNCF provider**: removed. It relied on a Navitia/SNCF API key that can no longer be obtained through self-service (the SNCF developer-token page is gone and Navitia's free token is no longer issued), so the provider was unusable for new users. The optional `code`/`platform` departure fields and the card's train rendering added for it are reverted. SNCF national trains remain reachable through the generic GTFS-RT provider (transport.data.gouv.fr).

## 1.3.0 - 2026-11-15

### Features
- **SNCF national trains** (TGV, OUIGO, Intercités, TER, Transilien, RER): a new `sncf` provider reads the SNCF/Navitia API (`api.sncf.com`) and gives the departures board of a station — the coming trains with their commercial mode as badge, destination, train number, real-time delay to the timetable, and the disruptions impacting them. A free SNCF API key is required. Replaces the unmaintained `train_traveler`; also usable by `ha-train-board-card`.
- The cards show a train scene and, for each departure, the train number and platform (voie) when the network provides them.

## 1.2.0 - 2026-11-14

### Features
- **Departures board**: both cards group the departures by line and destination, one row each with its next times in aligned columns (three in the full card, two in the mini card), the first one bold; the delay is written under the destination. `max_departures` now counts these rows.
- **Full card**: every stop has its animated scene (not only the first one); the countdown of a late or early departure shows the timetable time it replaces, struck through.
- **Mini card**: the animated scene of the next departure of all its stops, then up to three rows per stop; its header chip is reduced to the alert sign and count (or the status dot) so the title stays readable.

## 1.1.0 - 2026-11-13

### Features
- **GTFS-RT networks**: every network of transport.data.gouv.fr with a GTFS timetable and a GTFS-RT feed (Toulouse, Montpellier, Bordeaux, Nantes, Lille, Brest… and hundreds of smaller ones). The network is searched by city or name in the national catalogue; its timetable is downloaded once a day, read in the background and corrected by the trip updates (delays, cancelled trips, skipped stops, extra trips); service alerts when published. Built-in GTFS-RT reader, no new dependency.
- **Île-de-France Mobilités** (PRIM key): metro, RER, Transilien, tram and bus, with official line colors and the general messages of the lines followed.
- **TCL** (Lyon, data.grandlyon.com account) and **CTS** (Strasbourg, open data token).
- Network logo in the card header (`logo` attribute of the stop sensor), when the integration ships one.
- The config flow asks for the key of the networks that need one.

### Fixes
- `biome.json` schema aligned with the Biome version of the pre-commit hook.

## 1.0.0 - 2026-11-13

### Features
- **Public Transport** integration (`public_transport`): next departures at your stops, one config entry per stop, set up in the UI (network, stop search, lines to follow) with options for the lines, the update interval, the departures kept and an optional API key.
- First network: **STAR** (bus and metro of Rennes Métropole) through its open data portal — real-time departures with their delay to the timetable, timetable-only departures marked as such, official line colors and traffic alerts.
- Networks are providers (`providers/`): one coordinator per network asks for every stop of that network in one request.
- Sensors: next departure per stop (with the coming departures, lines and alerts as attributes) and per followed line; traffic alert binary sensor per stop.
- `public_transport.refresh` action; diagnostics with the API key redacted.
- `custom:public-transport-card`, shipped with the integration: line badges, ticking countdown, real-time indicator, collapsible traffic alerts and an animated scene of the next departure (vehicle arriving, idling, real-time waves).
- `custom:public-transport-mini-card`: the next three departures of each stop, with a button to open the full card.
- 22 languages; in the release zip, the card keeps English and loads the other languages on demand.
