# ha-public-transport

<!-- ha-marketplace:exclude-start -->
[![Marketplace](https://img.shields.io/badge/Marketplace-Custom-41BDF5.svg)](https://www.home-assistant.io/integrations/marketplace/)
[![HACS Validation](https://github.com/juju35/ha-public-transport/actions/workflows/hacs.yml/badge.svg)](https://github.com/juju35/ha-public-transport/actions/workflows/hacs.yml)
[![Validate](https://github.com/juju35/ha-public-transport/actions/workflows/validate.yml/badge.svg)](https://github.com/juju35/ha-public-transport/actions/workflows/validate.yml)
[![Lint](https://github.com/juju35/ha-public-transport/actions/workflows/lint.yml/badge.svg)](https://github.com/juju35/ha-public-transport/actions/workflows/lint.yml)
[![Release](https://img.shields.io/github/v/release/juju35/ha-public-transport)](https://github.com/juju35/ha-public-transport/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://github.com/juju35/ha-public-transport/blob/main/LICENSE)
[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20Me%20a%20Coffee-FFDD00?logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/julienstep9)
<!-- ha-marketplace:exclude-end -->

<p align="center">
  <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/custom_components/public_transport/brand/icon.png" alt="Public Transport" width="96">
</p>

<p align="center">
  <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/custom_components/public_transport/frontend/logos/star.svg" alt="STAR" height="40">&nbsp;&nbsp;
  <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/custom_components/public_transport/frontend/logos/idfm.svg" alt="Île-de-France Mobilités" height="40">&nbsp;&nbsp;
  <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/custom_components/public_transport/frontend/logos/tcl.svg" alt="TCL" height="40">&nbsp;&nbsp;
  <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/custom_components/public_transport/frontend/logos/cts.svg" alt="CTS" height="40">&nbsp;&nbsp;
  <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/custom_components/public_transport/frontend/logos/gtfs-tisseo-reseau-transport-urbain-toulousain.png" alt="Tisséo" height="40">&nbsp;&nbsp;
  <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/custom_components/public_transport/frontend/logos/gtfs-offres-de-services-bus-tram-et-scolaire-au-format-gtfs-netex-gtfs-rt-siri-lite.svg" alt="TBM" height="40">&nbsp;&nbsp;
  <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/custom_components/public_transport/frontend/logos/gtfs-offre-de-transport-tam-en-temps-reel-gtfs-rt-urbain-et-suburbain.png" alt="TaM" height="40">&nbsp;&nbsp;
  <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/custom_components/public_transport/frontend/logos/gtfs-reseau-de-transports-collectifs-naolib.svg" alt="Naolib" height="40">&nbsp;&nbsp;
  <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/custom_components/public_transport/frontend/logos/gtfs-ilevia-localisation-des-arrets-bus-metro-et-tram-gtfs.svg" alt="ilévia" height="40">&nbsp;&nbsp;
  <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/custom_components/public_transport/frontend/logos/gtfs-donnees-statiques-et-temps-reel-du-reseau-astuce-metropole-rouen-normandie.svg" alt="Astuce" height="40">&nbsp;&nbsp;
  <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/custom_components/public_transport/frontend/logos/gtfs-donnees-statiques-et-dynamiques-du-reseau-de-transport-lignes-dazur.svg" alt="Lignes d'Azur" height="40">&nbsp;&nbsp;
  <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/custom_components/public_transport/frontend/logos/gtfs-fil-bleu-syndicat-des-mobilites-gtfs-gtfs-rt.png" alt="Fil Bleu" height="40">&nbsp;&nbsp;
  <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/custom_components/public_transport/frontend/logos/gtfs-reseau-de-transport-en-commun-lia-gtfs-siri.svg" alt="LiA" height="40">&nbsp;&nbsp;
  <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/custom_components/public_transport/frontend/logos/gtfs-angers-loire-metropole-reseau-irigo-gtfs-gtfs-rt-siri.svg" alt="Irigo" height="40">&nbsp;&nbsp;
  <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/custom_components/public_transport/frontend/logos/gtfs-horaires-theoriques-et-temps-reel-des-bus-et-tramways-circulant-sur-le-territoire-de-brest-metropole.png" alt="Bibus" height="40">
</p>

Home Assistant integration for the **next departures at your public transport stops**: lines, direction, minutes left, real time or timetable, and traffic alerts — with its Lovelace cards included. Networks: **[STAR](https://www.star.fr)** (Rennes), **Île-de-France Mobilités** (Paris region), **TCL** (Lyon), **CTS** (Strasbourg), and **every network publishing GTFS-RT** on the French national access point [transport.data.gouv.fr](https://transport.data.gouv.fr) (Toulouse, Montpellier, Bordeaux, Nantes, Lille, Brest… and hundreds of smaller networks), and the networks of the **[Mobility Database](https://mobilitydatabase.org)** around the world (SNCB in Belgium…).

[![Open your Home Assistant instance and open a repository inside the Marketplace.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=juju35&repository=ha-public-transport&category=integration)

| <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/custom_components/public_transport/frontend/logos/star.svg" alt="" height="20"> STAR | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/custom_components/public_transport/frontend/logos/idfm.svg" alt="" height="20"> Île-de-France Mobilités | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/custom_components/public_transport/frontend/logos/tcl.svg" alt="" height="20"> TCL |
|---|---|---|
| <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card.png" alt="STAR card" width="400"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-idfm.png" alt="Île-de-France Mobilités card" width="400"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-tcl.png" alt="TCL card" width="400"> |
| <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card.png" alt="STAR mini card" width="300"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-idfm.png" alt="Île-de-France Mobilités mini card" width="300"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-tcl.png" alt="TCL mini card" width="300"> |

| <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/custom_components/public_transport/frontend/logos/cts.svg" alt="" height="20"> CTS | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/custom_components/public_transport/frontend/logos/gtfs-tisseo-reseau-transport-urbain-toulousain.png" alt="" height="20"> Tisséo | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/custom_components/public_transport/frontend/logos/gtfs-offres-de-services-bus-tram-et-scolaire-au-format-gtfs-netex-gtfs-rt-siri-lite.svg" alt="" height="20"> TBM |
|---|---|---|
| <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-cts.png" alt="CTS card" width="400"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-tisseo.png" alt="Tisséo card" width="400"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-tbm.png" alt="TBM card" width="400"> |
| <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-cts.png" alt="CTS mini card" width="300"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-tisseo.png" alt="Tisséo mini card" width="300"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-tbm.png" alt="TBM mini card" width="300"> |

| <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/custom_components/public_transport/frontend/logos/gtfs-offre-de-transport-tam-en-temps-reel-gtfs-rt-urbain-et-suburbain.png" alt="" height="20"> TaM | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/custom_components/public_transport/frontend/logos/gtfs-reseau-de-transports-collectifs-naolib.svg" alt="" height="20"> Naolib | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/custom_components/public_transport/frontend/logos/gtfs-ilevia-localisation-des-arrets-bus-metro-et-tram-gtfs.svg" alt="" height="20"> ilévia |
|---|---|---|
| <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-tam.png" alt="TaM card" width="400"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-naolib.png" alt="Naolib card" width="400"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-ilevia.png" alt="ilévia card" width="400"> |
| <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-tam.png" alt="TaM mini card" width="300"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-naolib.png" alt="Naolib mini card" width="300"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-ilevia.png" alt="ilévia mini card" width="300"> |

| <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/custom_components/public_transport/frontend/logos/gtfs-donnees-statiques-et-temps-reel-du-reseau-astuce-metropole-rouen-normandie.svg" alt="" height="20"> Astuce | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/custom_components/public_transport/frontend/logos/gtfs-donnees-statiques-et-dynamiques-du-reseau-de-transport-lignes-dazur.svg" alt="" height="20"> Lignes d'Azur | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/custom_components/public_transport/frontend/logos/gtfs-fil-bleu-syndicat-des-mobilites-gtfs-gtfs-rt.png" alt="" height="20"> Fil Bleu |
|---|---|---|
| <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-astuce.png" alt="Astuce card" width="400"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-lignesdazur.png" alt="Lignes d'Azur card" width="400"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-filbleu.png" alt="Fil Bleu card" width="400"> |
| <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-astuce.png" alt="Astuce mini card" width="300"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-lignesdazur.png" alt="Lignes d'Azur mini card" width="300"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-filbleu.png" alt="Fil Bleu mini card" width="300"> |

| <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/custom_components/public_transport/frontend/logos/gtfs-reseau-de-transport-en-commun-lia-gtfs-siri.svg" alt="" height="20"> LiA | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/custom_components/public_transport/frontend/logos/gtfs-angers-loire-metropole-reseau-irigo-gtfs-gtfs-rt-siri.svg" alt="" height="20"> Irigo | |
|---|---|---|
| <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-lia.png" alt="LiA card" width="400"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-irigo.png" alt="Irigo card" width="400"> | |
| <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-lia.png" alt="LiA mini card" width="300"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-irigo.png" alt="Irigo mini card" width="300"> | |

## Features

- **Stops set up in the UI**: pick the network, search the stop by name, choose the lines to follow — no YAML, no stop code to look up
- **Next departure** sensor per stop (timestamp), with the coming departures, the lines and their colors, and the alerts as attributes
- **Line** sensor per followed line: its next departure, destination, real time or not, delay
- **Traffic alert** binary sensor per stop, on while an alert concerns one of its lines
- **Alert sources chosen per entry**: the network's own (default), Ekispert, NAVITIME and phone notifications, united and named by source — see [Alert sources](#alert-sources)
- **Real time or timetable**, for each departure: real-time times come with their delay to the timetable; timetable-only times are marked like the `*` of the stop displays
- **Hundreds of networks**: two generic GTFS / GTFS-RT providers search the French national catalogue, or the worldwide Mobility Database, by city or network name, download the timetable once a day and correct it with the real-time feed
- **Journeys** (ODPT, GTFS-JP, Seibu, JR East, Osaka Metro, the Kobe subway and the Fukuoka and Nagoya subways, Japan): a journey from one station to another with its changes, even between companies, kept up to date with the real time where the company publishes it — see [Journeys](#journeys)
- **Bike stations and park-and-rides** ([where](#bike-stations-and-park-and-rides)): bikes and free docks, free spaces (with the disabled, electric and car-pool ones), a sensor each — followed with a stop (an *Around the stop* strip on the card) or on their own, with no stop
- **Network logo** on the card's banner, when the integration ships one
- **Shared polling per network** — requests are batched where supported. IDFM, TCL and CTS fetch departures per active stop.
- `public_transport.refresh` action to update now
- `custom:public-transport-card` card, **shipped with the integration** and loaded automatically: an **illustrated banner** whose bus, train, metro or tram drives in when it is close (night picture with the dark theme, day picture with a light theme), the next departure with its **approach bar**, tabs per stop, the following departures with line badges in the official colors and a state pill (approaching, delay, real time or timetable), a countdown that ticks by itself, and collapsible traffic alerts
- `custom:public-transport-mini-card` compact card: the banner tells the next departure of all its stops — line, destination, countdown, real time, delay and the timetable time struck through — with its approach bar and a button to open the full card
- `custom:public-transport-mobility-card` bikes and P+R card, without the departures: the bike station and the car park in the banner, one row per station with its gauge — bikes and free docks, or free spaces
- `custom:public-transport-map-card` network map card: the lines of one or several stops and journeys, or of the whole network, drawn like a metro map over the city, with trains that move, estimated from the timetable
- Diagnostics download with the API key redacted
- English, French, German, Spanish, Serbian (Cyrillic and Latin), Italian, Dutch, Portuguese, Polish, Romanian, Danish, Swedish, Bulgarian, Russian, Ukrainian, Hungarian, Slovak, Czech, Slovenian, Latvian and Greek

## Supported networks

| Network | Area | Modes | Real time | Alerts | Data |
|---|---|---|---|---|---|
| [STAR](https://www.star.fr) | Rennes Métropole (France) | Bus, metro (lines a and b) | Yes, with the timetable delay (bus) | Yes, with their level (information, disruption, major disruption) | [data.explore.star.fr](https://data.explore.star.fr) (ODbL), no key needed |
| [Île-de-France Mobilités](https://www.iledefrance-mobilites.fr) | Île-de-France | Metro, RER, Transilien, tram, bus | Yes, with the timetable delay | Yes (general messages of the lines followed) | [PRIM](https://prim.iledefrance-mobilites.fr) (SIRI Lite) + IDFM open data, **free PRIM key required** |
| [TCL](https://www.tcl.fr) | Lyon | Metro, funicular, tram, bus | Yes (estimated or timetable) | Yes | [data.grandlyon.com](https://data.grandlyon.com), **free account required** (key typed as `login:password`) |
| [CTS](https://www.cts-strasbourg.eu) | Strasbourg | Tram, bus | Yes (real time or timetable) | Yes | [api.cts-strasbourg.eu](https://www.cts-strasbourg.eu/fr/portail-open-data/) (SIRI 2.0), **free token required** |
| [ODPT](https://www.odpt.org) | Japan: Tokyo (Toei, Tokyo Metro, Tsukuba Express, Rinkai Line, Tama Monorail), Yokohama, Kyoto | Metro, monorail, train (from the GTFS route types) | Yes for Toei and the Yokohama subway (trip updates) | Yes, except Kyoto | GTFS + GTFS-RT of the [Public Transportation Open Data Center](https://www.odpt.org); Toei needs no key, the other operators a **free ODPT key** |
| [GTFS-JP](https://gtfs-data.jp) | Japan: ten small train and tram networks (Konan, Yamagata Flower Nagai Line, Toyama, Takaoka Manyosen, Akechi, Ise, Asa Coast DMV, Tosaden, Kumamoto tram and electric railway) | Train, tram (the DMV is a bus) | Only for the Toyama city tram and Manyosen (trip updates) | No | GTFS of the [GTFS Data Repository](https://gtfs-data.jp) (CC0, CC BY 4.0 or CC BY 2.1 JP, by network), **no key needed** |
| [Seibu](https://www.seiburailway.jp) | Japan: the 92 stations of Seibu Railway (Tokyo, Saitama) | Train | No (scheduled times only) | No | The official timetable pages of [seibu.ekitan.com](https://seibu.ekitan.com), read page by page by your own Home Assistant, **no key needed** — see [Seibu (Japan)](#seibu-japan) |
| [JR East](https://www.jreast.co.jp) | Japan: the 1,674 stations of JR East (Tokyo, Tohoku, Koshinetsu) and its Shinkansen | Train | No (scheduled times only) | No | The official timetable pages of [timetables.jreast.co.jp](https://timetables.jreast.co.jp), read page by page by your own Home Assistant, **no key needed** — see [JR East (Japan)](#jr-east-japan) |
| [Osaka Metro](https://subway.osakametro.co.jp) | Japan: the 114 stations of Osaka Metro (nine lines, with the Kita-Osaka Kyuko stations of the Midosuji line) | Metro | No (scheduled times only) | No | The official timetable pages of [kensaku.osakametro.co.jp](https://kensaku.osakametro.co.jp/timetable/ja/sp/subway/dia/rail/10), read page by page by your own Home Assistant, **no key needed** — see [Osaka Metro (Japan)](#osaka-metro-japan) |
| [Kobe Municipal Subway](https://kotsu.city.kobe.lg.jp/subway/) | Japan: the 27 stations of the Seishin-Yamate (with the Hokushin) and Kaigan lines | Metro | No (scheduled times only) | No | The official timetable pages of [kotsu.city.kobe.lg.jp](https://kotsu.city.kobe.lg.jp/subway/timetable/), read page by page by your own Home Assistant, **no key needed** — see [Kobe Municipal Subway (Japan)](#kobe-municipal-subway-japan) |
| [Subway open data](#subway-open-data-japan) | Japan: the subways of Fukuoka (3 lines, 36 stations) and Nagoya (6 lines, 87 stations) | Metro | No (scheduled times only) | No | The open timetables of the two cities ([Fukuoka](https://subway.city.fukuoka.lg.jp/subway/about/material.php), CC BY; [Nagoya](https://data.bodik.jp/dataset/231002_7107070000_subway-timetable), CC BY 4.0), downloaded once a day, **no key needed** — see [Subway open data (Japan)](#subway-open-data-japan) |
| **GTFS-RT** | Any network of [transport.data.gouv.fr](https://transport.data.gouv.fr) with a GTFS-RT feed | All (from the GTFS route types) | Yes: trip updates (delays, cancelled trips, skipped stops, extra trips) | When the network publishes service alerts | GTFS + GTFS-RT of the national access point (licences vary by network, mostly ODbL or Licence Ouverte) |
| **GTFS (world)** | Any network of the [Mobility Database](https://mobilitydatabase.org) whose GTFS timetable downloads with no key (about 2,800 networks worldwide, such as SNCB in Belgium) | All (from the GTFS route types) | When the database lists a GTFS-RT trip updates feed (some need a key, sent to them only) | When the network publishes service alerts | GTFS + GTFS-RT feeds listed by the [Mobility Database](https://mobilitydatabase.org) (licences vary by network); a key is optional and only used for real-time feeds that ask for one |

Through GTFS-RT: Toulouse (Tisséo), Montpellier (TaM), Bordeaux (TBM), Nantes (Naolib), Lille (Ilévia), Rouen (Astuce), Nice (Lignes d'Azur), Tours (Fil Bleu), Le Havre (LiA), Angers (Irigo), Brest (Bibus), and many smaller networks — any dataset of the catalogue with both a GTFS file and a GTFS-RT feed. More networks can be added as providers: see [Adding a network](#adding-a-network).

### Bike stations and park-and-rides

| Network | Bike stations | Park-and-rides |
|---|---|---|
| STAR | LE vélo STAR | Yes, with the disabled, electric and car-pool spaces |
| Île-de-France Mobilités | Vélib' | No open data in real time |
| TCL | Vélo'v | Yes, those that are counted |
| CTS | Vélhop | Yes, those of the Eurométropole |
| GTFS-RT | The bike-share systems with stations that the catalogue lists for the same area: about 40 networks, such as Toulouse, Bordeaux, Lille, Marseille, Montpellier, Nantes, Rouen, Nancy or Brest | No national open data in real time |

Free-floating bikes and scooters have no station: they are not offered. When only one source of a network fails (the bikes, or the car parks), its stations are unavailable and the others go on.

### Cities and networks through GTFS-RT

<details>
<summary>Every network the GTFS-RT provider offers, by area</summary>

<!-- networks:start -->
221 networks, from the [transport.data.gouv.fr](https://transport.data.gouv.fr) catalogue (refreshed every week; the setup form always reads the current catalogue).

| City / area | Network | Alerts |
|---|---|---|
| Agglo du Pays de Dreux | [Réseau urbain Linead](https://transport.data.gouv.fr/datasets/dreux-offre-theorique-mobilite-reseau-urbain) | — |
| Agglo Pays d'Issoire | [Réseau urbain Cherpa](https://transport.data.gouv.fr/datasets/cherpa-horaires-lignes-regulieres) | Yes |
| Agglomération d'Agen | [Réseau urbain Tempo Bus](https://transport.data.gouv.fr/datasets/agen-gtfs-urbain) | — |
| Aire Cantilienne | [Réseau urbain et interurbain Aire’MOB](https://transport.data.gouv.fr/datasets/donnees-theoriques-et-temps-reel-du-reseau-airemob-communaute-de-communes-de-laire-cantilienne) | — |
| Alès Agglomération, Allègre-les-Fumades, Bessèges, Bouquet (+9) | [Réseau urbain Alesy](https://transport.data.gouv.fr/datasets/horaires-theoriques-des-lignes-urbaines-et-interurbaines-sur-le-reseau-alesy-gtfs) | — |
| Amiens Métropole | [Réseau urbain Ametis](https://transport.data.gouv.fr/datasets/ametis) | — |
| Angers Loire Métropole | [Réseau urbain Irigo](https://transport.data.gouv.fr/datasets/angers-loire-metropole-reseau-irigo-gtfs-gtfs-rt-siri) | Yes |
| Annemasse-Les Voirons-Agglomération | [Réseau urbain TAC Mobilité](https://transport.data.gouv.fr/datasets/offre-de-transports-reseau-tac-annemasse-agglo) | Yes |
| Ardenne Métropole | [Réseau urbain TAC](https://transport.data.gouv.fr/datasets/fr-200052264-t0002-0000-1) | — |
| Arles-Crau-Camargue-Montagnette | [Réseau urbain Envia](https://transport.data.gouv.fr/datasets/donnees-statiques-et-temps-reels-reseau-envia) | — |
| Arras | [Réseau urbain Artis](https://transport.data.gouv.fr/datasets/reseau-de-transport-artis) | — |
| Auray Quiberon Terre Atlantique | [Réseau urbain Glazgo](https://transport.data.gouv.fr/datasets/reseau-urbain-glazgo) | Yes |
| Auxerrois | [Réseau urbain Léo](https://transport.data.gouv.fr/datasets/reseau-de-transports-en-commun-de-la-communaute-dagglomeration-de-lauxerrois) | Yes |
| Bagnères-de-Bigorre, Barèges, Campan | [Navettes Bagnères-de-Bigorre - La Mongie](https://transport.data.gouv.fr/datasets/horaires-theoriques-et-temps-reel-des-navettes-de-la-ligne-bagneres-la-mongie-gtfs-gtfs-rt) | — |
| Bar-le-Duc - Sud Meuse | [Réseau urbain TUB](https://transport.data.gouv.fr/datasets/fr-200052264-t0003-0000-1) | — |
| Bassin d'Aubenas | [Réseau urbain Tout'enbus](https://transport.data.gouv.fr/datasets/donnees-theoriques-et-temps-reel) | Yes |
| Bassin de Bourg-en-Bresse | [Réseau urbain Rubis](https://transport.data.gouv.fr/datasets/rubis-grand-bourg-mobilites-offre-de-transport-theorique-et-temps-reel) | — |
| Bassin de Pont-à-Mousson | [Réseau urbain Le Bus](https://transport.data.gouv.fr/datasets/fr-200052264-t0023-0000-1) | — |
| Beaune, Côte et Sud - Communauté Beaune-Chagny-Nolay | [Réseau urbain Côte&Bus](https://transport.data.gouv.fr/datasets/offre-de-transport-de-la-c-a-beaune-cote-sud-gtfs) | — |
| Beauvaisis | [Réseau interurbain et TAD zonal Corolis](https://transport.data.gouv.fr/datasets/donnees-theoriques-et-temps-reel-du-reseau-corolis-interurbain-communaute-dagglomeration-du-beauvaisis) | — |
| Beauvaisis | [Réseau urbain Corolis](https://transport.data.gouv.fr/datasets/donnees-theoriques-et-temps-reel-du-reseau-corolis-urbain-communaute-dagglomeration-du-beauvaisis) | — |
| Béziers-Méditerranée | [Réseau urbain beeMob](https://transport.data.gouv.fr/datasets/horaires-theoriques-et-temps-reel-du-reseau-de-transports-beemob-beziers-mediterranee) | — |
| Blois Agglopolys | [Réseau urbain Azalys](https://transport.data.gouv.fr/datasets/agglopolys-offre-theorique-mobilite-reseau-urbain-azalys-de-blois) | — |
| Bordeaux Métropole | [Réseau urbain et scolaire TBM](https://transport.data.gouv.fr/datasets/offres-de-services-bus-tram-et-scolaire-au-format-gtfs-netex-gtfs-rt-siri-lite) | Yes |
| Bordeaux, Mérignac | [Navette Aéroport de Bordeaux](https://transport.data.gouv.fr/datasets/horaires-theoriques-et-temps-reel-du-reseau-bordeaux-navettes-aeroport-30-direct-gtfs-gtfs-rt) | Yes |
| Boulonnais | [Réseau urbain Marinéo](https://transport.data.gouv.fr/datasets/horaires-theoriques-et-temps-reel-du-reseau-de-transport-marineo) | Yes |
| Bourges Plus, Fussy, Pigny, Saint-Florent-sur-Cher | [Réseau urbain AggloBus](https://transport.data.gouv.fr/datasets/agglobus-offre-theorique-mobilite-reseau-urbain-de-bourges) | Yes |
| Brest Métropole | [Réseau urbain Bibus](https://transport.data.gouv.fr/datasets/horaires-theoriques-et-temps-reel-des-bus-et-tramways-circulant-sur-le-territoire-de-brest-metropole) | Yes |
| Bretagne | [Réseau interurbain BreizhGo Car](https://transport.data.gouv.fr/datasets/breizhgo-car) | — |
| Cannes Pays de Lérins | [Réseau urbain Palmbus](https://transport.data.gouv.fr/datasets/horaires-theoriques-et-temps-reel-gtfs-gtfs-rt-du-reseau-palmbus-cannes-pays-de-lerins) | — |
| Carcassonne Agglo | [Réseau urbain RTCA](https://transport.data.gouv.fr/datasets/reseau-rtca) | — |
| Caux - Austreberthe | [Réseau urbain MOCA](https://transport.data.gouv.fr/datasets/moca-communaute-de-communes-caux-austreberthe) | — |
| Caux Seine Agglo | [Réseau urbain REZO'BUS](https://transport.data.gouv.fr/datasets/reseau-urbain-caux-seine-mobilite-rezobus) | Yes |
| Cavalaire-sur-Mer | [Réseau urbain estival Cavalaire](https://transport.data.gouv.fr/datasets/golfe-de-saint-tropez-donnees-mobilite-tc-cavalaire-ete) | — |
| Cavalaire-sur-Mer | [Réseau urbain hivernal Cavalaire](https://transport.data.gouv.fr/datasets/golfe-de-saint-tropez-donnees-mobilite-tc-cavalaire-sur-mer-hiver) | — |
| Centre de la Martinique | [Réseau urbain de la zone Centre (CACEM)](https://transport.data.gouv.fr/datasets/gtfs-urbain-de-la-zone-centre) | — |
| Centre Littoral | [Réseau urbain Agglobus](https://transport.data.gouv.fr/datasets/agence-agglobus) | — |
| Centre-Val de Loire | [Réseau interurbain Rémi](https://transport.data.gouv.fr/datasets/remi-offre-theorique-mobilite-reseau-interurbain-regional) | Yes |
| Challans-Gois Communauté | [Réseau urbain Yolé](https://transport.data.gouv.fr/datasets/reseau-transport-urbain-yole-bus-gtfs-1) | Yes |
| Châlons-en-Champagne | [Réseau urbain SITAC](https://transport.data.gouv.fr/datasets/fr-200052264-t0005-0000-1) | — |
| Chartres Métropole | [Réseau Filibus](https://transport.data.gouv.fr/datasets/reseau-filibus) | — |
| Chinon | [Navette estivale CVL Mobilité](https://transport.data.gouv.fr/datasets/reseau-cvlmobilite-plan-de-transport-theorique-la-navette-lete-a-chinon-format-gtfs) | — |
| Chinon, Vienne et Loire | [Réseau urbain CVL Mobilité](https://transport.data.gouv.fr/datasets/reseau-cvlmobilite-plan-de-transport-theorique-ligne-a-format-gtfs) | — |
| Cholet Agglomération | [Réseau urbain Choletbus](https://transport.data.gouv.fr/datasets/horaires-theoriques-reseau-choletbus) | Yes |
| CIVIS | [Réseau urbain Alternéo](https://transport.data.gouv.fr/datasets/donnees-du-reseau-alterneo) | — |
| Clermont Auvergne Métropole | [Réseau urbain T2C](https://transport.data.gouv.fr/datasets/syndicat-mixte-des-transports-en-commun-de-lagglomeration-clermontoise-smtc-ac-reseau-t2c-gtfs-gtfs-rt) | — |
| Clermontois | [Réseau urbain Le Bus](https://transport.data.gouv.fr/datasets/donnees-theoriques-et-temps-reel-du-reseau-le-bus-communaute-de-communes-du-clermontois) | — |
| Coeur de Flandre | [Réseau urbain Hop Bus](https://transport.data.gouv.fr/datasets/hop-bus-le-reseau-100-gratuit-du-coeur-de-flandre) | Yes |
| Coeur de Loire | [Réseau urbain Papillon](https://transport.data.gouv.fr/datasets/donnees-du-reseau-de-bus-papillon-a-cosne-cours-sur-loire) | Yes |
| Coeur du Var | [Réseau urbain Le TACO](https://transport.data.gouv.fr/datasets/le-taco-1) | — |
| Coeur du Var | [Réseau urbain OZ'CAR](https://transport.data.gouv.fr/datasets/ozcar-navette-intercommunale) | — |
| Cogolin | [Réseau saisonnier ligne Cogolin](https://transport.data.gouv.fr/datasets/golfe-de-saint-tropez-donnees-mobilite-tc-ligne-cogolin) | — |
| Cotentin | [Réseau urbain Cap Cotentin](https://transport.data.gouv.fr/datasets/horaires-theoriques-et-en-temps-reel-des-bus-et-autocars-circulant-sur-le-reseau-cap-cotentin) | Yes |
| Creil Sud Oise | [Réseau urbain AXO](https://transport.data.gouv.fr/datasets/donnees-theoriques-et-temps-reel-du-reseau-axo-communaute-dagglomeration-creil-sud-oise) | — |
| Dijon Métropole | [Réseau urbain DiviaMobilités](https://transport.data.gouv.fr/datasets/gtfs-diviamobilites) | — |
| Dombes Saône Vallée | [Réseau urbain Saônibus](https://transport.data.gouv.fr/datasets/saonibus-horaires-theoriques-et-temps-reel-du-reseau-de-transport-urbain-de-la-cc-dsv) | — |
| Dracénie Provence Verdon Agglomération | [Réseau urbain TEDbus](https://transport.data.gouv.fr/datasets/reseau-tedbus-lignes-regulieres-dracenie-provence-verdon-agglomeration) | Yes |
| Dunkerque | [Réseau urbain DK'BUS](https://transport.data.gouv.fr/datasets/offre-de-transports-reseau-dk-bus-de-la-communaute-urbaine-de-dunkerque-gtfs) | — |
| Epernay, Coteaux et Plaine de Champagne | [Réseau urbain Mouvéo](https://transport.data.gouv.fr/datasets/fr-200052264-t0012-0000-1) | — |
| Epinal | [Réseau urbain Imagine](https://transport.data.gouv.fr/datasets/fr-200052264-t0009-0000-1) | — |
| Espace Sud de la Martinique | [Réseau urbain de la zone Sud (CAESM)](https://transport.data.gouv.fr/datasets/gtfs-urbain-de-la-zone-sud) | Yes |
| Estérel Côte d'Azur Agglomération | [Réseau urbain Le Bus](https://transport.data.gouv.fr/datasets/reseau-transport-urbain-le-bus) | Yes |
| Evreux Portes de Normandie | [Réseau urbain Transurbain](https://transport.data.gouv.fr/datasets/transurbain-evreux-portes-de-normandie) | — |
| Fécamp Caux Littoral Agglomération | [Réseau urbain Ficibus](https://transport.data.gouv.fr/datasets/ficibus-fecamp-caux-littoral) | — |
| Figeac | [Réseau urbain Figeac - Le Bus](https://transport.data.gouv.fr/datasets/horaires-theoriques-du-reseau-figeac-le-bus-gtfs) | Yes |
| Flers Agglo | [Réseau scolaire de Flers](https://transport.data.gouv.fr/datasets/reseau-nemus) | — |
| Flers Agglo | [Réseau urbain Nemus](https://transport.data.gouv.fr/datasets/donnees-theoriques-du-reseau-urbain-de-flers-agglo-au-format-gtfs) | — |
| Forbach Porte de France | [Réseau urbain Forbus](https://transport.data.gouv.fr/datasets/fr-200052264-t0007-0000-1) | — |
| Fougères Agglomération | [Réseau urbain SURF](https://transport.data.gouv.fr/datasets/reseau-urbain-surf) | — |
| France | [Réseau SNCF TGV, Intercités et TER](https://transport.data.gouv.fr/datasets/horaires-sncf) | Yes |
| France | [Réseau européen AVE Renfe](https://transport.data.gouv.fr/datasets/horaires-ave-espagne-france) | — |
| France | [Réseau européen Eurostar](https://transport.data.gouv.fr/datasets/eurostar-gtfs-plan-de-transport-et-temps-reel) | Yes |
| France | [Réseau européen FlixBus et FlixTrain](https://transport.data.gouv.fr/datasets/flixbus-horaires-theoriques-du-reseau-europeen-1) | — |
| France | [Réseau national Trenitalia France](https://transport.data.gouv.fr/datasets/horaires-des-trains-trenitalia-france) | — |
| Gap-Tallard-Durance | [Réseau urbain L'Agglo en Bus](https://transport.data.gouv.fr/datasets/horaires-theoriques-et-temps-reels-du-reseau-de-transports-lagglo-en-bus-communaute-dagglomeration-gap-tallard-durance) | — |
| Gard Rhodanien | [Réseau urbain UGGO](https://transport.data.gouv.fr/datasets/donnees-transport-2024) | — |
| Giverny, Vernon | [Navette estivale SNGO! Giverny Vernon - Gare SNCF](https://transport.data.gouv.fr/datasets/giverny-vernon-gare-sncf) | — |
| Golfe du Morbihan - Vannes Agglomération | [Réseau urbain Kicéo](https://transport.data.gouv.fr/datasets/reseau-urbain-kiceo) | — |
| Grand Angoulême | [Réseau urbain Möbius](https://transport.data.gouv.fr/datasets/horaires-theoriques-et-temps-reel-reseau-mobius) | — |
| Grand Auch Coeur de Gascogne | [Réseau urbain Alliance](https://transport.data.gouv.fr/datasets/gtfs-reseau-alliance-bus-grand-auch) | Yes |
| Grand Avignon | [Réseau urbain Orizo](https://transport.data.gouv.fr/datasets/reseau-orizo-grand-avignon) | — |
| Grand Calais Terres et Mers, Guînes | [Réseau urbain SITAC](https://transport.data.gouv.fr/datasets/horaires-theoriques-et-temps-reel-aux-formats-gtfs-et-gtfs-rt-du-reseau-sitac) | Yes |
| Grand Chambéry | [Réseau urbain Synchro Bus](https://transport.data.gouv.fr/datasets/arrets-et-horaires-theoriques-bus-temps-reel) | Yes |
| Grand Châtellerault | [Réseau urbain TAC](https://transport.data.gouv.fr/datasets/donnees-tac-reseau-de-transport-de-grand-chatellerault-2025) | — |
| Grand Dole | [Réseau urbain Grandole Mobilités](https://transport.data.gouv.fr/datasets/reseau-de-transport-du-grand-dole) | — |
| Grand Lac | [Réseau urbain Ondéa](https://transport.data.gouv.fr/datasets/ctlb-donnees-theoriques-et-rt-aix-les-bains-lac-du-bourget) | Yes |
| Grand Longwy Agglomération | [Réseau urbain TGL](https://transport.data.gouv.fr/datasets/horaires-theoriques-du-reseau-tgl) | — |
| Grand Poitiers | [Réseau urbain Vitalis](https://transport.data.gouv.fr/datasets/mobilite-offre-de-transport-du-reseau-bus-gtfs-gtfs-rt) | — |
| Grand Reims | [Réseau urbain Grand Reims Mobilités](https://transport.data.gouv.fr/datasets/offre-de-transport-du-reseau-grand-reims-mobilites-communaute-urbaine-du-grand-reims) | — |
| Grand Verdun | [Réseau urbain Rezo](https://transport.data.gouv.fr/datasets/fr-200052264-t0011-0000-1) | — |
| Granville, Terre et Mer | [Réseau urbain Néva](https://transport.data.gouv.fr/datasets/neva-granville-terre-et-mer) | Yes |
| Grenoble-Alpes-Métropole | [Réseau urbain TAG](https://transport.data.gouv.fr/datasets/horaires-theoriques-du-reseau-tag) | — |
| Grimaud | [Navette estivale Grimaud](https://transport.data.gouv.fr/datasets/golfe-de-saint-tropez-donnees-mobilite-tc-navette-estivale-grimaud) | — |
| Guingamp-Paimpol Agglomération de l'Armor à l'Argoat | [Réseau urbain et scolaire Guingamp-Paimpol Mobilité](https://transport.data.gouv.fr/datasets/reseau-urbain-scolaire-guingamp-paimpol-mobilite) | — |
| Haguenau | [Réseau urbain Ritmo](https://transport.data.gouv.fr/datasets/horaires-theoriques-et-temps-reel-du-reseau-ritmo-haguenau-gtfs-gtfs-rt) | — |
| Haut Val de Sèvre | [Réseau urbain Fil Bus](https://transport.data.gouv.fr/datasets/fil-bus-saint-maixentais) | Yes |
| Haut-Rhin | [Réseau interurbain Fluo Grand-Est - Haut-Rhin (68)](https://transport.data.gouv.fr/datasets/offre-de-transport-du-reseau-fluo-grand-est-haut-rhin-68) | Yes |
| Hérault-Méditerranée | [Réseau urbain Cap’Bus](https://transport.data.gouv.fr/datasets/gtfs-capbus) | — |
| Huez | [Navettes hivernales de l'Alpe d'Huez](https://transport.data.gouv.fr/datasets/horaires-theoriques-et-temps-reel-des-navettes-hivernales-de-lalpe-dhuez-gtfs-gtfs-rt) | — |
| Ile de Ré | [Réseau urbain RespiRé](https://transport.data.gouv.fr/datasets/horaires-theoriques-et-temps-reel-du-reseau-respire-ile-de-re-gtfs-gtfs-rt) | — |
| Île-de-France | [CDG Express - données non définitives](https://transport.data.gouv.fr/datasets/gtfs-et-gtfs-rt-cdg-express-donnees-non-encore-definitives) | Yes |
| Intercom Bernay Terres de Normandie | [Réseau urbain l'Bus](https://transport.data.gouv.fr/datasets/reseau-transport-urbain-de-bernay) | Yes |
| Isère | [Navettes saisonnières Transaltitude - Isère](https://transport.data.gouv.fr/datasets/desserte-des-stations-de-ski-iseroises-transaltitude-38) | — |
| Isère | [Réseau interurbain - Isère (38)](https://transport.data.gouv.fr/datasets/reseau-interurbain-cars-region-isere-38-1) | Yes |
| La Croix-Valmer | [Réseau urbain La Croix Valmer](https://transport.data.gouv.fr/datasets/golfe-de-saint-tropez-donnees-mobilite-tc-ligne-de-la-croix-valmer) | — |
| La Réunion | [Réseau interurbain Car Jaune](https://transport.data.gouv.fr/datasets/horaires-theoriques-au-format-gtfs-et-horaires-temps-reel-au-format-gtfs-rt-du-reseau-car-jaune-a-la-reunion) | Yes |
| Lamballe Terre et Mer | [Réseau urbain Distribus](https://transport.data.gouv.fr/datasets/reseau-urbain-distribus) | — |
| Lannion-Trégor Communauté | [Réseau urbain Tilt](https://transport.data.gouv.fr/datasets/tilt-lannion-tregor-communaute) | — |
| Lavaur | [Réseau urbain LISATIS](https://transport.data.gouv.fr/datasets/reseau-de-transport-urbain-lisatis) | — |
| Le Gesnois Bilurien, Maine Coeur de Sarthe, Orée de Bercé - Belinois, Champagne Conlinoise et du Pays de Sillé (+2) | [Réseau urbain Illygo](https://transport.data.gouv.fr/datasets/reseau-urbain-illygo) | Yes |
| Le Grand Narbonne | [Réseau urbain Citibus](https://transport.data.gouv.fr/datasets/offre-de-transport-communaute-dagglomeration-le-grand-narbonne) | Yes |
| Le Havre Seine Métropole | [Réseau urbain LiA](https://transport.data.gouv.fr/datasets/reseau-de-transport-en-commun-lia-gtfs-siri) | Yes |
| Le Mans Métropole | [Réseau urbain SETRAM](https://transport.data.gouv.fr/datasets/gtfs-du-reseau-des-transports-bus-et-tramway-setram-circulant-sur-le-territoire-le-mans-metropole) | — |
| Le Muretain Agglo, Sicoval, Le Grand Ouest Toulousain, Coteaux Bellevue (+1) | [Réseau urbain Tisséo](https://transport.data.gouv.fr/datasets/tisseo-reseau-transport-urbain-toulousain) | Yes |
| Lens - Liévin | [Réseau urbain TADAO](https://transport.data.gouv.fr/datasets/gtfs-tadao) | — |
| Les Avanchers-Valmorel | [Navettes saisonnières Valmobus](https://transport.data.gouv.fr/datasets/horaires-theoriques-et-temps-reel-de-la-station-de-ski-valmorel-gtfs-gtfs-rt) | — |
| Liancourtois | [Réseau urbain et TAD zonal Libellule](https://transport.data.gouv.fr/datasets/donnees-theoriques-et-temps-reel-du-reseau-le-libellule-communaute-du-liancourtois-la-vallee-doree) | — |
| Lisieux Normandie | [Réseau urbain Astrobus](https://transport.data.gouv.fr/datasets/astrobus-lisieux-normandie) | — |
| Loire Forez Agglomération | [Cars Région Loire - lignes 19 et 32](https://transport.data.gouv.fr/datasets/flux-gtfs-realtime-des-lignes-cars-region-loire-l19-et-l32-fournis-par-pysae) | — |
| Lorient Agglomération | [Réseau urbain Izilo](https://transport.data.gouv.fr/datasets/horaires-theoriques-du-reseau-izilo-format-gtfs-de-lorient-agglomeration) | Yes |
| Luberon Monts de Vaucluse | [Réseau urbain Cmonbus](https://transport.data.gouv.fr/datasets/gtfs-reseau-cmonbus) | Yes |
| Lunel Agglo | [Réseau urbain Olé](https://transport.data.gouv.fr/datasets/offre-de-transport-du-reseau-ole-lunel-agglo-gtfs-gtfs-rt-netex) | — |
| Mayenne | [Réseau urbain May'bus](https://transport.data.gouv.fr/datasets/horaires-theoriques-et-temps-reel-du-reseau-maybus-mayenne-gtfs-gtfs-rt) | Yes |
| Mende | [Réseau urbain TUM](https://transport.data.gouv.fr/datasets/horaires-theoriques-et-temps-reel-du-reseau-max-mende-mobilites-bus-gtfs-gtfs-rt) | Yes |
| Métropole du Grand Nancy | [Réseau urbain Stan](https://transport.data.gouv.fr/datasets/fr-200052264-t0034-0000-1) | — |
| Métropole Européenne de Lille | [Réseau urbain ilévia](https://transport.data.gouv.fr/datasets/ilevia-localisation-des-arrets-bus-metro-et-tram-gtfs) | — |
| Métropole Nice Côte d'Azur | [Réseau urbain Lignes d'Azur](https://transport.data.gouv.fr/datasets/donnees-statiques-et-dynamiques-du-reseau-de-transport-lignes-dazur) | — |
| Métropole Rouen Normandie | [Réseau urbain Astuce](https://transport.data.gouv.fr/datasets/donnees-statiques-et-temps-reel-du-reseau-astuce-metropole-rouen-normandie) | Yes |
| Métropole Toulon-Provence-Méditerranée | [Réseau urbain Mistral](https://transport.data.gouv.fr/datasets/reseau-de-transport-urbain-de-la-metropole-toulon-provence-mediterranee) | Yes |
| Metz Métropole | [Réseau urbain Le Met'](https://transport.data.gouv.fr/datasets/fichiers-gtfs-eurometropole-de-metz) | — |
| Miribel et du Plateau | [Réseau urbain Colibri](https://transport.data.gouv.fr/datasets/colibri-horaires-theoriques-et-temps-reel-du-reseau-de-transport-urbain-de-la-ccmp) | — |
| Montélimar Agglomération | [Réseau urbain Montelibus](https://transport.data.gouv.fr/datasets/horaires-montelibus) | — |
| Montluçon Communauté | [Réseau urbain Maelis](https://transport.data.gouv.fr/datasets/horaires-theoriques-et-reel-du-reseau-maelis-montlucon-communaute-gtfs) | — |
| Montpellier Méditerranée Métropole | [Réseau urbain TaM](https://transport.data.gouv.fr/datasets/offre-de-transport-tam-en-temps-reel-gtfs-rt-urbain-et-suburbain) | Yes |
| Moselle et Madon, Pays du Sel et du Vermois, Bassin de Pompey, Métropole du Grand Nancy | [Réseau urbain SUB - Nancy](https://transport.data.gouv.fr/datasets/fr-200052264-t0039-0000-1) | — |
| Moulins Communauté | [Réseau urbain Aléo](https://transport.data.gouv.fr/datasets/donnees-du-reseau-de-transport-aleo) | Yes |
| Mulhouse Alsace Agglomération | [Réseau urbain Solea](https://transport.data.gouv.fr/datasets/fr-200052264-t0014-0000-1) | Yes |
| Nantes Métropole | [Réseau urbain Naolib](https://transport.data.gouv.fr/datasets/reseau-de-transports-collectifs-naolib) | Yes |
| Nîmes Métropole | [Réseau urbain Tango](https://transport.data.gouv.fr/datasets/offre-de-transport-du-reseau-tango-de-nimes-metropole-gtfs-gtfs-rt) | — |
| Nogent-le-Rotrou | [Réseau urbain Nosbus](https://transport.data.gouv.fr/datasets/reseau-urbain-nosbus) | Yes |
| Normandie | [Agrégat des réseaux urbains et interurbains de Normandie](https://transport.data.gouv.fr/datasets/base-de-donnees-multimodale-des-reseaux-de-transport-public-normands) | — |
| Occitanie | [Réseau interurbain liO Occitanie](https://transport.data.gouv.fr/datasets/reseau-lio-occitanie) | — |
| Oloron-Sainte-Marie | [Réseau urbain La Navette Oloron Sainte-Marie](https://transport.data.gouv.fr/datasets/horaires-theoriques-et-temps-reel-du-reseau-oloron-sainte-marie-la-navette-gtfs-gtfs-rt) | Yes |
| Orléans Métropole | [Réseau urbain TAO](https://transport.data.gouv.fr/datasets/gtfs-netex-et-gtfs-rt-reseau-tao-orleans-metropole) | — |
| Pays Basque, Ondres, Saint-Martin-de-Seignanx, Tarnos | [Réseau interurbain TXIK TXAK](https://transport.data.gouv.fr/datasets/offre-transport-du-reseau-txik-txak) | — |
| Pays d'Evian Vallée d'Abondance | [Réseau urbain EVA'D](https://transport.data.gouv.fr/datasets/donnees-du-reseau-evad-1) | — |
| Pays d'Oise et d'Halatte | [Réseau urbain TOHM](https://transport.data.gouv.fr/datasets/donnees-theoriques-et-temps-reel-du-reseau-tohm-communaute-de-communes-des-pays-doise-et-dhalatte) | — |
| Pays d'Orange en Provence | [Réseau urbain TCVO](https://transport.data.gouv.fr/datasets/transport-en-commun-de-la-ville-dorange-ccpop-1) | — |
| Pays de Honfleur-Beuzeville | [Réseau urbain Hobus](https://transport.data.gouv.fr/datasets/hobus-honfleur) | — |
| Pays de l'Or | [Réseau urbain Transp’Or](https://transport.data.gouv.fr/datasets/offre-transport-en-commun-du-reseau-transpor-gtfs) | — |
| Pays de la Loire | [Réseau interurbain Aléop - Pays de la Loire](https://transport.data.gouv.fr/datasets/arrets-horaires-et-circuits-des-lignes-de-transports-aleop-1) | Yes |
| Pays de Landerneau-Daoulas | [Réseau urbain Ar bus](https://transport.data.gouv.fr/datasets/ar-bus-landerneau-daoulas-transport) | — |
| Pays de Saint Malo Agglomération | [Réseau urbain MAT](https://transport.data.gouv.fr/datasets/reseau-urbain-mat) | — |
| Pays de Saint-Omer | [Réseau urbain Mouvéo](https://transport.data.gouv.fr/datasets/transports-en-commun-audomarois-1) | — |
| Pays de Sainte-Odile | [Réseau urbain Pass'O](https://transport.data.gouv.fr/datasets/fr-200052264-t0041-0000-1) | — |
| Pays de Valois | [Réseau urbain Mobi](https://transport.data.gouv.fr/datasets/donnees-theoriques-et-temps-reel-du-reseau-mobi-communaute-de-communes-du-pays-de-valois) | — |
| Pays des Ecrins | [Réseau urbain Pays des Ecrins](https://transport.data.gouv.fr/datasets/transports-en-commun-pays-des-ecrins) | — |
| Pays du Sel et du Vermois | [Navette de la CC Sel et Vermois](https://transport.data.gouv.fr/datasets/offre-de-transport-du-reseau-de-la-communaute-de-communes-des-pays-du-sel-et-du-vermois) | — |
| Pays Nord Martinique | [Réseau urbain de la zone Nord (CAP NORD)](https://transport.data.gouv.fr/datasets/gtfs-urbain-de-la-zone-nord-cap-nord) | — |
| Pays Noyonnais | [Réseau urbain Lib'Bus](https://transport.data.gouv.fr/datasets/donnees-theoriques-et-temps-reel-du-reseau-libbus-communaute-de-communes-du-pays-noyonnais) | — |
| Pays Sabolien | [Réseau urbain Réso](https://transport.data.gouv.fr/datasets/reseau-urbain-reso) | Yes |
| Perpignan Méditerranée Métropole | [Réseau urbain et scolaire Sankéo](https://transport.data.gouv.fr/datasets/gtfs-sankeo) | Yes |
| Plaine d'Estrées | [Réseau urbain Hoplà](https://transport.data.gouv.fr/datasets/donnees-theoriques-du-reseau-hopla-communaute-de-communes-de-la-plaine-destrees) | — |
| Pontivy Communauté | [Réseau urbain PondiBUS](https://transport.data.gouv.fr/datasets/reseau-urbain-pondibus) | Yes |
| Porte de l'Isère | [Réseau urbain Ruban](https://transport.data.gouv.fr/datasets/reseau-ruban) | — |
| Portes de France-Thionville, Val de Fensch, Rives de Moselle, Cattenom et Environs (+2) | [Réseau urbain TeMo'b](https://transport.data.gouv.fr/datasets/offre-de-transport-du-reseau-temob-syndicat-mixte-des-transports-urbains-thionville-fensch) | — |
| Presqu'île de Guérande Atlantique | [Réseau urbain et scolaire Lila Presqu'ile](https://transport.data.gouv.fr/datasets/reseau-urbain-scolaire-lila) | Yes |
| Quimper Bretagne Occidentale | [Réseau urbain Qub](https://transport.data.gouv.fr/datasets/horaires-theoriques-et-du-reseau-de-transports-qub-transports-urbains-de-quimper-bretagne-occidentale) | Yes |
| Quimperlé Communauté | [Réseau urbain TBK](https://transport.data.gouv.fr/datasets/tbk-offre-theorique-et-temps-reel-du-reseau-de-transports-du-pays-de-quimperle) | Yes |
| Ramatuelle | [Navette estivale Ramatuelle](https://transport.data.gouv.fr/datasets/golfe-de-saint-tropez-donnees-mobilite-tc-navette-estivale-ramatuelle) | — |
| Rayol-Canadel-sur-Mer | [Réseau saisonnier Le Rayol Canadel sur Mer](https://transport.data.gouv.fr/datasets/golfe-de-saint-tropez-donnees-mobilite-tc-ligne-le-rayol-canadel-sur-mer) | — |
| Région de Compiègne et de la Basse Automne | [Réseau interurbain TIC](https://transport.data.gouv.fr/datasets/donnees-theoriques-et-temps-reel-du-reseau-tic-interurbain-communaute-dagglomeration-de-la-region-de-compiegne-et-de-la-basse-automne) | — |
| Région de Compiègne et de la Basse Automne | [Réseau urbain TIC](https://transport.data.gouv.fr/datasets/donnees-theoriques-et-temps-reel-du-reseau-tic-urbain-communaute-dagglomeration-de-la-region-de-compiegne-et-de-la-basse-automne) | — |
| Région Dieppoise | [Réseau urbain DeepMob](https://transport.data.gouv.fr/datasets/deepmob-dieppe-maritime) | — |
| Région Sud — Provence-Alpes-Côte d’Azur | [Réseau interurbain Express ZOU !](https://transport.data.gouv.fr/datasets/lignes-des-reseaux-transport-zou-provence-alpes-cote-d-azur-express-3-3) | Yes |
| Région Sud — Provence-Alpes-Côte d’Azur | [Réseau interurbain bus Proximité ZOU !](https://transport.data.gouv.fr/datasets/lignes-des-reseaux-transport-zou-provence-alpes-cote-d-azur-proximite-3-3) | Yes |
| Région Sud — Provence-Alpes-Côte d’Azur | [Trains régionaux ZOU ! - Transdev Rail Sud Intermétropole](https://transport.data.gouv.fr/datasets/zou) | — |
| Région Sud — Provence-Alpes-Côte d’Azur | [Trains régionaux ZOU !](https://transport.data.gouv.fr/datasets/trains-zou-en-provence-alpes-cote-dazur) | Yes |
| Rennes Métropole | [Réseau urbain STAR](https://transport.data.gouv.fr/datasets/versions-des-horaires-theoriques-des-lignes-de-bus-et-de-metro-du-reseau-star-dans-les-formats-gtfs-et-netex-ainsi-que-les-urls-dacces-au-gtfs-rt-1) | Yes |
| Riom Limagne et Volcans | [Réseau urbain RLV Mobilités](https://transport.data.gouv.fr/datasets/horaires-rlv-mobilites) | — |
| Rives de Moselle | [Réseau urbain Riv'Connect](https://transport.data.gouv.fr/datasets/offre-de-transport-du-reseau-rivconnect-communaute-de-communes-rives-de-moselle) | — |
| Riviera Française | [Réseau urbain Zest](https://transport.data.gouv.fr/datasets/horaires-reseau-zest) | — |
| Roannais Agglomération | [Réseau urbain Star](https://transport.data.gouv.fr/datasets/star-horaires-theoriques-et-temps-reel-du-reseau-de-transport-urbain-de-roannais-agglomeration) | — |
| Roche aux Fées Communauté | [Réseau Mobilifées](https://transport.data.gouv.fr/datasets/offre-de-transport-du-reseau-mobilifees-roche-aux-fees-communaute) | — |
| Rosny-sous-Bois | [Réseau urbain Titus](https://transport.data.gouv.fr/datasets/horaires-theoriques-et-temps-reel-du-reseau-titus-rosny-sous-bois-gtfs-gtfs-rt) | Yes |
| Rumilly Terre de Savoie | [Réseau urbain Jybus](https://transport.data.gouv.fr/datasets/offre-de-transports-jybus-a-rumilly) | — |
| Sablons | [Réseau urbain Sablons Bus](https://transport.data.gouv.fr/datasets/donnees-theoriques-et-temps-reel-du-reseau-sablons-bus-communaute-de-communes-des-sablons) | — |
| Saint-Avold Synergie | [Réseau urbain Transavold](https://transport.data.gouv.fr/datasets/fr-200052264-t0015-0000-1) | — |
| Saint-Dié-des-Vosges | [Réseau urbain Sylvia](https://transport.data.gouv.fr/datasets/fr-200052264-t0016-0000-1) | Yes |
| Saint-Étienne Métropole | [Réseau urbain STAS](https://transport.data.gouv.fr/datasets/horaires-du-reseau-stas) | — |
| Saint-Louis Agglomération | [Réseau urbain Distribus](https://transport.data.gouv.fr/datasets/fr-200052264-t0017-0000-1) | — |
| Saint-Sulpice-la-Pointe | [Réseau urbain ST SULPICE LA POINTE](https://transport.data.gouv.fr/datasets/reseau-de-transport-urbain-de-la-ville-de-st-sulpice-la-pointe) | — |
| Saint-Tropez | [Réseau urbain Navette Saint-Tropez](https://transport.data.gouv.fr/datasets/golfe-de-saint-tropez-donnees-mobilite-tc-navette-reguliere-saint-tropez) | — |
| Saintes - Grandes Rives - L'Agglo | [Réseau urbain Buss](https://transport.data.gouv.fr/datasets/horaires-theoriques-et-temps-reel-du-reseau-buss-saintes-gtfs-gtfs-rt) | — |
| Sarlat-la-Canéda | [Réseau urbain Sarlat Bus](https://transport.data.gouv.fr/datasets/horaires-theoriques-et-temps-reel-du-reseau-sarlatbus-gtfs-gtfs-rt) | — |
| Seine Normandie Agglomération | [Réseau urbain SNgo!](https://transport.data.gouv.fr/datasets/sngo-vernon-les-andelys-seine-normandie-agglo) | — |
| Seine-Eure | [Réseau urbain et scolaire SEMO](https://transport.data.gouv.fr/datasets/semo-val-de-reuil-louviers-seine-eure-agglo) | — |
| Sélestat | [Réseau urbain ELSA](https://transport.data.gouv.fr/datasets/offre-de-transport-du-reseau-elsa-petr-selestat-alsace-centrale) | — |
| Sète Agglopôle Méditerranée | [Réseau urbain Sète Agglopole Mobilité](https://transport.data.gouv.fr/datasets/reseau-bus-sete-agglopole-mobilite) | Yes |
| Spelunca-Liamone | [Réseau urbain U Vagabondu](https://transport.data.gouv.fr/datasets/u-vagabondu) | Yes |
| Sud | [Réseau urbain CarSud](https://transport.data.gouv.fr/datasets/referentiel-topologique-reseau-carsud) | — |
| Sud Corse | [Réseau urbain A Citadina](https://transport.data.gouv.fr/datasets/reseau-a-citadina-porto-vecchio-horaires-theoriques-et-temps-reel) | Yes |
| Sud Estuaire | [Réseau urbain Brévibus](https://transport.data.gouv.fr/datasets/reseau-urbain-brevibus) | Yes |
| Tarbes-Lourdes-Pyrénées | [Réseau urbain TLP](https://transport.data.gouv.fr/datasets/horaires-theoriques-du-reseau-tarbes-lourdes-tlp-mobilites-gtfs) | — |
| Terres Touloises | [Réseau urbain Colibri](https://transport.data.gouv.fr/datasets/fr-200052264-t0027-0000-1) | — |
| Territoire de Lunéville à Baccarat | [Réseau urbain Lunéo](https://transport.data.gouv.fr/datasets/horaires-theoriques-et-temps-reel-du-reseau-lulu-en-bus-ex-luneo-gtfs-gtfs-rt) | Yes |
| Territoires Vendômois | [Réseau urbain Move](https://transport.data.gouv.fr/datasets/gtfs-move-vendome) | Yes |
| Thelloise | [Réseau urbain PassThelle Bus](https://transport.data.gouv.fr/datasets/donnees-theoriques-et-temps-reel-du-reseau-pass-thelle-bus-communaute-de-communes-thelloise) | — |
| Tignes | [Navettes saisonnières Tignes](https://transport.data.gouv.fr/datasets/navettes-tignes) | Yes |
| Tours Métropole Val de Loire | [Réseau urbain et périurbain Fil Bleu](https://transport.data.gouv.fr/datasets/fil-bleu-syndicat-des-mobilites-gtfs-gtfs-rt) | Yes |
| Troyes Champagne Métropole | [Réseau urbain TCAT](https://transport.data.gouv.fr/datasets/donnees-tcat-troyes-champagne-metropole-1) | — |
| Val-d'Isère | [Navettes saisonnières Val d'Isère](https://transport.data.gouv.fr/datasets/navettes-val-disere) | Yes |
| Valence Romans Agglo | [Réseau urbain Citéa](https://transport.data.gouv.fr/datasets/ce-jeu-de-donnees-contient-la-liste-des-arrets-des-horaires-et-des-parcours-theoriques-du-reseau-de-transport-urbain-et-interurbain-de-vrm) | — |
| Valenciennes Métropole, Porte du Hainaut | [Réseau urbain Transvilles](https://transport.data.gouv.fr/datasets/simouv-horaires-theoriques-format-gtfs-et-temps-reel-format-siri-transvilles-valenciennes) | — |
| Vallée de Chamonix-Mont-Blanc | [Réseau urbain Chamonix](https://transport.data.gouv.fr/datasets/gtfs-reseau-chamonix-mobilite) | Yes |
| Vesoul | [Réseau urbain moova](https://transport.data.gouv.fr/datasets/horaires-theoriques-du-reseau-moova-communaute-dagglomeration-de-vesoul-gtfs) | — |
| Vichy Communauté | [Réseau urbain Mobivie](https://transport.data.gouv.fr/datasets/mobivie-reseau-urbain-vichy-communaute) | — |
| Vienne Condrieu | [Réseau urbain L'va](https://transport.data.gouv.fr/datasets/reseau-lva) | Yes |
| Vierzon-Sologne-Berry | [Réseau urbain Le Vib'](https://transport.data.gouv.fr/datasets/reseau-urbain-le-vib) | Yes |
| Vitré Communauté | [Réseau urbain Vitobus](https://transport.data.gouv.fr/datasets/mova-ensemble-de-loffre-de-transport-collectif) | — |
| Yvetot Normandie | [Réseau urbain Vikibus](https://transport.data.gouv.fr/datasets/vikibus-yvetot-normandie) | — |
<!-- networks:end -->

</details>

## Prerequisites

- Home Assistant 2024.12 or later
- Internet access to the network's open data portal

<!-- ha-marketplace:exclude-start -->
## Installation

### Via the Marketplace (recommended)

Click the button below to add the repository directly:

[![Add to the Marketplace](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=juju35&repository=ha-public-transport&category=integration)

Then click **Install** and restart Home Assistant.

Or manually:

1. Open **Settings → Marketplace → Add from link** (top right; this needs a GitHub account connected)
2. Add `https://github.com/juju35/ha-public-transport` — Type: **Integration**
3. Open **Public Transport** and click **Install**
4. Restart Home Assistant

The cards are **part of the integration**: at startup they are added to the dashboard resources (`/public_transport_static/public-transport-card.js`, module). After an install or an update, restart Home Assistant and refresh the browser (clear the companion app cache if needed).

If your dashboards are in YAML mode, the cards are loaded on every page without going through the resources.

### Manual

Copy `custom_components/public_transport/` to `/config/custom_components/public_transport/`, then restart Home Assistant.
<!-- ha-marketplace:exclude-end -->

## Configuration

### Integration

[![Add integration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=public_transport)

**Settings → Devices & services → Add integration → Public Transport**, then:

1. **Network**: STAR, Île-de-France Mobilités, TCL, CTS, **ODPT**, **GTFS-JP**, **Seibu**, **JR East**, **Osaka Metro**, **Kobe Municipal Subway** or **Subway open data** for Japan, or **GTFS-RT** for any other network. STAR works without a key; IDFM (PRIM key), TCL (`login:password` of a data.grandlyon.com account) and CTS (open data token) need their free key.
   - **ODPT**: a menu asks what to follow, **Departures at a station** (choose the operator in the list — the ones that need a key say so, and the key is typed on this first step — then wait while its timetable is downloaded and read) or **A journey between two stations** (see [Journeys](#journeys)).
   - **GTFS-JP**: the same menu; the operators of the list need no key (see [GTFS-JP (Japan)](#gtfs-jp-japan)).
   - **Seibu**: the same menu, with no key; its stations are searched at once, and its timetable pages are read from the official website only once a station or a journey is chosen (see [Seibu (Japan)](#seibu-japan)).
   - **JR East**: the same menu, with no key; its stations are searched at once, and its timetable pages are read from the official website only once a station or a journey is chosen (see [JR East (Japan)](#jr-east-japan)).
   - **Osaka Metro**: the same menu, with no key; its stations are searched at once, and its timetable pages are read from the official website only once a station or a journey is chosen (see [Osaka Metro (Japan)](#osaka-metro-japan)).
   - **Kobe Municipal Subway**: the same menu, with no key; its stations are searched at once, and its timetable pages are read from the official website only once a station or a journey is chosen (see [Kobe Municipal Subway (Japan)](#kobe-municipal-subway-japan)).
   - **Subway open data**: the same menu, with no key; choose Fukuoka or Nagoya in the list, and wait while its timetable is downloaded and read (see [Subway open data (Japan)](#subway-open-data-japan)).
   - **GTFS-RT**: type a city or a network name (`Toulouse`, `Tisséo`…), choose the network in the list, and wait while its timetable is downloaded and read (up to a minute for a big network).
2. **Stop**: type part of its name (`Républ`, `Gares`…).
3. **Choose the stop**: stops of the same name are the platforms of each direction; the bus lines serving each one and the destinations of its next departures (→) are listed after its name, so you can tell them apart (a metro station has one platform per direction).
4. **Lines**: all the lines serving the stop are selected; keep the ones you take.

Add the integration again for each stop. Each stop is a device with its own sensors.

**Bike stations and P+R alone** ([networks that publish them](#bike-stations-and-park-and-rides)): after choosing the network, pick **Bike stations and P+R** instead of **Departures at a stop**, then tick the park-and-rides and bike-share stations to follow — no stop needed. One such entry per network, a device *STAR bikes and P+R* with a sensor per station, shown by the [bikes and P+R card](#bikes-and-pr-card). Its options (**Configure**) change the stations, the update interval and the API key.

Options (**Configure** button):

| Option | Default | Description |
|---|---|---|
| Lines | the lines chosen | Lines followed at this stop; each one has its own sensor |
| Update interval | 60 s | 30 s to 10 min. Active entries share the shortest active interval on their network |
| Pause updates | Off | Whole weekdays, daily start/end times and inclusive dates, per entry |
| Alert sources | The network's | Where this entry's alerts come from: the network, Ekispert, NAVITIME, phone notifications; see [Alert sources](#alert-sources) |
| Departures kept | 6 | Coming departures in the stop sensor's attributes, which the card shows |
| API key | none | Required by IDFM, TCL and CTS; for STAR, it only raises the daily quota of the open data API (free account on data.explore.star.fr) |
| Bike stations and park-and-rides | none | On the [networks that publish them](#bike-stations-and-park-and-rides): the bike-share stations and park-and-rides to follow with the stop, nearest first (within 3 km of the stop, distance shown; the TCL car parks, published without their place, are all listed); each one gets a sensor and shows on the card. They are only fetched while one is followed, with the departures |

### Entities

For a stop named *République*:

| Entity | State | Main attributes |
|---|---|---|
| `sensor.star_republique_next_departure` | Next departure on the followed lines (timestamp) | `departures` (line, colors, destination, departure, scheduled, delay, realtime), `lines`, `alerts`, `stop_name`, `mode`, `network`, `nearby` (the followed bike stations and park-and-rides), `stale`, `last_error` |
| `sensor.star_republique_line_c4` | Next departure of line C4 (timestamp) | `destination`, `realtime`, `delay`, `color`, `next_departures` |
| `sensor.star_republique_bikes_at_sainte_anne` | Bikes available at a followed bike station | `docks` (free docks), `capacity`, `open`, `kind`, `name` |
| `sensor.star_republique_free_spaces_at_henri_freville` | Free standard spaces at a followed park-and-ride | `capacity`, `open`, `spaces` (`pmr`, `ev`, `carpool` free), `kind`, `name` |
| `binary_sensor.star_republique_traffic_alert` | `on` while an alert concerns a followed line | `level` (1 to 3), `alerts` |
| `sensor.star_bikes_and_p_r_free_spaces_at_poterie` | Free spaces at a park-and-ride followed on its own (the same for bike stations: `sensor.star_bikes_and_p_r_bikes_at_…`) | the same as above |

Every station sensor also carries `network`, `logo`, `config_entry_id` and `stale` (`true` while the last fetch of the stations failed: the figures are those of the fetch before), read by the bikes and P+R card.

The timestamp states work as they are in automations and in the standard cards (`Next departure: in 4 minutes`):

```yaml
triggers:
  - trigger: template
    value_template: >
      {{ states('sensor.star_republique_line_c4') not in ['unknown', 'unavailable']
         and (as_datetime(states('sensor.star_republique_line_c4')) - now()).total_seconds() < 300 }}
actions:
  - action: notify.mobile_app_phone
    data:
      message: "C4 to {{ state_attr('sensor.star_republique_line_c4', 'destination') }} in 5 minutes"
```

### Journeys

A journey entry follows the trains from one station to another, with the changes, between the networks of several companies. It is offered by the providers that allow it, for now **ODPT**, **GTFS-JP**, **Seibu**, **JR East**, **Osaka Metro**, **Kobe Municipal Subway** and **Subway open data** (Japan): the networks there are small enough to be searched in memory, which a national network is not.

1. **Network**: ODPT, GTFS-JP, Seibu, JR East, Osaka Metro, Kobe Municipal Subway or Subway open data, then **A journey between two stations** in the menu. The key of the ODPT companies that need one is typed here; a journey over GTFS-JP companies alone needs none. Start from either provider: the companies of both are in the list, and a journey may mix them (a key asked for after the choice is typed on this step, which then offers the same choice again).
2. **Companies**: tick the companies whose trains the journey may take (Toei Subway, Tokyo Metro, Kumamoto City Tram, Nagoya Municipal Subway…); the ones marked *(API key)* need the ODPT key. Their timetables are downloaded, and read once (Seibu's has no file: its pages are read when the stations are chosen, see below).
3. **Departure** then **arrival**: type part of the name of the station, and choose it in the list. Stops of the same name close to each other (800 m at most), whatever their company, are one station; the choice names its companies and lines. The arrival must differ from the departure, and a train must take one from the one to the other within the day ahead. The way back is another entry.
4. **Reading the pages** (a journey with Seibu, JR East, Osaka Metro or the Kobe subway): the timetable pages of the stations the journey may use are read from the website, which can take a few minutes (a progress is shown); see [Seibu (Japan)](#seibu-japan), [JR East (Japan)](#jr-east-japan), [Osaka Metro (Japan)](#osaka-metro-japan) and [Kobe Municipal Subway (Japan)](#kobe-municipal-subway-japan).

The entry is a device *Departure → Arrival*:

| Entity | State | Main attributes |
|---|---|---|
| `sensor.departure_arrival_next_journey` | Departure of the next journey (timestamp) | `journeys` (departure, arrival, duration in minutes, `changes`, and its `legs`: train or walk, line, colors, company, direction, station and time of each end, real time, delay, train number), `departures` (the same shape as a stop's, for the card: the first train of each journey, towards the arrival station), `origin`, `destination`, `networks`, `lines`, `alerts`, `stale`, `last_error` |
| `sensor.departure_arrival_arrival` | Arrival of the next journey (timestamp) | `departure`, `duration`, `changes` |
| `binary_sensor.departure_arrival_traffic_alert` | `on` while an alert concerns a line the coming journeys ride | `level`, `alerts` |

The card shows the journey sensor like a stop's (its legs are only in the attributes for now). The journeys are the ones leaving within 3 hours, else the first ones of the next 24 hours.

- **How a journey is chosen**: the one that arrives first, counting 5 minutes for each change, then the latest departure for that arrival; the next ones start after it. At most 5 trains. A change at the same stop takes a minute; a walk (120 s plus 1 m/s) joins stops 400 m apart, 800 m when they bear the same name, whatever their company.
- **Real time**: the trip updates of each company move the times, cancel trains and skip stops, so that a delay can make a change fail and change the journey. A company whose feed fails is read from its timetable.
- **Options** (**Configure**): update interval, journeys kept (5 by default), pause, and the API key (also to add one afterwards). The key goes to `api.odpt.org` only, never to the servers of GTFS-JP, of a company's real time or of any other one. The timetables are shared with the stops of the same company, and kept in memory for yesterday, today and tomorrow only.

### Whole network

A whole network entry follows every line and station of one company or of several at once (Toei, Seibu and JR East, say), for the [network map card](#network-map-card): it has no stop and no departure. It is offered by the providers that allow journeys (ODPT, GTFS-JP, Seibu, JR East, Osaka Metro, Kobe Municipal Subway and Subway open data).

1. **Network**: the provider, then **Whole network** in the menu (the key of the ODPT companies that need one is typed here).
2. **Companies**: tick the companies, as for a journey (the one of a provider with a single network is ticked already). Their timetables are downloaded and read once. The same set of companies is added once.

The entry has a device for each company, with a sensor of its stations: its state is the number of stations of the timetable in memory (unavailable until it is loaded), and its attributes the number of `lines`, the `network`, `whole_network` and, for a company read from timetable pages, `pages_read` and `pages_total` (the pages of its network read and known). Point the map card at the entry (`entry_id`) or at one of these sensors: it draws every line of every company of the entry. There is no traffic alert.

- **The timetables are shared** with the stops (and journeys) of the same company: a stop and a whole network entry of Toei use one timetable and one update.
- **Read the whole network** (on by default here, off for a station entry): the companies read from their timetable pages (Seibu, JR East, Osaka Metro, the Kobe subway) read the pages of every station in the background, one page every 2 seconds, which can take hours; see the sections of each company.
- **Options** (**Configure**): update interval, *Read the whole network*, pause, and the API key. No line to choose and no alert source.

### Alert sources

Each entry (a stop, or a journey) chooses where its alerts come from. The choice is the **Alert sources** field of its options (**Configure**), always shown and always editable; an entry made before the choice existed keeps the alerts of its network, as it always had, and **no other source is on by itself**. Several sources can be ticked: the alerts are united, each one carries the name of its source (`source`), and `stale` is `true` while that source is down and the alert is the last one it gave. Ticking none gives no alert.

| Source | What you give | Notes |
|---|---|---|
| The network's own (default) | nothing, or the network's key | The alerts of the network's feed, ODPT included |
| **Ekispert** (駅すぱあと) | your Ekispert key and the lines to watch | `rescuenow` traffic information of the Ekispert REST API |
| **NAVITIME** | the host and the client ID of your contract, and the line links | Direct contract only |
| **Phone notifications** | the *Last notification* sensor of the Android app, the apps, words by line | Android only |

Rules every source follows:

- **Keys are secrets**: typed in password fields, kept out of the logs, the error messages and the diagnostics, and never in an address that is logged. The text of a failure never quotes the address of the request.
- **One request per key** for all the entries that use it (Ekispert: the lines of every entry in one call; NAVITIME: one call per line link), every 30 minutes by default, settable from 5 minutes. Every call counts in a quota or is paid for. Nothing is asked while the entry is paused (see *Pause updates*), and a request that fails is not repeated before the next interval. Saving the options of an entry reloads it without a new request while the last answer covers its lines and is fresh; an entry added later with other lines costs one more call.
- **A source that is down** keeps its last alerts, marked stale, and tells its error in the diagnostics; it never holds back the departures or the other sources.
- **No alert received never means normal traffic**: nothing here tells that a train is on time (Ekispert, for one, broadcasts from 15 minutes of delay for the JR lines around Tokyo, 30 minutes elsewhere).
- **Watching a usual journey** (a journey's option, off by default): days and a time range (which may pass midnight; the weekday is the one the range starts on), one check when the range opens, then every interval. Outside the range nothing is asked of a source with a key. The notifications of the phone arrive by themselves. The traffic alert sensor of the journey turns `on` as for any alert; sending the message stays an automation of yours, for example:

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.departure_arrival_traffic_alert
    to: "on"
actions:
  - action: notify.mobile_app_phone
    data:
      title: "Traffic alert on your journey"
      message: >
        {% for alert in state_attr('binary_sensor.departure_arrival_traffic_alert', 'alerts') %}
        {{ alert.source }}: {{ alert.title }}{% if alert.stale %} (last known){% endif %}
        {% endfor %}
```

**Ekispert.** The alert function is **not among the free functions** of the [Ekispert API](https://docs.ekispert.com/v1/le/api/) (checked on 23 December 2026): it needs a paid key (5,500 yen for 5,000 calls), and the free terms limit the use to a website or the like. An HTTP 403 means a key that is refused or a function that is not in its contract, and says so. Opening the form with a key lists the lines of the service (one call, counted); the codes can also be typed. The answer may hold no information, one as an object, or an array: all are read.

**NAVITIME.** Its traffic information (`operation_train`) is an option of a direct contract, on quote, and is not on RapidAPI. The signature of its requests is not published, so **only the access limited by IP address, which asks for none, can be used**: no key is sent. The last announcement of each thread is kept, and a thread whose last announcement says in its `condition` that the service is back to normal (平常運転) is closed. Ekispert's alerts close the same way on their `status`.

**Phone notifications.** The Home Assistant Android app's *Last notification* sensor holds only the last notification, so its changes are listened to. The apps are chosen by their package; a notification of any other app is **never read, kept or logged** (only its package is looked at). Rules, one a line, are `Name = word, word`: a notification of a chosen app holding a word raises an alert named *Name* (attached to the followed line of that name, if any). The alert lasts 2 hours by default from the time the notification was posted, or stops on a notification with 平常運転, 運転再開 or 平常 (not when it only says the resumption is expected, as in 運転再開見込み). A notification that was already there when Home Assistant started, or that was posted longer ago than the duration, raises nothing.

**Not tried for real.** The sources that need a key were built from the providers' documentation and tested with simulated answers only: they have **not been tried against Ekispert or NAVITIME**. Check them with your own key before relying on them.

### Refresh action

```yaml
action: public_transport.refresh
data:
  config_entry_id: 01J...   # optional: only the network of this stop
```

Errors are translated in the Home Assistant language.

### Card types

| Type | Description |
|---|---|
| `custom:public-transport-card` | Full card: illustrated banner, the next departure and its approach bar, tabs per stop, the following departures, traffic alerts |
| `custom:public-transport-mini-card` | Compact card: the banner tells the next departure of all its stops, with its approach bar; the button at the top right opens the full card in place, a click outside folds it back |
| `custom:public-transport-mobility-card` | [Bikes and P+R card](#bikes-and-pr-card): bike-share stations and park-and-rides without the departures, one row per station |
| `custom:public-transport-map-card` | [Network map card](#network-map-card): the lines drawn like a metro map over the city, with trains that move; a tap on a train or a station gives its times |

### Visual editor

Add the **Public transport** card from the card picker: every option is set in the visual editor.

### Minimal

```yaml
type: custom:public-transport-card
```

Without `entities`, the card shows every stop of the integration.

### Full options

```yaml
type: custom:public-transport-card
entities:
  - sensor.star_republique_metro_next_departure
  - sensor.star_republique_next_departure
title: To work
show_title: true
show_scene: true
illustration_theme: auto
show_alerts: true
show_nearby: true
show_refresh: true
max_departures: 5
time_format: relative
language: en
```

### Options reference

| Option | Default | Description |
|---|---|---|
| `entities` | every stop | Stop sensors (`sensor.*_next_departure`) to show, in this order; line sensors (`sensor.*_line_*`) work too |
| `title` | the stop's name | Card title (`Next departures` for stops of different names) |
| `show_title` | `true` | Show the title on the banner (e.g. `false` under a section heading of your own) |
| `show_scene` | `true` | Show the banner's animated scene and its street or track (`false`: a classic header, the sky alone); `illustration: false` does the same |
| `illustration_theme` | `auto` | Day or night picture of the banner: `auto` (follows the Home Assistant theme: night with a dark theme, day with a light theme), `day` or `night` |
| `show_alerts` | `true` | Show the traffic alerts (and their count above the departures) |
| `show_nearby` | `true` | Show the *Around the stop* strip: one pill per followed bike station (bikes) and park-and-ride (free spaces), green, amber when few are left, red when none; a tap opens its detail (bikes and free docks, or free spaces and those of each type) |
| `show_refresh` | `true` | Show the refresh button |
| `max_departures` | `5` | Rows shown after the next departure, one per line and destination with its next times (up to the integration's *Departures kept*) |
| `time_format` | `relative` | `relative`: countdown (`4 min`, `Now`), clock time from an hour; `absolute`: always the clock time |
| `language` | Auto | Force language: `en`, `fr`, `de`, `es`, `sr`, `sr-Latn`, `it`, `nl`, `pt`, `pl`, `ro`, `da`, `sv`, `bg`, `ru`, `uk`, `hu`, `sk`, `cs`, `sl`, `lv` or `el` (auto-detects from HA settings) |

The mini card takes the same options; `max_departures` applies to its full view, `show_scene` and `illustration_theme` to both views.

### Bikes and P+R card

`custom:public-transport-mobility-card` shows the followed bike-share stations and park-and-rides on their own, whether they are followed with a stop or alone:

- the banner: *Bikes and P+R* (or *Bike stations*, *Park and ride* when it shows one kind), the number of stations and the network's logo; at the right, the bike station and the P+R car park under the skyline, with as many bikes and cars as there are left at the first station of each kind
- the status pill: *Available* (green), *Running low: n* (amber: under 3 bikes, under 10 % of the spaces), *Empty or full: n* (red: no bike, no space), *Closed*, or *Offline* (red when the last fetch failed and the figures are the previous ones, grey when no sensor reads)
- one row per station, bike stations first: its round icon in the colour of its level, its name and a 6-segment gauge, the bikes with the free docks, or the free spaces out of the capacity with those for the disabled, electric cars and car-pooling (*Full* at 0); a tap opens the sensor

```yaml
type: custom:public-transport-mobility-card
entities:   # optional: every station sensor of the integration
  - sensor.star_bikes_and_p_r_free_spaces_at_poterie
  - sensor.star_bikes_and_p_r_bikes_at_republique
title: P+R
```

| Option | Default | Description |
|---|---|---|
| `entities` | every station | Station sensors to show (bike stations first, then park-and-rides, each in this order); without it, every station sensor that is not hidden |
| `title` | by the stations shown | Card title |
| `show_title` | `true` | Show the title on the banner |
| `show_scene` | `true` | Show the banner's picture and its road |
| `illustration_theme` | `auto` | `auto`, `day` or `night`, as on the departures' card |
| `show_refresh` | `true` | Show the refresh button |
| `language` | Auto | Force the language, as on the departures' card |

Every option is in the visual editor.

### Network map card

`custom:public-transport-map-card` draws the lines and stations of your stops and journeys like a metro map, with the city beneath and a dot for each train on its way:

- the positions are **estimated from the timetable**, corrected with the real-time delays where the network gives them: they are not GPS positions, and the card always says so
- a tap on a train tells its line, its destination, its delay and the times of its next stations, down to the terminus
- a tap on a station tells its next trains: line, destination, time and delay
- several stops, journeys and whole networks, of one or several companies, share a map (eight networks at most), and `lines` keeps the lines you choose
- the buttons, a pinch, or Ctrl and the wheel zoom; a drag or the arrow keys move the map
- the stations of the Japanese networks have their name in both scripts, where the network gives them
- a train whose place is not sure (known at one station only) is not drawn: the card gives their number
- the city comes from Home Assistant's own map tiles, © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors: it needs Home Assistant 2026.12 or later, and without it the lines are drawn on a plain ground. Home Assistant asks for the tiles of the area shown; `background: none` asks for none
- the stations are near their true place, moved a little so that the lines stay straight and readable
- the card makes no request to the transport network. For Seibu, JR East, Osaka Metro and the Kobe subway, it shows the pages already read for the stations you follow
- it stops while it is off screen; with reduced motion, the dots jump every few seconds

It needs a network whose timetable is kept by the integration: GTFS, GTFS-JP, ODPT, Seibu, JR East, Osaka Metro, the Kobe subway and the subway open data. With STAR, Île-de-France Mobilités, TCL and CTS it says that there is none, and a very large network is not drawn.

```yaml
type: custom:public-transport-map-card
entities:
  - sensor.republique_next_departure
  - sensor.gares_next_departure
scope: lines
```

| Option | Default | Description |
|---|---|---|
| `entities` | — | A sensor of each stop, journey or [whole network](#whole-network) to show |
| `entity` | — | The same, for one stop |
| `entry_id` | — | The integration's entry, instead of `entities` |
| `lines` | — | The lines to draw, among those of the networks followed: pick them in the visual editor. Without it, those of `scope` |
| `scope` | `lines` | `lines`: the lines of the stop or journey; `network`: the whole network, the busiest lines first |
| `background` | `map` | `map`: the city beneath the lines; `none`: a plain ground |
| `title` | `Network map` | Card title |
| `language` | Auto | Force the language, as on the departures' card |

### Banner

The full card and the mini card open on a 90px illustrated banner: the stop's name (full card) or the next departure (mini card) on the sky, a city stop at the right — buildings, the platform, the stop's display with the line and its countdown, and the bus, train, metro or tram in its line color — over a road or a track that runs under the whole width. The round icon and the stop's display tell the status:

| Status | Icon | Scene |
|---|---|---|
| On time | green | the display counts down (`▶` when the vehicle is at the stop) |
| Delayed (2 min or more, real time) | amber | an amber `+n'` tag under the display |
| Disrupted (a disruption alert, stale or unavailable data) | red | a red warning sign under the display, the countdown in red |
| No departure | grey | no vehicle, the display shows `--` |

## Screenshots

### Animations

Each animation of the card, in the light and dark themes (the dark theme shows the night picture).

**The next departure is close** (2 minutes or less): the bus, with its line color and number, drives in and stops at the platform; in real time the stop's display blinks `▶` with waves rippling from it and the countdown pulses; the vehicle reaches the end of the approach bar.

| Light | Dark |
|---|---|
| <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/arriving.gif" alt="bus arriving" width="400"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/arriving-dark.gif" alt="bus arriving dark" width="400"> |

**At a metro station**, the train glides in along the rails to the platform.

| Light | Dark |
|---|---|
| <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/arriving-metro.gif" alt="metro arriving" width="400"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/arriving-metro-dark.gif" alt="metro arriving dark" width="400"> |

**At a tram stop**, the tram glides in under its wire, its pantographs up.

| Light | Dark |
|---|---|
| <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/arriving-tram.gif" alt="tram arriving" width="400"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/arriving-tram-dark.gif" alt="tram arriving dark" width="400"> |

**The next departure is a few minutes away**: the bus idles at the stop, engine running, the display counting down.

| Light | Dark |
|---|---|
| <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/waiting.gif" alt="bus waiting" width="400"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/waiting-dark.gif" alt="bus waiting dark" width="400"> |

**Major disruption**: the alert sign shakes (a lesser alert only pulses).

| Light | Dark |
|---|---|
| <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/alerts.gif" alt="major alert" width="400"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/alerts-dark.gif" alt="major alert dark" width="400"> |

**Refreshing**: the refresh button spins until the update is done.

| Light | Dark |
|---|---|
| <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/refreshing.gif" alt="refreshing" width="400"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/refreshing-dark.gif" alt="refreshing dark" width="400"> |

All animations stop when the system asks for reduced motion.

### Cards

A bus stop: the banner with the stop's figures and its scene, the next departure with its real time, the timetable time struck through, its delay and its approach bar; then the following departures — countdown, line badge in the official colors, destination, next times and state pill — and the folded traffic alerts.

| Light | Dark |
|---|---|
| <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card.png" alt="card" width="400"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-dark.png" alt="card dark" width="400"> |

Bike stations and park-and-rides on their own (the bikes and P+R card): a gauge per station, the P+R that is full in red.

| Light | Dark |
|---|---|
| <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mobility-card.png" alt="bikes and P+R card" width="400"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mobility-card-dark.png" alt="bikes and P+R card dark" width="400"> |

The network map: the lines of a stop drawn like a metro map, a dot for each train on its way (here without the city beneath, `background: none`).

| Light | Dark |
|---|---|
| <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/map-card.png" alt="network map card" width="400"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/map-card-dark.png" alt="network map card dark" width="400"> |

A delayed bus: the icon turns amber and the stop's display shows the delay.

| Light | Dark |
|---|---|
| <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-delayed.png" alt="delayed card" width="400"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-delayed-dark.png" alt="delayed card dark" width="400"> |

Two stops (the metro station and the bus stop of the same name): the *All* tab, then one per mode (stops of the same mode are named after the stop, platforms of the same name after their direction: *→ CH Dron*); the traffic alerts unfolded: level, lines concerned, validity and a link to the network's page.

| Light | Dark |
|---|---|
| <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-alerts.png" alt="card with alerts" width="400"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-alerts-dark.png" alt="card with alerts dark" width="400"> |

Bike stations and park-and-rides around the stop, the park-and-ride's detail open.

| Light | Dark |
|---|---|
| <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-nearby.png" alt="card with bike stations and park-and-rides" width="400"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-nearby-dark.png" alt="card with bike stations and park-and-rides, dark" width="400"> |

The mini card: the banner tells the next departure of all its stops, with its approach bar.

| Light | Dark |
|---|---|
| <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card.png" alt="mini card" width="300"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-dark.png" alt="mini card dark" width="300"> |

The mini card expanded by its detail button: the full card, in place.

| Light | Dark |
|---|---|
| <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-zoom.png" alt="mini card expanded" width="400"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-zoom-dark.png" alt="mini card expanded, dark" width="400"> |

### Networks

One stop of each network, with its logo, its lines in their official colors and real destinations (GTFS-RT networks show the dataset title of the national catalogue as network name).

| Network | Light | Dark |
|---|---|---|
| **Île-de-France Mobilités** — Châtelet, metro | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-idfm.png" alt="Île-de-France Mobilités card" width="360"><br><img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-idfm.png" alt="Île-de-France Mobilités mini card" width="300"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-idfm-dark.png" alt="Île-de-France Mobilités card dark" width="360"><br><img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-idfm-dark.png" alt="Île-de-France Mobilités mini card dark" width="300"> |
| **TCL** — Bellecour, metro | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-tcl.png" alt="TCL card" width="360"><br><img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-tcl.png" alt="TCL mini card" width="300"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-tcl-dark.png" alt="TCL card dark" width="360"><br><img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-tcl-dark.png" alt="TCL mini card dark" width="300"> |
| **CTS** — Homme de Fer, tram | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-cts.png" alt="CTS card" width="360"><br><img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-cts.png" alt="CTS mini card" width="300"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-cts-dark.png" alt="CTS card dark" width="360"><br><img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-cts-dark.png" alt="CTS mini card dark" width="300"> |
| **Tisséo** — Capitole, metro and Linéo | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-tisseo.png" alt="Tisséo card" width="360"><br><img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-tisseo.png" alt="Tisséo mini card" width="300"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-tisseo-dark.png" alt="Tisséo card dark" width="360"><br><img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-tisseo-dark.png" alt="Tisséo mini card dark" width="300"> |
| **TBM** — Hôtel de Ville, tram | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-tbm.png" alt="TBM card" width="360"><br><img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-tbm.png" alt="TBM mini card" width="300"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-tbm-dark.png" alt="TBM card dark" width="360"><br><img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-tbm-dark.png" alt="TBM mini card dark" width="300"> |
| **TaM** — Comédie, tram | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-tam.png" alt="TaM card" width="360"><br><img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-tam.png" alt="TaM mini card" width="300"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-tam-dark.png" alt="TaM card dark" width="360"><br><img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-tam-dark.png" alt="TaM mini card dark" width="300"> |
| **Naolib** — Commerce, tram | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-naolib.png" alt="Naolib card" width="360"><br><img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-naolib.png" alt="Naolib mini card" width="300"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-naolib-dark.png" alt="Naolib card dark" width="360"><br><img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-naolib-dark.png" alt="Naolib mini card dark" width="300"> |
| **ilévia** — Gare Lille Flandres, metro | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-ilevia.png" alt="ilévia card" width="360"><br><img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-ilevia.png" alt="ilévia mini card" width="300"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-ilevia-dark.png" alt="ilévia card dark" width="360"><br><img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-ilevia-dark.png" alt="ilévia mini card dark" width="300"> |
| **Astuce** — Théâtre des Arts, metro | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-astuce.png" alt="Astuce card" width="360"><br><img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-astuce.png" alt="Astuce mini card" width="300"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-astuce-dark.png" alt="Astuce card dark" width="360"><br><img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-astuce-dark.png" alt="Astuce mini card dark" width="300"> |
| **Lignes d'Azur** — Jean Médecin, tram | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-lignesdazur.png" alt="Lignes d'Azur card" width="360"><br><img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-lignesdazur.png" alt="Lignes d'Azur mini card" width="300"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-lignesdazur-dark.png" alt="Lignes d'Azur card dark" width="360"><br><img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-lignesdazur-dark.png" alt="Lignes d'Azur mini card dark" width="300"> |
| **Fil Bleu** — Jean Jaurès, tram | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-filbleu.png" alt="Fil Bleu card" width="360"><br><img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-filbleu.png" alt="Fil Bleu mini card" width="300"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-filbleu-dark.png" alt="Fil Bleu card dark" width="360"><br><img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-filbleu-dark.png" alt="Fil Bleu mini card dark" width="300"> |
| **LiA** — Hôtel de Ville, tram | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-lia.png" alt="LiA card" width="360"><br><img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-lia.png" alt="LiA mini card" width="300"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-lia-dark.png" alt="LiA card dark" width="360"><br><img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-lia-dark.png" alt="LiA mini card dark" width="300"> |
| **Irigo** — Ralliement, tram | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-irigo.png" alt="Irigo card" width="360"><br><img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-irigo.png" alt="Irigo mini card" width="300"> | <img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/card-irigo-dark.png" alt="Irigo card dark" width="360"><br><img src="https://raw.githubusercontent.com/juju35/ha-public-transport/main/screenshots/mini-card-irigo-dark.png" alt="Irigo mini card dark" width="300"> |

## How it works

Entries on the same network share a coordinator. STAR groups active stops by mode. IDFM, TCL and CTS use one departure request per active stop. Line names and colors are fetched once a day, traffic alerts every 5 minutes.

**Pause updates** (#60). Open the stop or station entry in Settings → Devices & services → Public Transport → Configure. Expand **Pause updates**. Each rule independently suspends polling in Home Assistant local time.

- Select Saturday and Sunday to skip weekends.
- Enter 09:00 and 17:00 for a daily break, or 22:00 and 06:00 for an overnight break. The end time resumes polling.
- Select both dates to skip a holiday, including the first and last day. Clear both ends to remove a range.

All cards using the same entry share the pause. The refresh action respects it too. Existing cached departures expire as usual. Active entries can still update shared data. With every entry paused, the coordinator checks the clock locally once a minute without polling the provider. Updates resume on the next polling cycle. Opening configuration forms can still query the network.

When an update fails (quota reached, timeout, server error), the sensors keep the last departures — without those already gone — and flag them with their `stale` (`true`) and `last_error` attributes; the card says the network is unreachable. Only a failed first update leaves the stop to be set up again later.

The card reads the stop sensors and counts the minutes down every 15 seconds by itself, between two updates. A departure 2 minutes away or less is *approaching*: the scene shows the vehicle arriving and, for a real-time departure only, the countdown pulses and the pill says so; a timetable time stays marked *Timetable*, down to *< 1 min*. The approach bar starts 10 minutes before the departure.

### STAR open data

| Dataset | Used for |
|---|---|
| `tco-bus-circulation-passages-tr`, `tco-metro-circulation-passages-tr` | Coming departures, and their destinations in the stop list; `precision` *Temps réel* (real time) or *Applicable* (timetable); the timetable time (delay) for the bus only |
| `tco-bus-topologie-pointsarret-td`, `tco-metro-topologie-pointsarret-td` | Stop search |
| `tco-bus-topologie-dessertes-td` | Lines serving each bus stop |
| `tco-bus-topologie-lignes-td`, `tco-metro-topologie-lignes-td` | Line names and official colors |
| `tco-busmetro-trafic-alertes-tr` | Traffic alerts; their level (*Mineure*, *Bloquante*, *Majeure*) gives 1 to 3 |
| `vls-stations-etat-tr` | Bike-share stations: bikes and free docks, in service or not |
| `tco-parcsrelais-star-etat-tr` | Park-and-rides: open or closed, free standard, disabled, electric and car-pool spaces |

The portal's API works without a key; a key (free account) only raises the daily quota.

### GTFS-RT networks

The catalogue is the [transport.data.gouv.fr API](https://transport.data.gouv.fr/api/datasets): a network is offered when its dataset has a GTFS file and a GTFS-RT feed with trip updates.

- The GTFS zip is downloaded into `.storage/public_transport/` and refreshed once a day (conditional request); it is read in the background, keeping the stops, routes, trips, calendars and only the timetable of the followed stops.
- Departures are the timetable of the next 3 hours, corrected by the GTFS-RT trip updates: times or delays (propagated to the following stops), cancelled trips and skipped stops removed, extra trips added. When the real-time feed fails, the timetable is still shown, marked as such.
- Alerts come from the service alerts feed, when there is one; an alert on a stop concerns the lines serving it.
- Bike stations come from the bike-share systems ([GBFS](https://gbfs.org)) that the catalogue lists for the same area; they are only asked for while one is followed.
- The GTFS-RT protocol buffers are read by a small built-in decoder: no extra dependency.

### ODPT (Japan)

The [Public Transportation Open Data Center](https://www.odpt.org) publishes the GTFS timetables, and for some operators the GTFS-RT feeds, of the trains and subways of Japan. The provider is the GTFS-RT one with a list of operators built in:

| Operator | Area | Key | Real time | Alerts |
|---|---|---|---|---|
| Toei Subway | Tokyo | No | Trip updates | Yes |
| Tokyo Metro | Tokyo | Yes | No | Yes |
| Tsukuba Express | Tokyo, Ibaraki | Yes | No | Yes |
| Rinkai Line | Tokyo | Yes | No | Yes |
| Tama Monorail | Tokyo | Yes | No | Yes |
| Yokohama Municipal Subway | Yokohama | Yes | Trip updates | Yes |
| Kyoto City Subway | Kyoto | Yes | No | No |

- **Key**: create a free account on [developer.odpt.org](https://developer.odpt.org), then a consumer key, and type it in the **API key** field of the first step. It is sent as the `acl:consumerKey` parameter to `api.odpt.org` only, never to the public server Toei is on, and is kept out of the diagnostics, the logs and the error messages. A key the server refuses sends you back to that step.
- **Names**: Japanese in the data, English in its `translations.txt`: the integration shows Japanese when Home Assistant is in Japanese and English otherwise, and finds a stop by its name in any language (`Kasuga`, `春日`, `かすが`).
- **Credit**: the entities carry the credit the licences ask for — for Toei, *Bureau of Transportation, Tokyo Metropolitan Government / Association for Open Data of Public Transportation (CC BY 4.0)*; for the others, *Public Transportation Open Data Center*. The accuracy and completeness of the data are not guaranteed: do not contact the operators about it.
- **Not included**: Tokyu, Odakyu, Keio, Tobu and Keikyu, whose ODPT data is published under a limited licence. Seibu and JR East are not in ODPT either, but are providers of their own, built on their timetable pages: see [Seibu (Japan)](#seibu-japan) and [JR East (Japan)](#jr-east-japan).

### GTFS-JP (Japan)

The [GTFS Data Repository](https://gtfs-data.jp) (GTFS/GTFS-RT Open Data Repository of Japan) gathers the open data of local operators. The provider is the GTFS-RT one with a list of networks built in, as for ODPT, and needs **no key**: the timetable of each network is the file of the day the repository serves (`feed.zip?rid=current`).

| Network | Area | Licence | Real time |
|---|---|---|---|
| Konan Railway | Aomori | CC BY 4.0 | No |
| Yamagata Railway (Flower Nagai Line) | Yamagata | CC BY 4.0 | No |
| Toyama Chiho Railway city tram | Toyama | CC0 1.0 | Trip updates |
| Manyosen | Takaoka, Toyama | CC0 1.0 | Trip updates |
| Akechi Railway | Gifu | CC BY 4.0 | No |
| Ise Railway | Mie | CC BY 4.0 | No |
| Asa Coast Railway (DMV) | Tokushima, Kochi | CC BY 4.0 | No |
| Tosaden Kotsu tram | Kochi | CC BY 4.0 | No |
| Kumamoto City Tram | Kumamoto | CC BY 2.1 JP | No |
| Kumamoto Electric Railway | Kumamoto | CC0 1.0 | No |

- **Real time**: for the two trams of Toyama only; the other networks show their timetable (marked as such). When a real-time feed is empty or down, the timetable is shown too.
- **Alerts**: none of these networks publishes any.
- **Modes**: the Toyama city tram declares its lines as buses in its data; the integration shows them as trams. The DMV of the Asa Coast Railway, a vehicle for road and rail, is a bus in the data and stays one.
- **Names**: in Japanese in the data, and in English where the operator provides it (`translations.txt`); some networks give the kana only, or hardly any English, and show then the Japanese name in English too. The search finds a stop by its Japanese name, its kana or its English name (`弘前`, `ひろさき`, `Hirosaki`). A line with no short name is shown by its long name, else by the id of its route.
- **Journeys**: these networks combine with each other and with the ODPT ones, in one journey (see [Journeys](#journeys)); the ODPT key, if there is one, is sent to the ODPT server only.
- **Credit**: the entities carry the data's holder, *GTFS Data Repository* and the licence of the network, for instance *Hirosaki City (弘前市) / GTFS Data Repository (CC BY 4.0)*.

### Seibu (Japan)

Seibu Railway publishes no open data. Its timetables are on the official website, [seibu.ekitan.com](https://seibu.ekitan.com), one page for each station and direction: this provider reads those pages itself, for the private use of your household, and makes a timetable of them. This integration is not linked to Seibu. All the 92 stations and 12 lines of Seibu Railway can be chosen (the Ikebukuro, Chichibu, Yurakucho, Sayama, Shinjuku, Haijima, Kokubunji, Tamako, Tamagawa, Toshima, Seibuen and Yamaguchi lines), for departures or for a journey, including changes to the ODPT and GTFS-JP networks. It needs **no key**.

- **Only the pages that are needed**: the search of a station, and its lines, need no page. A followed station reads its own pages (both directions, every line); a journey reads those of the stations on the possible ways from the departure to the arrival, in the direction of the way, changes included — and, when it ends on another company's network, those toward the stations where a change is possible (the stops a walk away from the other company's). That can be a few dozen pages, read once, under a progress in the form. Nothing is read for the rest of the network.
- **The whole network** (option *Read the whole network* of a station entry, off by default): reads every station of the network too, in the background, one page every 2 seconds.
- **Politely**: one request at a time, at least 2 seconds apart, for all the entries together; the integration says who it is in its `User-Agent`. The pages are kept for 7 days, in `.storage/public_transport/seibu.pages`, shared by all the entries (a new entry reads only what is missing, and removes nothing); older ones are read again a few at a time with the daily update, and one that is 30 days old is no longer used. A page that cannot be read, or that shows no departure where it showed some (the site changed), keeps its last version and a warning goes to the log; no time is ever guessed. An answer 403 or 429 stops every reading from the site for 24 hours (longer if it asks for longer), says so in the log, and the timetable stays as it was last read; nothing works around it.
- **Scheduled times only**: no real time and no delays, no alerts, no platform (the pages show none). The type of the train goes with its destination (*Express Seibu-Shinjuku*), and its number is the train number.
- **Days**: the weekdays, and the Saturdays, Sundays and national holidays (the site's 平日 and 土休日, the two tabs of a page); the holidays are calculated by the integration (2022 to 2099). From December 30 to January 3 the holiday timetable runs, as Seibu announces it for 2026–27; the extra trains of events are not known: check the website for those days.
- **Trains across the pages**: a page lists the departures of a station only; a train is followed from page to page by its identifier (the same number, the same direction, the same destination, a next call within an hour). Its arrival at its destination, which is on no page of that direction (the end of a line, or where the train ends), is **estimated** from the running time other trains take between the last station read and the destination (a train that ran it the other way, plus a minute, when none did). The arrival at Kotake-mukaihara of a train that goes on to the Tokyo Metro is estimated the same way. Checked against the train pages of the website, on 123 trains ending at a station, the estimates were within a minute for 86 % of them, up to 7 minutes early and 9 late for the others (mostly limited expresses into Ikebukuro, and the end of the Chichibu line). A train with no known running time keeps its departures and shows no arrival.
- **Names**: Japanese, English and kana, from the website and from [Wikidata](https://www.wikidata.org) (CC0), which gives the coordinates of the stations too (needed for the walks of a change); a station is found by its name in any of them (`所沢`, `ところざわ`, `Tokorozawa`). Nerima has no kana in Wikidata, and is found by the others.
- **Credit**: the entities carry *Timetables of Seibu Railway read from seibu.ekitan.com by this installation, for private use. Scheduled times only; not affiliated with Seibu*.

### JR East (Japan)

JR East publishes no open data. Its timetables are on the official website, [timetables.jreast.co.jp](https://timetables.jreast.co.jp), one page for each station, line, direction and kind of day: this provider reads those pages itself, for the private use of your household, and makes a timetable of them. This integration is not linked to JR East. All the 1,674 stations and the lines of the website's station search can be chosen (the Yamanote, Chuo, Keihin-Tohoku, Saikyo, Tokaido, Joban, Tohoku, Joetsu lines, the Shinkansen…: 77 lines, 81 parts), for departures or for a journey, including changes to the ODPT, GTFS-JP, Seibu and subway networks. It needs **no key**. Only `timetables.jreast.co.jp` is read, never `www.jreast.co.jp`.

- **Only the pages that are needed**: the search of a station, and its lines, need no page. A followed station reads its index (the page that lists its lines and directions, with the address of each timetable page) and all its timetable pages (every line and direction, weekdays and Saturdays, Sundays and holidays): a big station has a few dozen. A journey reads the index and the pages of the station where it starts, of the stations where it changes line and of the station where it ends — not those between — and, at each, the directions that go along the way (the stations a direction names, against the order of the lines of the website's search); a direction that cannot be told is read all the same. When it ends on another company's network, it reads toward the three nearest stations where a change to it is possible (the stops a walk away from the other company's). A few dozen pages, read once, under a progress in the form. Nothing is read for the rest of the network.
- **The whole network** (option *Read the whole network* of a station entry, off by default): reads every station of the network too, in the background, one page every 2 seconds, which takes hours (some 10,000 pages).
- **Politely**: one request at a time, at least 2 seconds apart, for all the entries together; the integration says who it is in its `User-Agent`. The pages are kept for 7 days, in `.storage/public_transport/jreast.pages`, shared by all the entries (a new entry reads only what is missing, and removes nothing); older ones are read again a few at a time with the daily update, and one that is 30 days old is no longer used. A page that cannot be read, or that shows no departure where it showed some (the site changed), keeps its last version and a warning goes to the log; no time is ever guessed. An answer 403 or 429 stops every reading from the site for 24 hours (longer if it asks for longer), says so in the log, and the timetable stays as it was last read; nothing works around it. The addresses of the timetable pages hold the month of the timetable: they are always taken from the index, never worked out, and a page that is gone (404) makes the index be read again.
- **Scheduled times only**: no real time and no delays, no alerts. The type of the train goes with its destination (*Rapid Kawagoe*; a plain train shows its destination), and its number is the train number when the page of the train was read. The Shinkansen and the limited expresses are there, with their names.
- **Days**: the weekdays (平日), and the Saturdays, Sundays and national holidays (土曜・休日); the holidays are calculated by the integration (2022 to 2099). From December 30 to January 3 the holiday timetable runs: that is what the calendars of the pages of two trains read on 2026-12-23 say (a weekday train does not run on those days, a holiday train does), not an announcement of JR East; check the website for those days and for the trains added for events.
- **Trains across the pages are joined exactly**: a departure links to the page of its train, whose number is the same at every station (on 2026-12-23, 342 of the 381 weekday trains of the pages of Shinjuku read for a journey from Ikebukuro were on those of Ikebukuro under the same number; the others start at Shinjuku). The pages are joined by that number and the kind of day, with no guessing: a departure whose link has no number is a train of its own, and a train that goes round a loop (the Yamanote) is one trip for each lap.
- **Where a train ends its run**: it shows no departure at its last station, and the arrival is on the page of the train. Up to 12 pages of trains are read for a journey and for a renewal of the pages (the trains that end at the stations of the journey, then those whose days are not daily, the soonest first when the choice is made; it is kept for 7 days, on disk, so that planning the journey again or restarting reads no other train pages), and they say the arrival of those trains exactly; for the others it is **estimated** from the shortest time the trains of the same type take between the same two stations (read at both), as for Seibu, and a train with no such time keeps its departures and shows no arrival. Checked on the website on 2026-12-23, Ikebukuro to Shinjuku, on five trains of the Saikyo line that end at Shinjuku (their pages read for the check): the estimate was right for three, and one minute early for two. A Yamanote train (two laps in one page) was joined as the page says (Ikebukuro 18:13, Shinjuku 18:22).
- **Trains that do not run every day** (those the legend marks 運転日注意, and the like): they are not shown as daily. Their days are those of the calendar of the page of the train (four months ahead), when it was read; otherwise the train is left out (the number is in the diagnostics: `trains_left_out`). A mark that says nothing of the days (● starts here, ■ a changed time) is only read, and what a mark means is always what the legend of that page says: it is read on every page.
- **Names and places**: the names and the kana are the website's, the English names and the coordinates are [Wikidata](https://www.wikidata.org)'s (CC0), matched on the name and the prefecture (a station found twice by the same name, within 8 km of its neighbours, is the one near them). One station has no place there and no English name (文挾, on the Nikko line: it can be chosen, and no walk goes to or from it), and four lines no English name. A station is found by its name in any of them (`新宿`, `しんじゅく`, `Shinjuku`).
- **The order of the lines** is the website's: the list of stations of a line, which has the branches of a few lines at the end (the Narita Line's two branches, after Shisui and Narita-Kuko, are jumps of 11.2 and 8.6 km that were not cut), and some lists give the main stops only (the Tokaido Line from Kawasaki to Yokohama to Totsuka, the Yokosuka Line from Shin-Kawasaki to Yokohama: 10 km jumps that are stations of the list, not gaps). The Yamanote line's list has its ends apart (Osaki and Shinagawa): the map of the lines, which tells the pages a journey reads, closes it (Wikidata gives them as adjacent stations), the list that makes the timetable does not. Where two neighbours of a list were more than 15 km apart and Wikidata does not give them as adjacent, the list is cut in two: the Shin'etsu Main Line (Yokokawa-Shinonoi and Nagano-Naoetsu, two gaps that really are), the Suigun Line (Koriyama-Minami-Sakade) and the Nambu Line (Tachikawa-Hamakawasaki); the part after the cut is not joined to the part before it. A journey over a line the lists have not (the Shonan-Shinjuku Line, whose trains run on the lists of the Saikyo, Tokaido and Tohoku lines) finds the cheapest way over the others.
- **Credit**: the entities carry *Timetables of JR East read from timetables.jreast.co.jp by this installation, for private use. Scheduled times only; not affiliated with JR East*. The website's terms of use are on `www.jreast.co.jp`, which does not answer to a program: they were not read by the author, and no prohibition is on the timetable pages. Check them for your own use.

### Osaka Metro (Japan)

Osaka Metro publishes no open data. Its timetables are on the official website, [kensaku.osakametro.co.jp](https://kensaku.osakametro.co.jp/timetable/ja/sp/subway/dia/rail/10), one page for each station, line and direction (the weekdays and the Saturdays, Sundays and holidays together, in the two tabs of a page): this provider reads those pages itself, for the private use of your household, and makes a timetable of them. This integration is not linked to Osaka Metro. All the 114 stations of the nine lines can be chosen (Midosuji, Tanimachi, Yotsubashi, Chuo, Sennichimae, Sakaisuji, Nagahori Tsurumi-ryokuchi and Imazatosuji, and the New Tram, which the site calls ニュートラム), for departures or for a journey, including changes to the other networks of Japan. It needs **no key**.

- **The Kita-Osaka Kyuko Railway**: the Midosuji line runs on to the Kita-Osaka Kyuko Railway (北大阪急行電鉄, another company: the stations from 箕面萱野 to 緑地公園, M06 to M10), and the website has one timetable for both, "御堂筋・北大阪急行線" (line 1019). They are one line here too, named so, so that a journey can go from Umeda to Senri-Chuo; the operator of those five stations is Kita-Osaka Kyuko, not Osaka Metro.
- **Only the pages that are needed**: the search of a station, and its lines, need no page. A followed station reads its own pages (both directions, every line). A journey reads the pages of the stations along the way from the departure to the arrival, in the direction of the way, changes included, and (when it ends on another company's network) those toward the stations where a change is possible. The stations between are needed: the departures are joined from station to station. That is a few dozen pages at most, read once, under a progress in the form. Nothing is read for the rest of the network.
- **Politely**: one request at a time, at least 2 seconds apart, for all the entries together; the integration says who it is in its `User-Agent`. The pages are kept for 7 days, in `.storage/public_transport/osaka-metro.pages`, shared by all the entries (a new entry reads only what is missing, and removes nothing); older ones are read again a few at a time with the daily update, and one that is 30 days old is no longer used. A page that cannot be read, or that shows no departure where it showed some (the site changed), keeps its last version and a warning goes to the log; no time is ever guessed. An answer 403 or 429 stops every reading from the site for 24 hours (longer if it asks for longer), says so in the log, and the timetable stays as it was last read; nothing works around it.
- **Scheduled times only**: no real time and no delays, no alerts, no platform; the pages show the destination of each departure (a mark, explained by the legend under the table, which is read on every page) and no train number.
- **Days**: the weekdays (平日) and the Saturdays, Sundays and national holidays (土・日・休日); the holidays are calculated by the integration (2022 to 2099). From December 30 to January 3 the holiday timetable runs, as Osaka Metro announces it for 2026–27 ([the notice](https://subway.osakametro.co.jp/guide/relief_service/2026_2027_nenmatsunenshi_dia.php), read on 2026-12-23: the 28th and 29th and January 4 are weekdays); there is no all-night service on New Year's Eve. The timetable pages said *2025-10-14* when this was written.
- **Trains from the departures**: as for Nagoya, the pages give the departures at each station, not the trains. They are joined from station to station where the integration is sure (the same order, the same destination, a time between them that stays in a narrow range learned from the data), and a line joined below 95 % of its departures would be left as departures alone. Over the five stations from Umeda to Namba, on the real pages of 2026-12-23, all of the 2,400 departures that go on (weekdays and holidays) were joined. A journey reads the stations along its way, not the whole line, so the joining is of those only. The arrival of a train at the last station of its line, which shows no departure of its own, is **estimated** from the running time of the other direction, plus a minute (the pages of the other direction for the last stations are read for it); the end of a line has a page one way only, but two where the trains go on to another company (Tenjinbashisuji 6-chome toward the Hankyu line, Nagata toward the Kintetsu line; the direction pages were checked on eight line ends and one station of each line, the others follow the same pattern).
- **Names**: Japanese as the website writes them, English and kana from [Wikidata](https://www.wikidata.org) (CC0), which gives the coordinates too (needed for the walks of a change), matched on the code of the station on its line; a station is found by its name in any of them (`梅田`, `うめだ`, `Umeda`). Five stations have no kana there (なかもず, 天下茶屋, 天王寺, 玉造, 鴫野) and one no place and no English name (鴫野, Shigino): they are found by their other names, and no walk goes to or from 鴫野.
- **Credit**: the entities carry *Timetables of Osaka Metro read from kensaku.osakametro.co.jp by this installation, for private use. Scheduled times only; not affiliated with Osaka Metro*. The website's terms ([当サイトについて](https://www.osakametro.co.jp/site_info.php), read on 2026-12-23) allow copying for private use and ask to be consulted beforehand for any other: this is for the private use of your household, and nothing read is redistributed; the site has no robots.txt.

### Kobe Municipal Subway (Japan)

The Transportation Bureau of the City of Kobe publishes no open data of its subway timetables, only the pages of its website, [kotsu.city.kobe.lg.jp](https://kotsu.city.kobe.lg.jp/subway/timetable/): one page for each station, with a tab for each direction and the weekdays and the Saturdays, Sundays and holidays in two tables. This provider reads those pages itself, for the private use of your household, and makes a timetable of them. This integration is not linked to the City of Kobe. All the 27 stations of the two lines can be chosen (the Seishin-Yamate line with the Hokushin line, 西神・山手線 and 北神線, from Tanigami to Seishin-chuo, and the Kaigan line, 海岸線), for departures or for a journey, including changes to the other networks of Japan. It needs **no key**.

- **Only the pages that are needed**: the search of a station, and its lines, need no page. A followed station reads its own page (both directions). A journey reads the pages of the stations along the way from the departure to the arrival, changes included (the stations between are needed: the departures are joined from station to station), and (when it ends on another company's network) those toward the stations where a change is possible. At most a few dozen pages, read once, under a progress in the form. A change from one line to the other is at Sannomiya (S03, to Sannomiya-Hanadokeimae, K01: a walk of about 350 m, two stations on the website) or at Shin-Nagata (S09 and K10: one place, two stations on the website).
- **Politely**: one request at a time, at least 2 seconds apart, for all the entries together; the integration says who it is in its `User-Agent`. The pages are kept for 7 days, in `.storage/public_transport/kobe-subway.pages`, shared by all the entries (a new entry reads only what is missing, and removes nothing); older ones are read again a few at a time with the daily update, and one that is 30 days old is no longer used. A page that cannot be read, or that shows no departure where it showed some (the site changed), keeps its last version and a warning goes to the log; no time is ever guessed. An answer 403 or 429 stops every reading from the site for 24 hours (longer if it asks for longer), says so in the log, and the timetable stays as it was last read; nothing works around it. The website's `robots.txt` closes `/wp-admin/` only; no terms of use were found on the pages read.
- **Scheduled times only**: no real time and no delays, no alerts, no platform. The pages give the destination of each departure by a mark glued to its minute (`●43`, `▼9`); what a mark means is what the legend under the table of that direction says (`▼：名谷行 無印：西神中央行`), read for each direction of each page, and never a symbol's own meaning. The legends also give the English names of the destinations (*Seishin-chuo*), which the entities show.
- **Days**: the weekdays (平日) and the Saturdays, Sundays and national holidays (土日・祝日); the holidays are calculated by the integration (2022 to 2099). From December 30 to January 3 the holiday timetable runs, as the Transportation Bureau announces it for 2026–27 (the notice [年末・年始期間ダイヤのお知らせ](https://kotsu.city.kobe.lg.jp/news/information/bus/winter-holiday-timetable/), whose table is an image, read on 2026-12-23: the 28th and 29th and January 4 are weekdays).
- **Which way a tab is**: from the stations its label names against the place of the station of the page on its line (`谷上方面行` at Shin-Kobe goes toward the beginning, `三宮・名谷・西神中央方面行` toward the end), never from the place of the tab; a label that does not tell makes the page unreadable.
- **Trains from the departures**: as for Nagoya and Osaka, the pages give the departures at each station, not the trains. They are joined from station to station where the integration is sure (the same order, the same destination, a time between them that stays in a narrow range learned from the data); a train does not go further than its destination (a train to Myodani ends there), and a line joined below 95 % of its departures would be left as departures alone. Over the seven stations from Sannomiya to Shin-Nagata, on the real pages of 2026-12-23, all of the 3,900 departures that go on (both directions, weekdays and holidays) were joined. A journey reads the stations along its way, not the whole line, so the joining is of those only. A page holds both directions, so the arrival of a train at the end of a line, which shows no departure there, is estimated from the running time of the other direction, plus a minute, with no other page. The Transportation Bureau's own table of the times between stations ([所要時間](https://kotsu.city.kobe.lg.jp/subway/timerequired/), read once on 2026-12-23) agrees with the joined trains: from Sannomiya to Shin-Nagata it says 13 minutes and the trains take 11 to 13 (median 11, from departure to departure); to Kenchomae 2 (1 to 2), Okurayama 4 (3 to 4), Minatogawa-koen 6 (5 to 6), Kamisawa 8 (7 to 8) and Nagata 10 (8 to 10): never longer than the table, and one minute shorter in the middle, as the table counts the stop.
- **Names**: Japanese as the website writes them (some with what is in brackets: *長田（長田神社前）*), the kana from the website, the English names and the coordinates from [Wikidata](https://www.wikidata.org) (CC0), matched on the code of the station (S01 to S17, K01 to K10), else on its name. Tanigami has no English name there, and Itayado (S10) has neither an English name nor a place (the only item Wikidata has for it has no name): they are found by their other names, and no walk goes to or from Itayado.
- **Credit**: the entities carry *Timetables of the Kobe Municipal Subway read from kotsu.city.kobe.lg.jp by this installation, for private use. Scheduled times only; not affiliated with the City of Kobe*.

### Fallback zip for the companies read page by page

Seibu, JR East, Osaka Metro and the Kobe subway are read page by page by your own Home Assistant (above). A site may refuse those requests; for that case you can make the timetable once on a PC and copy it by hand: `python scripts/build_fallback.py <provider id> --pages <folder of page files> --out <folder>` (for instance `seibu`) makes `<provider>.fallback.zip` and `<provider>.fallback.json` from the page files the integration keeps (`<provider>.pages/`), with the integration's own code and no network access; `--read` first reads the missing pages of the whole network from the site, politely and stopping at the first refusal. Copy both files next to the provider's own zip, into `/config/.storage/public_transport/`. Home Assistant keeps reading its pages and uses the fallback only when they do not give a timetable (a needed page unreadable, or, with the whole network option, more than 2 % of the network's pages missing); it never writes, renames or deletes it. A zip made for another address, or that is not a GTFS zip, is ignored with a warning. The sensors of a whole network entry and the diagnostics tell which one is used (`timetable_source`: `pages` or `fallback`, with the fallback's date and revision).

### Subway open data (Japan)

The cities of Fukuoka and Nagoya publish the timetables of their subways as open files. This provider downloads them in memory, makes a timetable of them (the spreadsheets are read by the integration itself, `.xls` and `.xlsx`, with no dependency), and needs **no key**: choose **Subway open data**, then the city, for the departures at a station or for a journey (changes to the ODPT, GTFS-JP and Seibu networks included).

| City | Lines | Files | Licence and credit |
|---|---|---|---|
| Fukuoka (福岡市営地下鉄) | Kuko (空港線), Hakozaki (箱崎線) and Nanakuma (七隈線): 36 stations | Two spreadsheets of the [Transportation Bureau](https://subway.city.fukuoka.lg.jp/subway/about/material.php) (`.xls` and `.xlsx`): a column for each train | CC BY, *福岡市交通局 (CC BY)* |
| Nagoya (名古屋市営地下鉄) | Higashiyama (東山線), Meijo (名城線), Meiko (名港線), Tsurumai (鶴舞線), Sakura-dori (桜通線) and Kamiiida (上飯田線): 87 stations | The dataset [地下鉄駅別ポケット時刻表](https://data.bodik.jp/dataset/231002_7107070000_subway-timetable) of data.bodik.jp: a ZIP for each line, a spreadsheet for each station, with the departures only | CC BY 4.0, *名古屋市 (CC BY 4.0)* |

- **How old the timetables are**: Nagoya publishes several ZIPs for each line (one for each revision); the newest is used, and its date, written in the name of its file, is shown in the diagnostics. When this was written (2026-12-23) the newest were: Higashiyama 2025-03-29, Meijo and Meiko 2025-09-29, Tsurumai and Kamiiida 2024-03-16, Sakura-dori 2023-09-16. The city may have revised a timetable since without the open data following: check the city's website before relying on it. Fukuoka's files said they were last changed on 2026-04-01 (Kuko and Hakozaki) and 2026-11-24 (Nanakuma); the diagnostics show these dates too.
- **Downloaded politely**: the files are small (about 0.6 MB for Fukuoka, 3 MB for Nagoya) and asked for with the integration's name, at most once a day, with their ETag and date (nothing is downloaded when the city's catalogue says a file is the same), and once a month in any case, so that the calendar of the timetable (13 months) never runs out. A file that cannot be downloaded or read keeps the timetable made before, with a warning in the log.
- **Days**: Fukuoka has the weekdays, the Saturdays, and the Sundays and national holidays (its sheets 平日, 土曜 and 休日); Nagoya has the weekdays, and the Saturdays, Sundays and national holidays together (平日 and 土曜・日曜・休日). The holidays are calculated by the integration (2022 to 2099). At the New Year the holiday timetable runs, as the operators announce it for 2026–27: from December 30 to January 3 in Fukuoka, from December 29 to January 3 in Nagoya. What the files do not hold is not known: the special timetable of Nagoya's Higashiyama line from December 31 to January 3 (the holiday one is shown instead, and may differ), the trains of New Year's night, and those of events. Check the operator for those days.
- **Fukuoka**: the files give trains. A train from Kaizuka to Meinohama is one trip (shown on the Kuko line, where it runs the most). The trains that go on to JR Kyushu (Chikuzen-Maebaru, Karatsu…) end at Meinohama in the data, with their real destination: the file gives their arrival there only, so they cannot be boarded at Meinohama (the ones that come from JR are boarded there). Times past midnight belong to the day before.
- **Nagoya**: the files give the departures at each station, not the trains. The integration joins them from station to station where it is sure: the departures at two neighbouring stations of a line go in the same order, to the same destination (the marks of the remarks, 犬 for 犬山行…), with a time between them that stays in a narrow range learned from the data; a departure is joined to the next one only when every way to pair the two lists agrees on it. A departure with no sure successor stays alone, and no time is made up. The arrival of a train at its last station, which shows no departure of its own, is **estimated** from the running time of the other direction, plus a minute (as for Seibu), and the stop only lets passengers off. When this was written, 99.4 to 100 % of the departures that go on were joined on every line (Higashiyama 100 %, Meijo 99.4 %, Meiko, Tsurumai, Sakura-dori and Kamiiida 100 %: the diagnostics show the figures); a line below 95 % would be left as departures alone, and the diagnostics would say so. The joins were checked to stay the same whatever the width of the gap allowed, not against the operator's train diagrams.
- **The Meijo loop**: its trains run clockwise (右回り) and counter-clockwise (左回り); a train that comes back to a station it called at is cut there and goes on as another trip (a journey that crosses that station changes there). Its trains to the Meiko line end at Kanayama (nobody boards them there: the Meiko line has the trip), and the Meiko trains toward the loop end at Kanayama with an estimated arrival: the journey changes there.
- **Meitetsu and JR**: the trains of the Tsurumai and Kamiiida lines that go on to Meitetsu (Inuyama, Iwakura, Toyotashi, Komaki…) keep that destination, and end at Kami-Otai, Akaike or Kamiiida, where their last departure is boarded.
- **Scheduled times only**: no real time and no delays, no alerts, no platform.
- **Names**: Japanese in the files; English names and kana from [Wikidata](https://www.wikidata.org) (CC0), which gives the coordinates of the stations too (needed for the walks of a change). Every station has its coordinates and English name; Wikidata has the kana of 13 of the 123 only, the others are found by their Japanese or English name (`天神`, `Tenjin`).
- **Credit**: the entities carry *Data: 福岡市交通局 (CC BY)* with the address of the city's page, or *Data: 名古屋市 (CC BY 4.0), processed by this integration* with the dataset's. The data are processed by this integration (read, joined, estimated): do not contact the cities about them.

### Île-de-France Mobilités, TCL and CTS

| Network | Departures | Stops and lines | Alerts |
|---|---|---|---|
| IDFM | PRIM `stop-monitoring` (one request per stop; 1,000,000 a day) | `arrets-lignes`, `referentiel-des-lignes` (official colors) | PRIM `general-message`, for the lines seen at the followed stops |
| TCL | `tcl_sytral.tclpassagearret` (one request per stop) | `tcl_sytral.tclarret` (lines from `desserte`) | `tcl_sytral.tclalertetrafic_2` |
| CTS | SIRI `stop-monitoring` (one request per stop) | `stoppoints-discovery`, `lines-discovery` (official colors) | SIRI `general-message` |

Their bike stations come from the GBFS feeds of Vélib', Vélo'v and Vélhop, without a key. The park-and-rides come from `tcl_sytral.tclparcrelaistr` (TCL, same account) and from `occupation-parkings-temps-reel` of [data.strasbourg.eu](https://data.strasbourg.eu) (CTS, without a key).

### Network logos

The card shows the network's logo on its banner when the integration ships `frontend/logos/<network>.svg` (or `.png`) (`star`, `idfm`, `tcl`, `cts`; a GTFS-RT network as `gtfs-<dataset>.svg`) and every stop of the card belongs to that network; otherwise it keeps its icon. Shipped: STAR, CTS and TCL (Wikimedia Commons), Île-de-France Mobilités ([Simple Icons](https://simpleicons.org), CC0), Tisséo, TaM, Fil Bleu (Wikimedia Commons, PNG), TBM, Naolib, ilévia, Astuce, Lignes d'Azur, LiA, Irigo (Wikimedia Commons). The logos remain the trademarks of their networks.

### Adding a network

A network is a class of `custom_components/public_transport/providers/` deriving from `Provider` (`providers/base.py`) and registered in `providers/__init__.py`. It implements:

| Method | Returns |
|---|---|
| `search_stops(query)` | Stops matching a name |
| `lines_at_stop(stop)` | Lines serving a stop |
| `lines()` | Every line, with its colors |
| `departures(stops)` | Coming departures of several stops, in as few requests as the API allows |
| `alerts()` | Current traffic alerts (optional) |

The config flow, sensors and cards then work unchanged. A provider that serves many networks sets `needs_network` (the config flow asks which one, see `providers/gtfs.py`); one whose API needs a key sets `api_key_mode = "required"`. Contributions for other networks are welcome.

## Development

The frontend source is split into ES modules under `src/public-transport-card/` (entry `src/public-transport-card/index.js`). `node scripts/build-frontend.mjs` (or `npm run build`) assembles them into `custom_components/public_transport/frontend/public-transport-card.js`, not committed: build before the tests, the screenshots and the release. Modules share one scope once assembled, so top-level names stay unique; a new module must be listed in its `index.js`.

```bash
npm ci && npm run build          # assembles the frontend files the tests and screenshots read
pip install -r requirements_test.txt && pytest
npm ci && npm test               # assembles the frontend (npm run build), then the card tests (node --test)
npm run split:check              # checks the translation split the release makes
pip install playwright pillow && playwright install chromium
python scripts/screenshots.py    # renders the stills and every animation GIF (needs ffmpeg) into screenshots/
```

Python tests live in `tests/` (pytest, every API answer mocked: no network needed); the card's JavaScript tests live in `test/`.

### Releasing

1. Bump the version in `custom_components/public_transport/manifest.json`, `TRANSPORT_CARD_VERSION` in `src/public-transport-card/card-picker.js` and `package.json`
2. Add a `## <version>` section at the top of [CHANGELOG.md](https://github.com/juju35/ha-public-transport/blob/main/CHANGELOG.md)
3. Merge to `main`, then run the **Release** workflow by hand (`gh workflow run release.yml`): it creates the tag and the GitHub release with the changelog section as notes

## Translations

The integration and the cards follow the language of Home Assistant (the card's `language` option can force another one). In the release, the card file keeps English only; each other language is a small file next to it, loaded when needed. Currently supported:

| Language | Code |
|---|---|
| English | `en` |
| Français | `fr` |
| Deutsch | `de` |
| Español | `es` |
| Српски | `sr` |
| Srpski (latinica) | `sr-Latn` |
| Italiano | `it` |
| Nederlands | `nl` |
| Português (Portugal) | `pt` |
| Polski | `pl` |
| Română | `ro` |
| Dansk | `da` |
| Svenska | `sv` |
| Български | `bg` |
| Русский | `ru` |
| Українська | `uk` |
| Magyar | `hu` |
| Slovenčina | `sk` |
| Čeština | `cs` |
| Slovenščina | `sl` |
| Latviešu | `lv` |
| Ελληνικά | `el` |

Brazilian Portuguese (`pt-BR`): pt-BR uses the European Portuguese texts, in the integration and the cards.

Contributions for additional languages are welcome!

## Credits

Departures, lines and alerts: [STAR open data](https://data.explore.star.fr) (Rennes Métropole / Keolis Rennes), under the [Open Database License (ODbL)](https://opendatacommons.org/licenses/odbl/); [Île-de-France Mobilités](https://prim.iledefrance-mobilites.fr) (PRIM and open data); [data.grandlyon.com](https://data.grandlyon.com) (SYTRAL Mobilités / TCL); [CTS](https://www.cts-strasbourg.eu/fr/portail-open-data/); the [Public Transportation Open Data Center](https://www.odpt.org) (ODPT) and its operators, among them the Bureau of Transportation of the Tokyo Metropolitan Government (Toei, CC BY 4.0); the [GTFS Data Repository](https://gtfs-data.jp) of Japan and the operators of its feeds (Hirosaki City for the Konan Railway, Yamagata Railway, Toyama Chiho Railway, Manyosen, Akechi Railway, Ise Railway, Asa Coast Railway, Tosaden Kotsu, the Kumamoto City Transportation Bureau and Kumamoto Electric Railway), under CC0 1.0, CC BY 4.0 or CC BY 2.1 JP according to the network; the networks of [transport.data.gouv.fr](https://transport.data.gouv.fr), each under its own licence; the timetable pages of [seibu.ekitan.com](https://seibu.ekitan.com) and [timetables.jreast.co.jp](https://timetables.jreast.co.jp) [kensaku.osakametro.co.jp](https://kensaku.osakametro.co.jp/timetable/ja/sp/subway/dia/rail/10) and [kotsu.city.kobe.lg.jp](https://kotsu.city.kobe.lg.jp/subway/timetable/) (the Transportation Bureau of the City of Kobe), read by each installation (not redistributed), and the open timetables of the [Transportation Bureau of the City of Fukuoka](https://subway.city.fukuoka.lg.jp/subway/about/material.php) (福岡市交通局, CC BY) and of the City of Nagoya ([data.bodik.jp](https://data.bodik.jp/dataset/231002_7107070000_subway-timetable), 名古屋市, CC BY 4.0), processed by this installation; and the English names and coordinates of the stations of JR East, the English names, kana and coordinates of the stations of Osaka Metro, the English names and coordinates of the stations of the Kobe subway, the English names, kana and coordinates of the stations of Seibu Railway and of the Fukuoka and Nagoya subways, from [Wikidata](https://www.wikidata.org) (CC0 1.0). Network logos: [Wikimedia Commons](https://commons.wikimedia.org) and [Simple Icons](https://simpleicons.org), trademarks of their owners.

## License

[MIT](https://github.com/juju35/ha-public-transport/blob/main/LICENSE)

## Support

If you find this project useful, you can support its development:

<a href="https://buymeacoffee.com/julienstep9"><img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" alt="Buy Me a Coffee" height="50"></a>
