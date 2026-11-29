# Officials refresh after the 2026 election (plan, no data changed yet)

New officeholders take office in January 2027. The site must keep showing the people **currently** in office, so
nothing is swapped early, and every change comes from an official or CC0 source we open and read.

## Key dates

| Date | What changes | Pages affected |
|---|---|---|
| Jan 1, 2027 (varies by state/county) | Many county and some state executive offices turn over (e.g. Kitsap County commissioners) | address results (local cards) |
| **Jan 3, 2027** | 120th Congress convenes; new House members and newly elected senators are sworn in | `/official/fed/*`, address results, sitemap, JSON-LD |
| **Jan 11, 2027** | Washington Legislature convenes (2027 session); newly elected WA legislators are seated | `/official/st/*` for WA, address results |
| Other states | Most legislatures convene in January; a few later | `/official/st/*` |

## Data files and sources

| File | Source | Refresh with |
|---|---|---|
| `data/legislators-current.json`, `data/legislators-social-media.json`, `static/photos/` | unitedstates/congress-legislators (CC0), which updates on swearing-in day | `python scripts/fetch_data.py` |
| `data/state_people.json` | openstates/people (CC0) | `python scripts/fetch_data.py` |
| `data/local_officials.json`, `data/local_manual.json` | city/county official sites (verified-only) | `scripts/build_local_officials.py`, `scripts/apply_manual.py` |
| `data/officials_elect.json` | state certified results (the "elected, takes office" notes) | by hand; clear entries once the person is in office |
| `CENSUS_VINTAGE` (app.py / env) | Census geocoder | switch to the 120th Congress district vintage once the new members are seated (today's `Current_Current` already returns the 120th map) |
| `data/lastmod.json` | git history | `python scripts/build_lastmod.py` (last step of every refresh PR) |

## Steps

1. **Congress (on or after Jan 4, 2027).** Run `scripts/fetch_data.py` once congress-legislators shows the 120th
   Congress (check that a known new member is present and a departing member is gone). Download any missing photos.
   Switch `CENSUS_VINTAGE` to the 120th Congress districts (check the geocoder's vintage list) so addresses match the
   new districts, in the same PR. Spot-check WA-6, WA-8 and an at-large state against house.gov / senate.gov.
2. **Washington Legislature (on or after Jan 12, 2027).** Wait until Open States lists the 2027 WA members (compare
   against <https://leg.wa.gov/legislators/>), then re-run `scripts/fetch_data.py`. Spot-check the Kitsap districts
   (23rd, 26th, 35th) by address.
3. **Other states.** Repeat as each legislature is seated; Open States usually catches up within days.
4. **Local.** Re-verify Kitsap County and the top-city mayors whose terms started in January, from official sites only.
5. **Post-election notes.** Remove `officials_elect.json` entries for people now in office (the cards then show them normally).
6. **Sitemap and search.** Run `scripts/build_lastmod.py`. After the deploy is live, run
   `python scripts/indexnow_ping.py --since <refresh date>` so search engines recrawl changed profiles. Removed members'
   `/official/fed/<id>` pages will 404 and drop out of the sitemap automatically.

## Tests to run / add in each refresh PR

* Full suite: `python -m unittest discover -s tests` (all must pass).
* `tests/test_seo.py` already checks every federal and state `Person` JSON-LD block and that every sitemap URL has a lastmod.
* Add pins for a few known changes: a new member's bioguide present and serving `/official/fed/<id>`, a departed
  member returning 404, and an address in a redrawn district resolving to the right member.
* Browser check: home page lookup for a Kitsap address (e.g. Olalla) shows the right U.S. House member, senators and WA legislators.
