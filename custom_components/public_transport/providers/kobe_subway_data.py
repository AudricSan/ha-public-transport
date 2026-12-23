"""The stations and lines of the Kobe Municipal Subway (神戸市営地下鉄): what the timetable pages are asked for.

- `STATIONS`: (page, code, name, English name, kana, latitude, longitude). The page is the station's address on
  kotsu.city.kobe.lg.jp (`/subway/timetable1/<page>/`, one page for both directions), the code its number on the line
  (S01 to S17, K01 to K10), the name and the kana are as the list of stations (`/subway/timetable/`) writes them, read
  on 2026-12-23. The English names and the coordinates come from Wikidata (CC0 1.0, https://www.wikidata.org), matched
  on the code of the station, else on its name; a station Wikidata has none for has none. Sannomiya (S03) and
  Sannomiya-Hanadokeimae (K01), Nagata and Shin-Nagata (S09 and K10) are two stations each on the website.
- `LINES`: (id, name, English name, the codes of the stations in the order of the list). The Seishin-Yamate line and
  the Hokushin line are the website's one list (谷上 to 西神中央, S01 to S17): the trains run through; the Kaigan line
  is the other (K01 to K10).
"""

from __future__ import annotations

STATIONS = (
    ("tanigami", "S01", "谷上", None, "たにがみ", 34.76153, 135.17146),
    ("shinkobe", "S02", "新神戸", "Shin‐Kobe", "しんこうべ", 34.7047, 135.19567),
    ("sannomiya", "S03", "三宮", "Sannomiya", "さんのみや", 34.69388, 135.19246),
    ("kenchomae", "S04", "県庁前", "Kenchōmae", "けんちょうまえ", 34.69083, 135.18389),
    ("okurayama", "S05", "大倉山", "Ōkurayama", "おおくらやま", 34.6847, 135.174),
    ("minatogawakoen", "S06", "湊川公園", "Minatogawa-kōen", "みなとがわこうえん", 34.6791, 135.1671),
    ("kamisawa", "S07", "上沢", "Kamisawa", "かみさわ", 34.6734, 135.1584),
    ("nagata", "S08", "長田（長田神社前）", "Nagata", "ながた", 34.66861, 135.15139),
    ("s-shinnagata", "S09", "新長田（鉄人28号前）", "Shin-Nagata", "しんながた", 34.65842, 135.14606),
    ("itayado", "S10", "板宿", None, "いたやど", None, None),
    ("myohoji", "S11", "妙法寺", "Myōhōji", "みょうほうじ", 34.675, 135.11),
    ("myodani", "S12", "名谷", "Myōdani", "みょうだに", 34.67931, 135.09424),
    ("sogoundokoen", "S13", "総合運動公園", "Sōgō Undō Kōen", "そうごううんどうこうえん", 34.6817, 135.076),
    ("gakuentoshi", "S14", "学園都市", "Gakuen-Toshi", "がくえんとし", 34.6812, 135.0578),
    ("ikawadani", "S15", "伊川谷", "Ikawadani", "いかわだに", 34.6878, 135.0412),
    ("seishinminami", "S16", "西神南", "Seishin-minami", "せいしんみなみ", 34.6993, 135.0302),
    ("seishinchuo", "S17", "西神中央", "Seishin-chūō", "せいしんちゅうおう", 34.71946, 135.01751),
    (
        "sannomiya-hanadokeimae",
        "K01",
        "三宮・花時計前",
        "Sannomiya-Hanadokeimae",
        "さんのみや・はなどけいまえ",
        34.6917,
        135.1957,
    ),
    (
        "kyukyoryuchi-daimarumae",
        "K02",
        "旧居留地・大丸前",
        "Kyūkyoryūchi-Daimarumae",
        "きゅうきょりゅうち・だいまるまえ",
        34.6891,
        135.19,
    ),
    ("minatomotomachi", "K03", "みなと元町", "Minatomotomachi", "みなともとまち", 34.6856, 135.1842),
    ("harborland", "K04", "ハーバーランド", "Harborland", "はーばーらんど", 34.67854, 135.17871),
    ("chuoichibamae", "K05", "中央市場前", "Chūō-Ichibamae", "ちゅうおういちばまえ", 34.6659, 135.1759),
    ("wadamisaki", "K06", "和田岬", "Wadamisaki", "わだみさき", 34.6569, 135.175),
    ("misakikoen", "K07", "御崎公園", "Misaki-Kōen", "みさきこうえん", 34.65464, 135.165),
    ("karumo", "K08", "苅藻", "Karumo", "かるも", 34.6534, 135.1565),
    ("komagabayashi", "K09", "駒ヶ林（三国志のまち）", "Komagabayashi", "こまがばやし", 34.6522, 135.1495),
    ("k-shinnagata", "K10", "新長田（鉄人28号前）", "Shin-Nagata", "しんながた", 34.65842, 135.14606),
)

LINES = (
    (
        "S",
        "西神・山手線、北神線",
        "Seishin-Yamate Line / Hokushin Line",
        "S01 S02 S03 S04 S05 S06 S07 S08 S09 S10 S11 S12 S13 S14 S15 S16 S17",
    ),
    ("K", "海岸線", "Kaigan Line", "K01 K02 K03 K04 K05 K06 K07 K08 K09 K10"),
)
