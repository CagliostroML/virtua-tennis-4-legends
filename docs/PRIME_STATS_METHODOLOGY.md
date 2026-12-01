# Scientific Prime Stats & PlayStyle Methodology (All 84 Players)

Every single playable character (`IDs 0..83` — including all 26 original SEGA pros calibrated to their true Career Prime instead of 2011 snapshots, plus all 58 Legends & Next-Gen additions) is calibrated reproducibly by [`tools/calibrate_prime_stats.py`](../tools/calibrate_prime_stats.py).

## 1. Empirical Data Model & Sources
For each player we define an explicit **Prime career window** (`prime_window`) and 13 empirical performance variables grounded in official ATP/WTA Tour serve radars, Match Charting Project / Tennis Abstract return & net metrics, and Ultimate Tennis Statistics Peak Elo:

| Variable | Physical Meaning | VT4 Engine Targets |
| :--- | :--- | :--- |
| `peak_elo` | Career Peak Elo rating (shot tolerance & clutch) | `StrokeControlF/B`, `ServeControl`, `VolleyControl`, `TurnSpeed`, `GaugeCoef` |
| `serve_max_kmh` | Official Peak 1st Serve Velocity (km/h) | `ServeMax` (real km/h display & radar), `ServeSpeed`, `MaxServeBonus` |
| `ace_pct` | Prime Ace Percentage | `ServeSpeed`, `MaxServeBonus` |
| `first_srv_won` | Prime 1st-Serve Points Won % | `ServeSpeed`, `ServeControl` |
| `ret_pts_won` | Prime Return Points Won % | `StrokeControlF/B`, `AccelerationX`, `MaxSpeedX` |
| `fh_power` / `bh_power` | Forehand & Backhand lethality/pace (0–100) | `StrokePowerF/B`, `VolleyPowerF/B` |
| `topspin_fh` / `topspin_bh` | RPM / net clearance spin index (0–100) | `StrokeHeightF/B`, `GaugeCoef` |
| `slice_idx` + `slice_style` | Slice bite (`bite`, `skid`, or `neutral`) | `SlicePowerF/B` |
| `net_volley` | Net approach frequency × volley finish (0–100) | `VolleyPowerF/B`, `VolleyControlF/B`, `AccelerationZ`, `MaxSpeedZ` |
| `dropshot_touch` | Dropshot disguise & frequency (0–100) | `DropPower`, `DropRange` |
| `speed_defense` | Lateral court speed, agility & stamina (0–100) | `AccelerationX/Z`, `MaxSpeedX/Z`, `TurnSpeed`, `GaugeCoef` |

## 2. Mathematical Transformation
1. Within each tour cohort ($\text{ATP } n=49$, $\text{WTA } n=31$), sample mean $\mu_k$ and population standard deviation $\sigma_k$ are computed.
2. Raw stats are standardized to Z-scores $z = (x - \mu_k)/\sigma_k$ (with a controlled $15\%–25\%$ global tour-mix term on serve speed and wing power so cross-gender exhibitions stay competitive while respecting real radar velocities).
3. Bounded projection via $u = \tanh(z / 1.75) \in (-1, +1)$ maps each axis smoothly onto SEGA's exact safe `PlayStyle::LoadInner` (`0x00541ec0`) delta limits extracted from `fwDataDB_Player.txt`:
$$y = \frac{y_{\min}+y_{\max}}{2} + \frac{y_{\max}-y_{\min}}{2} \cdot u$$

### Tour Cohort Baselines ($\mu \pm \sigma$)
| Metric | ATP ($n=49$) | WTA ($n=31$) |
| :--- | :---: | :---: |
| `peak_elo` | 2223.5 ± 105.8 | 2231.6 ± 119.1 |
| `serve_max_kmh` | 217.6 ± 11.7 | 194.4 ± 8.2 |
| `ace_pct` | 9.4 ± 4.4 | 5.8 ± 2.6 |
| `first_srv_won` | 75.2 ± 3.5 | 70.9 ± 3.2 |
| `ret_pts_won` | 40.6 ± 3.4 | 46.4 ± 2.3 |
| `fh_power` | 88.1 ± 7.2 | 87.0 ± 6.6 |
| `bh_power` | 84.6 ± 7.5 | 86.0 ± 6.8 |
| `topspin_fh` | 77.8 ± 12.4 | 71.6 ± 10.1 |
| `topspin_bh` | 71.9 ± 10.8 | 66.1 ± 7.3 |
| `slice_idx` | 70.4 ± 9.7 | 66.2 ± 13.5 |
| `net_volley` | 75.4 ± 9.7 | 72.4 ± 10.2 |
| `dropshot_touch` | 74.0 ± 12.1 | 71.4 ± 10.7 |
| `speed_defense` | 86.8 ± 7.7 | 86.8 ± 6.9 |

## 3. Complete 84-Player Roster Matrix
| ID | Code | Player | Tour | Prime | VT4 PlayStyle | Max Srv | FHPow | BHPow | SpinF | NetPow | AccX |
| ---: | :---: | :--- | :---: | :---: | :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | `FED` | Roger Federer | ATP | 2004-2007 | `All Round` (2) | 220 km/h | +9.2 | -2.4 | +1.23 | +5.5 | +0.0337 |
| 1 | `NAD` | Rafael Nadal | ATP | 2008-2013 | `Heavy Spin` (19) | 217 km/h | +9.2 | +0.7 | +2.40 | +3.0 | +0.0657 |
| 2 | `DJV` | Novak Djokovic | ATP | 2011-2016 | `Great Return` (9) | 218 km/h | +4.3 | +7.0 | +0.67 | -0.6 | +0.0640 |
| 3 | `MRY` | Andy Murray | ATP | 2012-2016 | `Counter` (17) | 217 km/h | -3.0 | +5.3 | -0.23 | -0.6 | +0.0558 |
| 4 | `DEL` | Juan Martin Del Potro | ATP | 2009-2013 | `Atomic Forehand` (21) | 234 km/h | +11.5 | +0.1 | -0.12 | -4.5 | -0.0411 |
| 5 | `ROD` | Andy Roddick | ATP | 2003-2009 | `Rocket Serve` (5) | 249 km/h | +2.5 | -6.8 | +0.33 | -2.7 | -0.0366 |
| 6 | `MON` | Gael Monfils | ATP | 2010-2016 | `Trick Play` (15) | 222 km/h | +1.6 | -2.4 | +0.21 | -2.9 | +0.0472 |
| 7 | `GON` | Fernando Gonzalez | ATP | 2006-2009 | `Strong Forehand` (7) | 222 km/h | +11.1 | -7.1 | +0.56 | -4.6 | -0.0359 |
| 8 | `KOH` | Philipp Kohlschreiber | ATP | 2012-2014 | `Ground Stroke` (16) | 212 km/h | -5.0 | -1.2 | +0.10 | -4.6 | -0.0258 |
| 9 | `SEP` | Andreas Seppi | ATP | 2012-2015 | `Various Shots` (12) | 210 km/h | -5.4 | -4.5 | -0.34 | -5.8 | -0.0317 |
| 10 | `HAS` | Tommy Haas | ATP | 2002-2009 | `Tactical` (11) | 216 km/h | -1.6 | +0.1 | +0.10 | +1.6 | -0.0107 |
| 11 | `BEC` | Boris Becker | ATP | 1989-1991 | `Serve & Volley` (4) | 226 km/h | +4.3 | -2.4 | -0.54 | +6.9 | -0.0193 |
| 12 | `RAF` | Patrick Rafter | ATP | 1997-2001 | `Aggressive Volley` (1) | 218 km/h | -5.8 | -5.2 | -0.12 | +6.0 | +0.0146 |
| 13 | `COU` | Jim Courier | ATP | 1991-1993 | `Hard Hit` (6) | 210 km/h | +7.0 | -1.2 | +0.56 | -3.8 | -0.0019 |
| 14 | `EDB` | Stefan Edberg | ATP | 1990-1992 | `Serve & Volley` (4) | 206 km/h | -7.1 | -4.5 | -0.81 | +6.1 | +0.0193 |
| 15 | `KIN` | King | BOSS | VT4 Boss | `Strong Backhand` (8) | 218 km/h | -1.6 | +4.8 | -0.12 | +0.6 | -0.0084 |
| 16 | `DUK` | Duke | BOSS | VT4 Boss | `Various Shots` (12) | 216 km/h | +5.2 | -3.5 | -0.34 | +3.4 | +0.0006 |
| 17 | `SHA` | Maria Sharapova | WTA | 2006-2014 | `Hard Hit` (6) | 198 km/h | +6.2 | +3.9 | -0.55 | -5.8 | -0.0229 |
| 18 | `WIL` | Venus Williams | WTA | 2000-2008 | `Big Serve` (3) | 209 km/h | +6.2 | +0.6 | -0.77 | +1.1 | +0.0043 |
| 19 | `KUZ` | Svetlana Kuznetsova | WTA | 2006-2009 | `Wide Rally` (13) | 191 km/h | +2.4 | -2.1 | +1.93 | -3.1 | +0.0052 |
| 20 | `IVA` | Ana Ivanovic | WTA | 2007-2008 | `Strong Forehand` (7) | 192 km/h | +9.6 | -5.9 | +0.75 | -4.3 | -0.0297 |
| 21 | `CHA` | Anna Chakvetadze | WTA | 2007 | `Various Shots` (12) | 180 km/h | -5.0 | -3.4 | -0.06 | -4.8 | -0.0143 |
| 22 | `WOZ` | Caroline Wozniacki | WTA | 2010-2018 | `Counter` (17) | 187 km/h | -5.8 | -0.8 | +0.75 | -4.1 | +0.0491 |
| 23 | `ROB` | Laura Robson | WTA | 2012-2013 | `Tactical` (11) | 193 km/h | -1.3 | -5.9 | +0.20 | -4.3 | -0.0426 |
| 24 | `VTM` | Theron Tenniel | BOSS | VT4 Cust | `Atomic Forehand` (21) | 208 km/h | +3.4 | -7.1 | +0.10 | -3.5 | -0.0193 |
| 25 | `VTF` | Vickie Virnie | BOSS | VT4 Cust | `Fantastic Backhand` (22) | 186 km/h | -7.4 | +2.0 | +0.20 | -3.5 | -0.0181 |
| 26 | `ALC` | Carlos Alcaraz | ATP | 2022-2025 | `All Round` (2) | 224 km/h | +10.5 | +2.0 | +1.89 | +5.2 | +0.0612 |
| 27 | `SIN` | Jannik Sinner | ATP | 2024-2025 | `Hard Hit` (6) | 228 km/h | +10.5 | +6.8 | +1.44 | +0.2 | +0.0449 |
| 28 | `SAM` | Pete Sampras | ATP | 1993-1997 | `Serve & Volley` (4) | 232 km/h | +8.5 | -4.5 | -0.34 | +7.9 | +0.0052 |
| 29 | `AGA` | Andre Agassi | ATP | 1995-2003 | `Great Return` (9) | 212 km/h | +7.0 | +6.1 | -1.30 | -3.8 | +0.0225 |
| 30 | `BOR` | Bjorn Borg | ATP | 1978-1980 | `Solid Defence` (18) | 206 km/h | +3.4 | +1.4 | +2.11 | +0.3 | +0.0674 |
| 31 | `MCE` | John McEnroe | ATP | 1981-1984 | `Aggressive Volley` (1) | 208 km/h | -5.0 | -3.5 | -1.79 | +6.4 | +0.0073 |
| 32 | `GRA` | Steffi Graf | WTA | 1988-1996 | `Attacking Forehand` (10) | 198 km/h | +11.4 | -6.5 | +0.20 | +4.5 | +0.0631 |
| 33 | `SER` | Serena Williams | WTA | 2012-2015 | `Big Serve` (3) | 207 km/h | +10.8 | +5.5 | +0.48 | +0.8 | -0.0054 |
| 34 | `SWI` | Iga Swiatek | WTA | 2022-2024 | `Heavy Spin` (19) | 196 km/h | +8.8 | +2.7 | +2.66 | -1.4 | +0.0542 |
| 35 | `SAB` | Aryna Sabalenka | WTA | 2023-2025 | `Hard Hit` (6) | 206 km/h | +11.4 | +5.5 | -0.06 | -1.0 | -0.0199 |
| 36 | `KUE` | Gustavo Kuerten | ATP | 2000-2001 | `Heavy Spin` (19) | 218 km/h | +7.0 | +5.3 | +2.17 | -1.2 | +0.0086 |
| 37 | `NAV` | Martina Navratilova | WTA | 1982-1986 | `Serve & Volley` (4) | 194 km/h | -2.8 | -4.4 | -1.28 | +6.9 | +0.0344 |
| 38 | `WAW` | Stan Wawrinka | ATP | 2014-2016 | `Fantastic Backhand` (22) | 224 km/h | +7.0 | +7.3 | +1.44 | -2.1 | -0.0254 |
| 39 | `MED` | Daniil Medvedev | ATP | 2020-2023 | `Counter` (17) | 225 km/h | -1.6 | +3.8 | -1.74 | -3.3 | +0.0483 |
| 40 | `ZVE` | Alexander Zverev | ATP | 2021-2024 | `Big Serve` (3) | 232 km/h | +1.6 | +5.7 | +0.33 | -0.9 | +0.0079 |
| 41 | `TSI` | Stefanos Tsitsipas | ATP | 2021-2023 | `Attacking Forehand` (10) | 222 km/h | +7.8 | -4.5 | +1.80 | +3.7 | -0.0040 |
| 42 | `THI` | Dominic Thiem | ATP | 2018-2020 | `Heavy Spin` (19) | 224 km/h | +9.2 | +5.7 | +2.11 | -2.7 | +0.0176 |
| 43 | `KYR` | Nick Kyrgios | ATP | 2016-2022 | `Trick Play` (15) | 234 km/h | +6.1 | -1.2 | -0.72 | +2.6 | -0.0363 |
| 44 | `HEW` | Lleyton Hewitt | ATP | 2001-2004 | `Counter` (17) | 210 km/h | -4.1 | +0.1 | -0.34 | +0.3 | +0.0596 |
| 45 | `SAF` | Marat Safin | ATP | 2000-2005 | `Hard Hit` (6) | 229 km/h | +8.5 | +6.1 | +0.10 | -1.0 | -0.0290 |
| 46 | `TSO` | Jo-Wilfried Tsonga | ATP | 2008-2013 | `Attacking Forehand` (10) | 233 km/h | +8.5 | -2.4 | +0.33 | +2.9 | -0.0141 |
| 47 | `FRR` | Juan Carlos Ferrero | ATP | 2001-2003 | `Wide Rally` (13) | 210 km/h | +5.2 | -1.2 | +1.63 | -3.2 | +0.0406 |
| 48 | `MOY` | Carlos Moya | ATP | 1998-2004 | `Strong Forehand` (7) | 218 km/h | +9.9 | -5.2 | +1.97 | -3.4 | -0.0036 |
| 49 | `FER` | David Ferrer | ATP | 2012-2013 | `Solid Defence` (18) | 204 km/h | -0.9 | +0.1 | +1.01 | -4.0 | +0.0637 |
| 50 | `NAL` | David Nalbandian | ATP | 2005-2007 | `Strong Backhand` (8) | 211 km/h | +3.4 | +6.5 | +0.10 | -0.7 | +0.0094 |
| 51 | `LEN` | Ivan Lendl | ATP | 1985-1989 | `Attacking Forehand` (10) | 216 km/h | +9.9 | +1.4 | +1.44 | -0.8 | +0.0277 |
| 52 | `CON` | Jimmy Connors | ATP | 1974-1982 | `Great Return` (9) | 198 km/h | +1.6 | +5.3 | -1.79 | +3.7 | +0.0490 |
| 53 | `VIL` | Guillermo Vilas | ATP | 1977 | `Heavy Spin` (19) | 198 km/h | +3.4 | +1.4 | +2.11 | -2.6 | +0.0531 |
| 54 | `IVN` | Goran Ivanisevic | ATP | 1992-2001 | `Rocket Serve` (5) | 236 km/h | +0.8 | -3.5 | -0.72 | +4.3 | -0.0424 |
| 55 | `EVE` | Chris Evert | WTA | 1975-1985 | `Ground Stroke` (16) | 182 km/h | +0.5 | +0.6 | -1.28 | -1.5 | +0.0330 |
| 56 | `SEL` | Monica Seles | WTA | 1991-1993 | `Wide Rally` (13) | 190 km/h | +9.6 | +6.3 | -1.28 | -4.9 | +0.0010 |
| 57 | `HEN` | Justine Henin | WTA | 2003-2007 | `Fantastic Backhand` (22) | 196 km/h | +5.3 | +6.0 | +1.28 | +5.4 | +0.0509 |
| 58 | `MUG` | Garbine Muguruza | WTA | 2015-2021 | `Hard Hit` (6) | 198 km/h | +8.0 | +3.3 | -0.06 | -0.6 | -0.0297 |
| 59 | `SHE` | Ben Shelton | ATP | 2023-2025 | `Rocket Serve` (5) | 240 km/h | +7.0 | -2.4 | +1.01 | +1.7 | -0.0005 |
| 60 | `RUB` | Andrey Rublev | ATP | 2020-2024 | `Strong Forehand` (7) | 220 km/h | +9.9 | -1.2 | +0.33 | -4.7 | +0.0025 |
| 61 | `RUU` | Casper Ruud | ATP | 2022-2024 | `Heavy Spin` (19) | 218 km/h | +7.8 | -4.5 | +2.29 | -2.9 | +0.0255 |
| 62 | `FRI` | Taylor Fritz | ATP | 2022-2025 | `Big Serve` (3) | 232 km/h | +5.2 | +2.6 | -0.12 | -3.2 | -0.0281 |
| 63 | `GAU` | Coco Gauff | WTA | 2023-2025 | `Fast Run` (20) | 205 km/h | -2.8 | +4.5 | +1.93 | +1.8 | +0.0537 |
| 64 | `RYB` | Elena Rybakina | WTA | 2022-2024 | `Rocket Serve` (5) | 208 km/h | +8.8 | +4.5 | -1.13 | +0.5 | -0.0377 |
| 65 | `BAD` | Paula Badosa | WTA | 2021-2024 | `Attacking Forehand` (10) | 196 km/h | +4.3 | +0.6 | +1.02 | -2.8 | -0.0073 |
| 66 | `HAL` | Simona Halep | WTA | 2017-2019 | `Counter` (17) | 186 km/h | -1.3 | +2.7 | +1.02 | -2.7 | +0.0597 |
| 67 | `COR` | Guillermo Coria | ATP | 2003-2004 | `Fast Run` (20) | 194 km/h | -1.6 | -1.2 | +1.44 | -0.4 | +0.0654 |
| 68 | `GAS` | Richard Gasquet | ATP | 2007-2015 | `Fantastic Backhand` (22) | 212 km/h | -5.0 | +6.1 | +0.79 | +0.2 | -0.0018 |
| 69 | `NIS` | Kei Nishikori | ATP | 2014-2016 | `Great Return` (9) | 206 km/h | -0.1 | +4.8 | +0.10 | -0.2 | +0.0378 |
| 70 | `SOD` | Robin Soderling | ATP | 2009-2011 | `Atomic Forehand` (21) | 230 km/h | +11.1 | +3.8 | +0.10 | -4.0 | -0.0403 |
| 71 | `BER` | Tomas Berdych | ATP | 2010-2015 | `Hard Hit` (6) | 228 km/h | +8.5 | +2.6 | -0.54 | -1.9 | -0.0323 |
| 72 | `CHN` | Michael Chang | ATP | 1989-1996 | `Fast Run` (20) | 198 km/h | -5.0 | -3.5 | +0.56 | -3.7 | +0.0621 |
| 73 | `RIO` | Marcelo Rios | ATP | 1998-1999 | `Various Shots` (12) | 206 km/h | +3.4 | +3.8 | +0.10 | +3.1 | +0.0330 |
| 74 | `MUS` | Thomas Muster | ATP | 1995-1996 | `Heavy Spin` (19) | 206 km/h | +7.0 | -1.2 | +2.17 | -3.8 | +0.0490 |
| 75 | `BRU` | Sergi Bruguera | ATP | 1993-1994 | `Heavy Spin` (19) | 208 km/h | +5.2 | -1.2 | +2.24 | -4.7 | +0.0305 |
| 76 | `CRT` | Alex Corretja | ATP | 1998-2001 | `Tactical` (11) | 210 km/h | -0.1 | +0.1 | +1.63 | -2.1 | +0.0300 |
| 77 | `WLD` | Mats Wilander | ATP | 1985-1988 | `Tactical` (11) | 202 km/h | -1.6 | +0.1 | +1.23 | +0.6 | +0.0439 |
| 78 | `LAV` | Rod Laver | ATP | 1968-1969 | `All Round` (2) | 210 km/h | +7.0 | +2.6 | +0.56 | +7.4 | +0.0466 |
| 79 | `ASV` | Arantxa Sanchez | WTA | 1993-1995 | `Solid Defence` (18) | 182 km/h | -4.0 | -0.8 | +1.52 | +1.6 | +0.0672 |
| 80 | `CMT` | Conchita Martinez | WTA | 1994-1995 | `Skid Slice` (14) | 188 km/h | +2.4 | -4.4 | +2.26 | +3.3 | +0.0087 |
| 81 | `CLI` | Kim Clijsters | WTA | 2005-2010 | `All Round` (2) | 196 km/h | +7.2 | +3.3 | +0.75 | +3.1 | +0.0454 |
| 82 | `AND` | Mirra Andreeva | WTA | 2024-2025 | `Strong Backhand` (8) | 195 km/h | -1.3 | +3.3 | +1.02 | +0.1 | +0.0260 |
| 83 | `BJK` | Billie Jean King | WTA | 1971-1974 | `Serve & Volley` (4) | 188 km/h | -1.3 | -0.8 | -0.77 | +6.8 | +0.0319 |
