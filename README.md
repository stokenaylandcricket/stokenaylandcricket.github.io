# Stoke-Nayland CC stats and umpire's clicker

The website is in `site/`. GitHub rebuilds it whenever a file here changes, and checks PlayHQ for finished games every half hour through the afternoon and evening in season.

**This repository is public. Never put API keys or junior players' full names in it.**

## Settings (Settings > Secrets and variables > Actions)
| Secret | What it is |
|---|---|
| `PLAYHQ_API_KEY` | The club's PlayHQ public API key |
| `PLAYHQ_ORG_ID` | The club's PlayHQ organisation ID (the long version) |
| `PRIVATE_NAMES` | Optional. Full names, separated by commas, to always show as initial and surname, such as under-18s in senior sides |

## Files to edit (in `data/`)
| File | Use |
|---|---|
| `history.csv` | Past seasons: one row per player, season and grade. Written by `import_playhq_report.py`; older seasons can be added by hand |
| `corrections.csv` | Same columns. A row here replaces that player's whole line for that season and grade |
| `honours.csv` | The Honours Board. Hundreds and five-wicket hauls from PlayHQ are added automatically |
| `results.csv` | Older results, and premierships (`Premiers` = yes) |
| `names.csv` | Joins a PlayHQ spelling to the name in our records |
| `names-to-check.csv` | Written by the sync: PlayHQ names that match nobody in our records |
| `settings.json` | `playhq_from_season` is the first season PlayHQ supplies. Master sheet rows from that season on are ignored once PlayHQ games arrive, so nothing counts twice |

## Loading PlayHQ reports
In PlayHQ: Reports > Legacy Reports > Statistics > Grade Statistics Report. Then run `python3 scripts/import_playhq_report.py` with the downloaded files. Don't commit the reports themselves.

The sample players disappear by themselves when the first real figures arrive.
