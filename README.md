# Banger Board

Schedules and game ratings for the NHL, MLB, NFL, Premier League and La Liga.

This season's schedule for every team, where to watch each game, and a rating for upcoming games. Choose **Hockey**, **Soccer**, **Baseball** or **Football** at the top of the page; Hockey and Soccer then let you pick the league (NHL or World Juniors; Premier League or La Liga) and remember your last choice.

There are two ways to use it: on your PC (below), or as a [website that installs like an app](#put-it-online).

## Start it
Double-click `Start Banger Board.bat`. Your browser opens the page. Keep the black window open while you use the app; close it to stop.

The first start spends a few minutes loading penalty history. You can use the app meanwhile; ratings update when it finishes.

Needs Python 3 and nothing else.

## Use it on a phone
1. Connect the phone to the same Wi-Fi as the PC.
2. On the PC, press **Use on phone** and scan the QR code with the phone's camera. You can also type the address shown under it.
3. The phone shows the steps for adding it to the home screen, so it opens from an icon.

If Windows asks about network access the first time, allow the type your home network is set to (Settings > Network & internet shows Private or Public). The PC must be on with the app running. The address can change if your router gives the PC a new one. Favorites are saved separately on each device.

To keep the app on this PC only, run `python server.py --local-only`.

## Home team and local TV
Choose your **Home team** to include the local channels that carry its games. They are marked "your local TV", and the TV-only filter counts them along with national TV. Your home team is separate from your favorites and doesn't change ratings.

## NHL Center Ice
Games marked **Center Ice: Likely** are probably on the US out-of-market package. The NHL feed doesn't list Center Ice, so this is an estimate: regular-season games that aren't on US national TV and don't involve your home team. Set your home team, because its games are normally blacked out on Center Ice. Check your TV provider for the channel number. The label is hidden when Channels is set to Canada, and it doesn't affect the hot list or the TV-only filter.

## Hot list
The **Hot list** button shows every Banger in the next 7 days that is on national TV or your home team's local TV. National TV follows the Channels setting. If there are none, it shows the next Banger after that. Press the button again to go back to the full schedule.

## Choose your sports and filters
- **Sports** (top right) chooses which leagues appear at the top of the page. A sport disappears when all its leagues are off, and a sport with only one league left shows no league row. At least one league stays on. The choice is saved on each device, so everyone picks their own, and leagues added later appear until turned off.
- **Filters**, under the date, opens and closes the team, rating, sort, channel and other settings. It remembers whether it was open, and shows how many filters are narrowing the list (for example "Filters · 2 on").

## Soccer
Soccer covers Premier League and La Liga matches, using ESPN's public feed. Each league has its own favorites and filters.

- Premier League channels are announced late. Until then a match says "US channel not announced yet". La Liga channels are usually listed for the whole season.
- "Date and time not final" means the league hasn't confirmed the kickoff, so the match could move by a day or more.
- There are no Canadian listings.
- The hot list shows every Banger in the next 7 days, with or without a channel.
- Home team, Channels and TV-only don't apply to soccer.

| Factor | Points | Based on |
|---|---|---|
| Team quality | 25 | Points per match and goal difference |
| Title, Europe, relegation | 25 | How close both teams are to those places |
| Evenness | 15 | How closely matched the teams are |
| Goals and form | 15 | Goals per match, last 5 results |
| Rivalry | 12 | `soccer_rivalries.json` |
| Bad blood | 8 | Cards in meetings this season and last; a red counts as three yellows |

A **Banger** is 55 or more and **Solid** is 34 or more. Both leagues use the same cutoffs, so a Banger means the same in each. Change them in `soccer_rating.py`.

## Baseball
Baseball covers MLB, using MLB's own public feed. Home team, Channels and the TV-only filter work as they do for hockey. Spring training games are listed but not rated. In the off-season, the app shows next season once its schedule is out.

- Channels and starting pitchers are announced closer to each game. The hot list includes games whose channels aren't announced yet.
- Until teams have played 40 games, ratings lean partly on last season's results.

| Factor | Points | Based on |
|---|---|---|
| Team quality | 22 | Winning percentage and run difference |
| Playoff race | 20 | Closeness to the division lead or wild card line |
| Starting pitchers | 20 | Earned run average and baserunners allowed, this season and last |
| Evenness | 13 | How closely matched the teams are |
| Rivalry | 13 | `baseball_rivalries.json`; division games get 40% |
| Runs and form | 12 | Runs per game, last 10 games |

A **Banger** is 54 or more and **Solid** is 42 or more. Change these in `baseball_rating.py`.

## Standings and stats
Use **Schedule**, **Standings** and **Stats** under the sport buttons. The page remembers your choice.

- **Standings** follow each league's own grouping. Hockey shows the top 3 in each division, then each conference's wild card race; a dashed line marks the last wild card spot. Soccer tables show coloured bands for European places and relegation. Letters after a team show what it has clinched, explained under the tables.
- **Stats** show the top 10 in each league's main categories. Players on your favorite teams are starred and highlighted.
- In Stats, use **Show** to pick a team instead: its players and their season totals, in tables such as Skaters and Goalies, Hitters and Pitchers, Passing to Kicking, or Players and Goalkeepers. Your favorite teams are listed first, and the choice is remembered for each sport. Player stats refresh every 3 hours, since they change only after games. To change the columns, edit `rosters.py`.
- On a phone, teams show as abbreviations and a few less important columns are hidden. Wide tables scroll sideways.
- In baseball's off-season, both show last season's final results until the new season starts.
- They update with the schedule, every 15 minutes. If they can't be fetched, the last ones stay. To change the categories, edit `tables.py`.

## Logos and the footer
Untick **Team logos** to show team abbreviations instead; no logos are then downloaded. The choice is saved on each device and applies to every sport. The footer says the site is unofficial and where the data comes from. Edit it in `static/index.html`.

## Football
Football covers the NFL, using ESPN's public feed. Channels are for the US. Preseason games and the Pro Bowl are listed but not rated; playoff games are rated once both teams are known.

- Sunday afternoon CBS and FOX games are regional, so each area gets only some of them. They're marked "Regional (only in some areas)". Choose your home team to count its games as local TV, since both teams' home areas always get them.
- Evenness uses the betting line when one is posted, usually about a week ahead.
- Until teams have played 6 games, ratings lean partly on last season's results.

| Factor | Points | Based on |
|---|---|---|
| Team quality | 25 | Winning percentage and point difference |
| Playoff race | 25 | Closeness to the division lead, the wild card line or the top seed |
| Evenness | 18 | The betting line, or how closely matched the teams are |
| Points and form | 17 | Points per game, last 4 results |
| Rivalry | 15 | `football_rivalries.json`; division games get 60% |

A **Banger** is 60 or more and **Solid** is 38 or more. Change these in `football_rating.py`.

## World Juniors
Under Hockey, **World Juniors** covers the IIHF World Junior Championship (under-20), every game from the group stage to the gold medal game, using TSN's public score feed. Knockout games are listed as "To be decided" until the teams are known, and are rated by their round meanwhile.

- Channels: TSN and RDS in Canada, and NHL Network in the US. NHL Network doesn't carry every game; the ones it skips are listed under `us_tv` in `wjc_teams.json`, so update that for each tournament.
- The feed has no standings, so the group tables are worked out here from the results. Ties are broken by goal difference, while the IIHF looks at results between the tied teams first, so a tied group may differ slightly from the official table.
- The feed has no player stats, so Stats has none.
- Between tournaments the last one stays on the page.

| Factor | Points | Based on |
|---|---|---|
| What's at stake | 35 | The round (gold medal game highest), and in the group stage a quarter-final place or first place on the line |
| Team quality | 25 | Each country's usual strength from `wjc_teams.json`, moving toward its results during the tournament |
| Evenness | 20 | How closely matched the teams are |
| Rivalry | 15 | `wjc_teams.json` |
| Home crowd | 5 | Canada playing at home |

A **Banger** is 54 or more and **Solid** is 36 or more. Change these in `wjc_rating.py`, and the starting strengths in `wjc_teams.json` (for example if Russia returns, or a country is promoted).

## How hockey ratings work
Each upcoming game gets up to 100 points. Open "How it scored" on a game to see where they came from.

| Factor | Points | Based on |
|---|---|---|
| Team quality | 25 | Points percentage and goal difference |
| Playoff stakes | 20 | Closeness in the standings and to the playoff cutoff |
| Evenness | 15 | How closely matched the teams are |
| Scoring and form | 15 | Goals per game, last 10 games |
| Rivalry | 10 | `rivalries.json`; division games get half |
| Bad blood | 10 | Penalty minutes in meetings this season and last |
| Home-and-home | 5 | Back-to-back games against each other, one in each building |

Early in the season, part of the playoff points moves to quality and evenness.

Few games do well on everything, so scores run lower than school grades. **Banger** is 54 or more, **Solid** is 36 or more, and anything lower is a **Snoozer**. When these were set in December 2026, that was about the top 15% of remaining games and the next 35%.

Favorites never change a rating. Games more than three weeks away are marked as early estimates because they use today's standings.

## Adjust it
- Points and cutoffs: `WEIGHTS`, `GREAT` (Banger) and `GOOD` (Solid) at the top of `rating.py`. Keep the weights adding up to 100.
- Rating names: `LABELS` at the top of `static/app.js`, and the Rating filter in `static/index.html`.
- Rivalries: `rivalries.json`.

Restart the app after a change.

## Put it online
The website version is the same page with the data saved as files. GitHub can rebuild and host it for free, using `.github/workflows/publish.yml`:

1. Create a **public** GitHub repository and push this folder to its `main` branch. The `data` folder is left out automatically.
2. In the repository, open Settings > Pages and set Source to **GitHub Actions**.
3. Open the Actions tab and run **Publish website**. The first run takes a few minutes.

After that it updates about every 30 minutes, though GitHub sometimes runs late. The code and the page are visible to anyone. GitHub pauses scheduled updates after 60 days without changes to the repository; you can turn them back on from the Actions tab.

To install it, open the website on your phone:
- **Android:** press **Add to phone**, then **Install**.
- **iPhone:** press **Add to phone** and follow the steps. Set your favorites after installing.

Scanning the QR code from **Use on phone** on a computer opens these steps directly.

If you're offline, it shows the last copy you loaded, without team logos. To build it yourself, run `python build_site.py`; the result is in `site`.

The app name is in `static/manifest.webmanifest` and `static/index.html`. The icons are in `static/icons`.

## Good to know
- Data comes from the NHL's and MLB's own feeds and from ESPN's and TSN's. They are free but unofficial, so they could change without notice. If it is unreachable, the app shows its saved copy and says how old it is.
- Scores refresh about every 15 minutes while the page is open; this is not a live scoreboard.
- Deleting the `data` folder is safe. The app downloads everything again.
- Run the tests with `python -m unittest discover tests`.
