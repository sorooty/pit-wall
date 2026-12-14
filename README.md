# PIT-WALL

![PIT WALL banner](assets/banner.png)

**Replay any Formula 1 race from 2023 onwards on your desktop, the way a pit wall engineer watches it.**
Cars on the track map, live classification, driver telemetry, flags, weather, all rebuilt from open timing data.
And on top of it, the question every pit wall asks: **when do we stop, and on which tyres?**

![A race replayed: 2024 Saudi Arabian Grand Prix, lap 21](assets/main_capture.png)

---

## Why I built this

I love watching Formula 1. Every race weekend I am in front of the screen, and one question kept coming back while the race unfolded:

> Why do they change tyres, how and why do tyres wear out during a race, and how much does a pit stop really shape a driver's result?

In other words: **what is the real weight of tyre choice and pit strategy in winning a Grand Prix?**

I kept telling myself I would dig through the internet to understand it properly, and I never found the time. My favourite driver is Lewis Hamilton, and with Ferrari things are not exactly going his way at the moment. Every questionable strategy call on the radio made the question sharper.

I am also a machine learning student, passionate about AI and software. I wanted a project that would be intellectually demanding but fun enough to keep me hooked for months. Rebuilding the pit wall myself, with real data, ticked both boxes. This is it.

---

## Contents

- [A race, replayed](#a-race-replayed)
- [Tour of the screen](#tour-of-the-screen)
- [What the replay does not tell you](#what-the-replay-does-not-tell-you)
- [A strategy, predicted](#a-strategy-predicted)
- [Getting started](#getting-started)
- [Under the hood](#under-the-hood)
- [Project structure](#project-structure)
- [Data notes](#data-notes)
- [What comes next](#what-comes-next)

---

## A race, replayed

The screenshot above is the **2024 Saudi Arabian Grand Prix**, lap 21. Verstappen leads, Perez follows, and in ninth place sits a certain Oliver Bearman, 18 years old, called up by Ferrari the day before to replace Carlos Sainz. The orange block on the timeline is the safety car after Stroll's crash on lap 7. The leaderboard already shows who used it to pit for hards (**H**) and who stayed out on mediums (**M**).

That is the whole idea: one window where you can *see* a strategy play out.

It starts in the terminal:

```
python -m pit_wall.replay_app
```

A small menu lets you pick a season, a Grand Prix and a session (Race or Sprint). Every step has a **Back** entry, the first one has **Exit**, and the key hints stay on screen (`↑↓ move · Enter select · Ctrl+C quit`). The chequered flag waves for a second, then the replay window opens.

---

## Tour of the screen

### Track map

<img src="assets/track_map.png" alt="Track map" width="260" align="right">

The circuit outline comes from the fastest lap of the race. Every car is a dot in its team colour, moving smoothly at 60 fps even though the data comes at 4 Hz (two frames are blended). Followed drivers get a white ring and their name.

The track itself changes colour with the race status: grey when clear, yellow, orange for the safety car, red for a red flag. Cars in the pit lane fade out, retired cars disappear.

<br clear="right">

### Leaderboard

<img src="assets/leaderboard.png" alt="Leaderboard" width="340" align="right">

Position, team stripe, driver code, current tyre compound and the gap, either **interval** to the car ahead or **gap to the leader**. Press `G` to switch, the third view shows the **finish chances**: win, podium, points. Badges on the right tell the story of each car: `DRS` open, `PIT`, `FIN` at the flag, `OUT` when retired, `+1 LAP` for lapped cars.

Click a row to open or close that driver's card.

<br clear="right">

### Driver cards

<img src="assets/driver_cards.png" alt="Driver cards" width="340" align="right">

Up to three drivers followed at once, the podium of the start by default. Each card shows speed, gear, DRS, lap, tyre compound and age, the gap to the car ahead and to the car behind, and two segmented bars for **throttle** (green) and **brake** (red), straight from the car telemetry.

<br clear="right">

### Race header and weather

<img src="assets/header_weather.png" alt="Header and weather" width="340" align="right">

Current lap over race distance, race clock, playback speed and a status band (`TRACK CLEAR`, `SAFETY CAR`, `VIRTUAL SC`, `RED FLAG`, `CHEQUERED`).

Below it, the weather: track and air temperature, humidity, wind speed with an arrow pointing where the wind blows, and dry or wet. Track temperature matters more than it looks, keep an eye on it.

<br clear="right">

### Strategy panel

![Strategy panel](assets/strategy_panel.png)

One band per followed driver, updated at the end of each of their laps. It answers "when should this driver stop, on what, and where can they finish?". Follow a single driver and the band grows, with a third plan and the expected finish. Press `S` to hide the panel and give its place to the track.

- **Next stop:** the advised lap, orange once the pit window is open, red when it says `PIT NOW`, green for `NO STOP`. The window holds the laps that cost less than 1 s more, it is the green line under the bar.
- **Plans:** each bar goes from now to the flag, one block per set of tyres, with the lap they go on.
- **Time lost** against the best plan: green under 1 s (`EQUAL`), orange under 5 s, red above.
- **Best in:** how often the plan wins in 2,000 simulated races.
- **Bad day:** what it loses in the worst 10 % of them. A risky plan can win more often and still rank lower, because I rank by the middle result.
- **Win, podium, points:** finish chances, green from 50 %, orange from 15 %, red below. Press `G` to see them for the whole field in the leaderboard.

It only uses the laps already driven, never what happens next. It starts after lap 5, in dry races only, not in sprints. When a safety car comes out, the plans count on a cheaper stop during that lap, the moment teams decide: the field bunches up, so I count a stop at half its usual price, a value chosen on the development races. An orange message tells what is left out: the safety car in the finish chances, virtual safety cars and red flags everywhere, and Monaco and Qatar were not part of the tests.

### Timeline

![Timeline](assets/timeline.png)

The whole race on one bar. Coloured blocks are safety car, virtual safety car and red flag periods, the thin yellow strip above marks sector yellow flags, ticks are the leader's laps. Click or drag anywhere to jump in the race.

### Controls

<img src="assets/controls.png" alt="Controls" width="340">

| Key | Action |
|---|---|
| `SPACE` | Play / pause |
| `←` `→` | Seek 10 s (hold `SHIFT` for 60 s) |
| `↑` `↓` | Playback speed, x0.5 to x64 |
| `R` | Restart |
| `G` | Leaderboard: interval, gap to leader, finish chances |
| `S` | Show or hide the strategy panel |
| Click | Leaderboard row: driver card. Timeline: seek |
| `ESC` | Quit |

The same actions are on the playback bar under the track map: restart, seek back, play or pause, seek forward, and speed down or up.

---

## What the replay does not tell you

Watch Jeddah 2024 again and stop on lap 7. The safety car comes out, half the field dives into the pits for hards, the other half stays out on mediums. Twenty laps later the order has reshuffled.

The replay shows *what* happened, frame by frame. It does not say *why*: how fast those mediums were falling apart, what the stop really cost, what staying out two more laps would have changed.

Those are exactly the questions that started this project. With every frame of every race on one clock, I could finally go after the answers.

---

## A strategy, predicted

![Hungary 2024 paused on lap 16, Hamilton followed](assets/case_lap15.png)

**Hungarian Grand Prix 2024, lap 16 of 70.** Lewis Hamilton is fourth, on mediums that have done 15 laps. Verstappen is one second ahead, Leclerc two seconds behind. On the pit wall, someone has to answer: do we stop now, do we wait, and for which tyres?

I will follow this one decision to the flag, and show what I had to build to answer it.

### 1. Finding the laps that tell the truth

To know how a tyre wears, I need laps where only the tyre changes. They are rare. A lap behind another car, under a safety car or out of the pits says nothing about the rubber.

I started from 91,524 laps in 82 dry races since 2023, and put the last 10 races in a drawer for later. In the 72 others, **only 41 % of the laps are usable**. Traffic alone removes 47 % of them.

There is also a trap: a car burns its fuel and gets lighter, so it gets faster while its tyres get slower. I remove the fuel effect first (0.03 s per kg), then the wear shows up.

![How a tyre loses time](assets/tyre_wear.png)

After 15 laps a soft has lost about 0.7 s per lap, a medium 0.6 s and a hard 0.45 s. The end of each curve flatters the tyre: teams change the bad ones early, so only the good ones get old.

### 2. The model I wanted, and the one I kept

I am a machine learning student, so of course I wanted XGBoost to win. To stay honest I wrote the rule **before** looking at any score: it replaces the simple model only if it makes 5 % less error and wins 70 % of the races. Every race is predicted by a model that never saw it.

![Error of each model on the next 10 laps](assets/wear_models.png)

- **One line per stint** is worse than assuming no wear at all. Five noisy laps are not enough to draw a slope.
- **One line per compound**, shared by all races, is already solid.
- **Adding the circuit** is what helped. My first model lost again and again in Baku, Jeddah and Monaco, where tyres barely wear.
- **XGBoost** only ties. I dropped it.

So the tyre model is a straight line per compound, corrected by circuit. It is easy to explain, and fast enough to be played thousands of times.

### 3. Playing the end of the race 2,000 times

A tyre model is not a strategy yet. Nobody knows if a safety car will come out, if a stop will be slow, or how hard the track will be on tyres that day. So I do not predict *one* race. I play the end of it 2,000 times, with a different draw each time. That is the Monte Carlo method.

| What I know, learned on past races | What I draw at random |
|---|---|
| Wear per compound and circuit | How far today's wear is from it |
| Time lost in the pits, 17 to 28 s depending on the circuit | A slow or a fast stop |
| How often a safety car comes out here | If and when it comes out today |

For Hamilton this gives 1,382 possible plans, with 0 to 2 more stops. Three choices matter here:

- **Every plan faces the same 2,000 futures.** I compare strategies, not their luck.
- **Plans can react.** If a safety car comes out shortly before a planned stop, the car pits right away, like a real team.
- **I rank by the middle result, not by the number of wins.** The next chart shows why.

![Two softs against two hards in 2,000 futures](assets/futures.png)

Two sets of softs beat two sets of hards almost one time out of two. But in the worst 10 % of the futures they lose 24 s or more. That is a bet, not a plan, so the panel shows this risk as **Bad day**.

### 4. The bug that taught me the most

My first simulator was in love with softs. It advised them for **45 % of the next stops, when teams use them for 10 %**.

The code was right, my question was wrong. I had compared the compounds with the whole race in hand. During a race, you only know the laps already driven. So I measured again from that point of view: *given the pace I read now, what did the next set of tyres really give?*

That brought softs down to 29 %. Then I stopped advising compounds that teams hardly ever use at a circuit, and they fell to 13 %. This second part copies the teams, so it is a guard rail and not a proof that my model is right.

### 5. From one car to twenty

<img src="assets/case_chances.png" alt="Finish chances of the whole field" width="300" align="right">

A fast strategy is not a finishing position. Come out of the pits behind a slower car and the perfect plan is worth nothing.

So I also simulate the whole field, lap by lap, 1,000 times. Every car has its pace, its tyres and its own plan. Passing depends on the circuit, the safety car closes the gaps, some cars retire. Then I count who finishes where, and that gives the chances of a win, a podium and points.

One rule was not negotiable: **nothing from the future**. The simulator never knows what the rivals really did next, it has to guess their plans too.

For Hamilton at this moment: 12 % for the win, 50 % for the podium.

My favourite line is Stroll. He has just come out of the pits in sixteenth place, and looks lost. The simulator sees a fast car whose stop is already paid, and gives him 84 % for the points. He finishes tenth.

<br clear="right">

### 6. Back to Budapest

**The first stop.** The advice is mediums, then hards, then hards again, with a stop on lap 24. Mercedes stops on lap 16.

![What each stop lap costs](assets/stop_lap.png)

Same tyres, same number of stops, but 8 laps earlier. My model counts 3 s lost. It looks at Hamilton alone and does not see Leclerc two seconds behind, ready to stop first and jump him. My guess is that Mercedes did.

**After the stop.** Hamilton is on hards. The simulator now wants one more stop between lap 40 and lap 48. Mercedes will stop on lap 40.

![Advice after lap 17](assets/case_lap17.png)

**Lap 39, the doubt.** He is third, but Verstappen and Leclerc are within two seconds, on fresher tyres. The simulator does not believe in him any more: 7 % for the podium, sixth place expected.

![Advice after lap 39](assets/case_lap39.png)

**Lap 60.** The leaders have made their last stop, and he is still third. No more stop, and the podium chance is back to 59 %. Three laps later he and Verstappen collide at turn 1, and Verstappen drops to fifth.

![Advice after lap 60](assets/case_lap60.png)

<img src="assets/case_finish.png" alt="Top of the classification at the flag" width="340" align="right">

**The flag.** Hamilton finishes third.

So the simulator found the right tyres, the right number of stops and the second pit window. It was late on the first stop, and very pessimistic on lap 39. Was that bad luck, or a bad model? One race cannot say: a 7 % chance does happen 7 times out of 100. And the application learned from past races that include this one. I needed a real exam.

<br clear="right">

### 7. The exam, opened once

Remember the 10 races in the drawer, from Zandvoort to Abu Dhabi 2026. I wrote the pass marks first, froze the model, then opened them **one single time**.

| Question | Pass mark | 72 development races | 10 exam races | |
|---|---|---|---|---|
| Is the real race time inside my 80 % range? | 70 to 90 % | 83 % | **79 %** | passed |
| Between two teammates, who gains time? | 60 % right | 73 % | **65 %** | passed, but only 40 duels |
| Win chances, against "nothing changes any more" | better | better | **better** | passed |
| Podium chances, same opponent | better | better | **better** | passed |
| Points chances, same opponent | better | better | **cannot tell** | not proven |

And can a percentage be trusted? On the development races, when I announce 50 %, it happens 49 % of the time.

![Chances announced against what happened](assets/trust.png)

I did not tune anything on these 10 races, and I will not open them again. Two rules came later, checked on the development races only: staying out is always allowed in the last 15 laps, and a stop is cheaper on the lap a safety car comes out.

### 8. Bringing it to the screen

```mermaid
flowchart LR
    A[OpenF1 laps] --> B[Notebooks<br/>learn and test]
    B --> C[strategy_model.json<br/>21 kB]
    C --> D[core<br/>simulator]
    E[Laps driven<br/>so far] --> D
    D --> F[Strategy panel<br/>and chances]
```

- **The application never learns.** The notebooks do, and write what they learned in one small file. What runs on screen is what I tested, plus the two rules above.
- **The simulator lives in `core`**, with no link to the window. It can be tested alone, or used without the replay.
- **It runs in a separate process.** The replay stays smooth while the futures are being played.

```python
from pit_wall.core.strategy import driver_strategies, field_forecast

driver_strategies(session_key, "Hungaroring", lap=15, driver_number=44)  # best pit plans, favourite first
field_forecast(session_key, "Hungaroring", lap=15)                       # win, podium and points chances
```

How to read the result is explained in the [strategy panel](#strategy-panel). The full work, with every number, is in the three [notebooks](notebooks).

### 9. What it still gets wrong

- **It stops too late.** Teams stop about 4 laps earlier than my advice, probably to defend against the car behind, like in Budapest.
- **Safety cars are hard.** When one comes out after the pause, only 55 % of the real race times fall inside my 80 % range.
- **It hardly ever advises mediums:** 9 % of the stops, teams are at 24 %.
- **Counting the stops left is almost as good** as my full simulator to judge two teammates, 72 % against 73 %. What the tyres add there is very small.

So, what is the real weight of tyre choice in winning a Grand Prix? My answer today: **the number of stops weighs the most**. Knowing only the pace of two teammates, I name the right one 55 % of the time. Add the stops they have left, and it is 72 %. The exact compound weighs less than I thought: in Budapest, my two best plans for Hamilton end half a second apart after 55 laps.

---

## Getting started

Requires **Python 3.13** (Arcade dependencies have no 3.14 wheels yet).

```
py -3.13 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m pit_wall.replay_app
```

The first time you open a race, its telemetry is downloaded from OpenF1 (around 1 to 2 minutes, the API serves about one request per second). After that the race lives in the local cache and opens in a few seconds.

Tests:

```
python -m pytest
```

---

## Under the hood

### From raw timing to frames

The heart of the project is `pit_wall/core`, pure analysis with no UI import. It turns OpenF1 endpoints into normalized pandas DataFrames, then puts every layer of a race on one shared clock: one frame every 0.25 s.

```python
from pit_wall.core.replay import build_replay

replay = build_replay(session_key=9480)  # 2024 Saudi Arabian GP, Race
replay["cars"].columns
# frame, date, driver_number, x, y, speed, throttle, brake, n_gear, drs, lap,
# position, gap_to_leader, interval, laps_down, compound, tyre_age, status
```

`build_replay` returns plain DataFrames: `drivers`, `cars`, `leader_laps`, `track_status`, `sector_flags`, `outline`, `weather`. The Arcade window only indexes them by frame, it never computes race logic, so the same output can feed any other front end.

Positions are interpolated between GPS samples, while discrete channels (gear, DRS) take the nearest sample, so a car never shows gear 5.5:

```python
frames["x"] = np.interp(t_grid, t_tel, tel["x"])
frames["y"] = np.interp(t_grid, t_tel, tel["y"])
frames = pd.merge_asof(frames, tel[["date", *CAR_CHANNELS]], on="date", direction="nearest")
```

Race control messages become a track status with a single vectorized `np.select`. The virtual safety car is tested first, since its message also contains "SAFETY CAR DEPLOYED":

```python
status = np.select(
    [
        msg.str.contains("VIRTUAL SAFETY CAR DEPLOYED"),
        msg.str.contains("SAFETY CAR DEPLOYED"),
        msg.str.contains("VIRTUAL SAFETY CAR ENDING"),
        flag.eq("RED"),
        flag.eq("CHEQUERED"),
        track_wide & flag.isin(["YELLOW", "DOUBLE YELLOW"]),
        track_wide & flag.isin(["GREEN", "CLEAR"]),
    ],
    ["VSC", "SC", "GREEN", "RED", "CHEQUERED", "YELLOW", "GREEN"],
    default="",
)
```

### The window

`pit_wall/replay_app` reshapes the frames once into `(frame, driver)` numpy arrays, so drawing a frame is plain indexing. Text goes through a pool of reusable `arcade.Text` objects drawn in one batch, which keeps the window smooth with hundreds of labels.

The look is a nod to the PS2 era: bevelled navy panels, pixel font titles, light CRT scanlines. The terminal banner uses half block characters (`▀`): each cell carries two pixels in true colour, which is how a pixel art car and a waving flag fit in a terminal.

### Lap comparison engine

`pit_wall/core/telemetry.py` compares the fastest laps of two drivers: speed, throttle, brake and gear over distance, cumulative delta time anchored on the official sector lines, and the fastest driver per mini sector.

---

## Project structure

```
f1_ml_project/
  pit_wall/
    core/                 # pure analysis, no UI imports, returns DataFrames or dicts
      ingestion.py        # OpenF1 REST loading, local HTTP cache, normalized DataFrames
      telemetry.py        # fastest lap comparison, delta time, mini sectors
      replay.py           # race replay frames: cars, track status, sector flags, outline, weather
      race_state.py       # what is known about every car when the race is paused, nothing from later laps
      strategy.py         # Monte Carlo simulator: pit plans for one car, finishing chances for the field
      strategy_model.json # what the simulator learned, written by notebook 03
    replay_app/           # Arcade race replay, draws core outputs only
      __main__.py         # entry point: banner, menu, loading, window
      banner.py           # terminal banner (pixel art car, waving flag)
      menu.py             # season / Grand Prix / session menu with back and exit
      advisor.py          # strategies and finish chances computed in another process
      strategy_panel.py   # one band per followed driver: next stop, plans, finish chances
      motion.py           # small animations
      app_icon.py         # window and taskbar icon
      scene.py            # frames reshaped to (frame, driver) arrays
      window.py           # layout, playback clock, keyboard and mouse
      widgets.py          # track map, leaderboard, cards, weather, timeline, controls
      theme.py, icons.py  # palette, fonts, panels, vector icons
  notebooks/              # lap dataset, tyre degradation, Monte Carlo: models are built and tested here
  tests/                  # pytest on synthetic data, no network
  assets/                 # README screenshots
  cache/                  # HTTP cache (git ignored)
```

---

## Data notes

All data comes from the [OpenF1 API](https://openf1.org): free, no account, 2023 onwards, non commercial use. FastF1 is not used: since October 2026, F1 live timing requires an F1TV account even for past sessions.

Open data is great, and also a bit messy. A few things the core handles so the replay stays honest:

- **Cool down lap.** OpenF1 lists the lap after the chequered flag. It is dropped, otherwise the counter reads 59/58 and nobody finishes.
- **Misdated laps.** In Australia 2023, Leclerc's only lap is dated at the end of the race although he crashed on lap 1. A car is considered stopped at its last movement at the latest.
- **Missing pit data.** Some races have no pit records at all. Everything still builds, the `PIT` badge just never shows.
- **Timing jitter.** Lap starts and start plus duration can disagree by a few tenths, the core allows one second of tolerance.

---

## What comes next

- **Driver cards:** remaining tyre life, a top view tyre HUD (four tyres from green to red, modelled since OpenF1 has no wear data)
- **Track map:** ghost car, undercut threat
- **Timeline:** pit windows, safety car risk
- **Strategy:** a stop advice that sees the rivals, and a new exam on the first races of 2027

---

<p align="center"><b>Made with passion by Sensey</b></p>
