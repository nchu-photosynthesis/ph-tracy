# User guide

pH-Tracy records what the Pico 2 firmware sends every 0.1 s, the electrode voltage and the temperature, and shows it as live graphs. It converts the voltage to pH and does the pH calibration itself. This guide describes the recording window, the calibration window and the viewer. To install the program, see [Installation](installation.md).

**Help → How to use (opens in the browser)** shows this guide as a web page in the default browser.

- **Recording and the window are separate processes.** If the window crashes or freezes, recording goes on. When the window is opened again, it finds the running recording process and resumes drawing, and recording can be stopped from there.
- The recording process runs at a raised priority where the operating system allows it (on Windows: priority "High", with the USB reading thread at the highest thread priority).
- The recording interval can be 0.1 s to 1 min. For intervals longer than 0.1 s, choose **average** (mean of the 0.1 s values) or **decimate** (last value of each interval).
- **pH calibration** in a small window:
  - favourite buffer buttons, buffers of any pH, standard buffer sets loaded in one click, buffer temperature tables, calibration history
  - **temperature calibration**: buffers measured at several temperatures, which also gives the temperature coefficient of the voltage at pH 7 (the isopotential point)
  - **buffer health**: from the calibration history, the deviation and degradation of each buffer (for example CO₂ absorbed by an alkaline buffer), a warning when a buffer reads unusually, and the predicted days until the buffer should be replaced
  - **calibration check**: decides when calibration is needed, and which buffers to measure at which temperatures
- The program shows **pH without temperature compensation, pH with temperature compensation, the electrode voltage and the temperature**. All four are saved in the data file.
- A **viewer** shows saved files on the same screen as recording.
- **Range selection** on the graphs gives min, max, mean, median, standard deviation and more for that range.
- A **traffic light**: red for unstable, yellow for stable, blue for steady. You set a **stable band** (±X) and the **seconds until stable**: the light turns blue when the value has stayed within ±X for that long. After a large change from one steady state to another, the program shows the **value before, the rate of change and the value after**. While the value is changing, it shows a **predicted stable value**.
- **Display reset** buttons (per graph: X axis or Y axis; or everything) undo panning and zooming: while recording, the graphs go back to following the latest data; while stopped, they show the whole recording.
- The path of the file being recorded is shown at the top, with a button that opens its folder.

## Recording

1. Connect the Pico 2 by USB. Close any terminal program (such as Tera Term or `screen`) that has the serial port open; the port cannot be shared.
2. Start pH-Tracy: double-click `start_logger.bat` on Windows, or run `./start_logger.sh` on Linux and macOS (see [Installation](installation.md)).
3. In the top toolbar, choose the **Port** (the Pico 2 is marked "← Pico"; "Auto" also finds it), the **Interval** and the **Mode**, then press **● Start recording**. The port is named `COM6` or similar on Windows, `/dev/ttyACM0` or similar on Linux, and `/dev/cu.usbmodem...` on macOS.
4. Data is saved automatically. The path of the file being recorded is shown in the bar under the toolbars. **📂 Open folder** opens the folder in the file manager (on Windows and macOS with that file selected), and **Copy path** copies the path. **Change folder…** sets the data folder (default: `data` in this folder). Files are named `pH_YYYYMMDD_HHMMSS.csv`.

| Control | Action |
|---|---|
| Interval | Can be changed while recording. The change is noted in the file |
| Mode | Average: mean of the 0.1 s values in each interval (less noise). Decimate: the last value of each interval |
| New file | Keeps recording and writes from the next row into a new file |
| ■ Stop recording | Stops recording |
| pH calibration… | Opens the calibration window (see [pH calibration](#ph-calibration)) |
| Follow latest | Scrolls the graphs with the newest data, over the chosen span (1 min to 24 h, or all). While the data is shorter than the span, the graphs start at the beginning of the data. Dragging or zooming a graph turns it off |
| ⟲ Reset all | Resets both axes. While recording, goes back to following the latest data; while stopped, shows the whole recording |
| ↔ Reset X, ↕ Reset Y | Reset only the X axis (as for Reset all) or only the Y axis (auto) of all graphs |
| "↔ X" and "↕ Y" at the top right of each graph | Reset that graph's X or Y axis (the X axis is shared by all graphs) |
| Select range | Shows a range on the graphs. Drag its edges or its middle; the **Range statistics** tab shows the statistics |

**Graphs:**

- The graphs fill the window and grow or shrink with it. The judgement strip with the time axis stays at the bottom.
- The right-hand panel scrolls when the window is short, so the window always fits on the screen. A window that would be larger than the screen is shrunk to fit when it opens.
- The **Show** check boxes above the graphs choose the items: pH compensated, pH not compensated, voltage E, temperature T, thermistor, judgement strip. The visible graphs share the height. When the judgement strip is hidden, the lowest graph shows the time axis.
- Drag the borders between the graphs to change their height ratio. **Equal heights** makes them equal again.
- The choices and the ratio are saved.

**Interval:** the Pico 2 averages over 100 ms windows, so 0.1 s is the shortest interval. 100 ms is the length that cancels 50 Hz and 60 Hz mains noise.

### Closing the window

If you close the window while recording, it asks whether to **close the window only (keep recording)** or **stop recording and close**.

### If the window crashes, and reopening it

- The recording process is separate from the window. Recording continues if the window crashes or freezes, and also if the window is never opened again.
- **While recording, the PC does not go to sleep and the screen does not turn off.** The recording process asks the operating system for this, so it also holds when the window is closed or has crashed. It ends when recording stops. It does not stop a lock that your organisation enforces after a period without input, and closing a laptop lid still does what the lid setting says.
  - Windows: always available.
  - macOS: uses the `caffeinate` command, which is part of macOS.
  - Linux: uses `systemd-inhibit` where it is available and permitted. If it is not, recording still works, but set the power settings of the desktop so that the PC does not suspend.
- If the window exits abnormally, the launcher opens it again (up to 5 times in 10 minutes). If the window freezes, end the window process (on Windows, the `pythonw.exe` that has the window, in Task Manager). The recording process PID is shown at the bottom right of the window; do not end that one.
- Starting pH-Tracy again (`start_logger.bat` or `./start_logger.sh`) reopens the window at any time. The reopened window finds the running recording process and resumes drawing; the log shows "The recording process (PID …) is recording. Resuming the display." Recording can be stopped from the reopened window.
- By default the reopened window reads the recording file from the start. In the **View** menu, untick "On reopening, show the recording file from the start" to show only values received after reopening (this opens quickly even for very large files). Either way the file holds every row.
- If the recording process itself has stopped, the window starts it again and resumes recording in a new file.

### Commands to the Pico 2

The **Pico 2 / recording log** tab sends firmware commands (`show`, `th 1 23.4` and so on). The Pico 2 replies and the commands sent are also noted in the data file. pH calibration is done in the calibration window (the firmware has no `cal` command). The thermistor calibration (`th`) stays in the Pico 2; the calibration window has buttons for it.

## pH calibration

**pH calibration…** opens a small window. Its top shows the current values (pH without and with compensation, voltage, temperature), the calibration in use and when it was made, and the **calibration check**. Below are four tabs: **Calibration**, **Buffers**, **History** and **Temperature / settings**. "Always on top" keeps the window in front of the recording window. Calibration needs live values, so start recording first.

### Calibrating (Calibration tab)

1. Choose the **calibration method**: normally **Standard** (one temperature). Choose **Temperature calibration** when the measuring temperature will differ a lot from the calibration temperature (see [Temperature calibration](#temperature-calibration)).
2. Put the electrode in a buffer and press its **favourite buffer button** (for example pH 4.01). If the history suggests the buffer has degraded, the program asks first (see [Buffer health](#buffer-health)).
3. Under "This buffer is", choose **Already made (same as last time)** or **Freshly made**. You can also change this later by right-clicking the point in the table.
4. The measurement starts. A small traffic light and a bar show how stable the voltage is. When the voltage is stable, the value is **taken automatically** with a beep. **Accept now** takes the value without waiting. The automatic capture needs both of these:
   - The voltage has stayed within the stable band for the seconds until stable of the "Voltage E" judgement settings (default ±1 mV for 30 s).
   - Over the last half of that time the voltage drifts no faster than band ÷ (4 × seconds), which is 0.5 mV/min by default. This keeps a slowly responding electrode from being captured while it is still moving. The progress line shows the slope and this limit.
   - The value taken is the mean of that last half (15 s by default).
   - At recording intervals too long for the judgement (see [Traffic light and change detection](#traffic-light-and-change-detection)) the automatic capture does not work; use **Accept now** or a shorter interval.
5. Rinse the electrode, put it in the next buffer and press the next button. Measuring the same buffer again replaces the earlier point. In a temperature calibration, a temperature 3 °C or more apart makes a separate point; a closer one replaces only the nearest earlier point of that buffer.
6. The table of points and the result appear: slope, voltage at pH 7, error of each point, and buffer status. A slope outside 95–102 % gives a warning.
7. Press **Use this calibration (save and apply to recording)**. pH is computed with it from the next row. The measured points stay in the table until the recording process confirms that it accepted the calibration; if it refuses, or does not answer within 5 s, a message says so and the points are kept.

- With one point, the slope of the last calibration (or the theoretical slope if there is none) is kept and only the voltage at pH 7 is adjusted. With two or more points, the slope and the voltage at pH 7 are fitted by least squares.
- **Buffer with any pH:** enter the pH and an optional name, then press **Start measuring this buffer**. Tick **Add to favourites** to also add it to the favourite buttons. A custom pH is not corrected for temperature; enter its value at the measuring temperature.
- **Loading a set:** choose a set and press **Load as favourites** to replace the favourites with that set.
- Right-click a favourite button to remove it.
- The buttons in the calibration check start a measurement of that buffer, and show the temperature range to measure at.

### Buffers tab

At the top is the **buffer status** table (see [Buffer health](#buffer-health)). Below it are the standard sets, each with **Make favourites (replace)** and **Add to favourites**, and the order of the favourites.

| Set | Buffers (pH at 25 °C) |
|---|---|
| JIS / NIST, 3 points | phthalate 4.01, neutral phosphate 6.86, borate 9.18 |
| JIS / NIST, all 6 | oxalate 1.68, phthalate 4.01, neutral phosphate 6.86, borate 9.18, carbonate 10.01, calcium hydroxide 12.45 |
| US, 3 points | 4.01, 7.00, 10.01 |
| DIN 19267 | 1.09, 4.65, 6.79, 9.23, 12.75 |

Buffer pH changes with temperature (borate is 9.225 at 20 °C and 9.139 at 30 °C). For buffers with a table, the program takes **the pH at the measured temperature** from the table; the favourite buttons also show the value at the current temperature. The JIS / NIST tables are NIST values. The US 7.00 and the DIN 19267 tables are typical manufacturer values and can differ by 0.01–0.02 between manufacturers. **If the table on your bottle differs, enter the bottle's value as a buffer with any pH.** The tables are in `phlog/calibration.py`.

### History tab

Lists each calibration: date and time, age, number of points, buffers, slope, voltage at pH 7, temperature, and whether it is used for the buffer check. Select a row to see its points, including whether each buffer was freshly made or the same as last time, and whether it was used despite suspected degradation.

- **Use this calibration again** goes back to an earlier calibration. **Back to theory (no calibration)** is also there.
- If the history is wrong (for example, a calibration made with a contaminated buffer), **Use / don't use for the buffer check** removes that calibration from the buffer check. It stays in the history.
- **Save history as CSV…** exports the history.
- The history is saved in `calibration.json`, which only the recording process writes. The **Latest values** panel of the main window shows the calibration in use at a glance:
  - **Calibrated pH**: the buffers used, by nominal pH, for example `4.01 / 6.86 / 9.18`. A buffer measured at several temperatures shows its temperature range, for example `6.86 (15–35 °C)`.
  - **Calibrated on**: the date and time of the calibration and how long ago it was. It turns **red** when the calibration is older than the calibration validity in the calibration check settings (default 7 days), and when there is no calibration yet.
  - Below them, a line gives the calibration slope or, when calibration is needed, the reason.

### Temperature / settings tab

- **Thermistor calibration:** the Pico 2 computes the temperature. Put a thermometer and the electrode in the same water. When the reading is steady, enter the thermometer value and press **Send as 1st point (th 1)**. Repeat in water 10 °C or more warmer or colder with **Send as 2nd point (th 2)**. The Pico 2 fits and saves the thermistor R25 and B. Its replies appear in the log of the recording window.
- **When there is no temperature:** the temperature used for pH compensation when the thermistor gives no value (default 25 °C).
- **Calibration check settings:** calibration validity (default 7 days), allowed error (0.020 pH), buffer replacement limit (0.050 pH), and the period used to find the measuring range (6 h).

### Temperature compensation and the pH calculation

```
E = E0 + c1·τ − (k25 + kT·τ)·(pH − 7)              τ = T − 25 °C
pH (temperature compensated)   = 7 − (E − E0 − c1·τ) / (k25 + kT·τ)    T = measured temperature
pH (no temperature compensation) = 7 − (E − E0) / k25                   electrode taken at 25 °C
```

- E0 is the voltage at pH 7 and 25 °C (asymmetry potential), and k25 the slope at 25 °C (59.16 mV/pH in theory).
- c1 is the temperature coefficient of the voltage at pH 7, and kT the temperature coefficient of the slope.
- A standard calibration assumes c1 = 0 and kT = k25 / 298.15 (the Nernst equation, isopotential point at pH 7), and fits E0 and k25. The slope is fitted only when the buffers are at least 1 pH apart; with closer buffers (6.86 and 7.00, for example) only E0 is fitted.
- Before any calibration, the theoretical values are used (E0 = 0 mV, k25 = 59.16 mV/pH).
- Compensation matters more the further the pH is from 7. At 35 °C and pH 4, the uncompensated pH is off by about 0.1.
- When there is no temperature, the temperature set in the Temperature / settings tab is used.

Changing the calibration makes the pH values jump. The traffic light starts its judgement again at that point, so the jump is not counted as a change. The viewer does the same at the calibration notes in the file.

### Temperature calibration

In a real electrode the voltage at pH 7 also moves a little with temperature (the isopotential point is not at pH 7). After a standard calibration, a large temperature change then shifts the compensation; 0.1 mV/K gives about 0.017 pH over 10 °C. With **Temperature calibration** as the method, buffers can also be measured at other temperatures, and c1 is fitted too.

- The same buffer can be measured several times at different temperatures; 3 °C or more apart counts as another point. The temperatures must span 5 °C or more, otherwise a standard calibration is made.
- With two or more buffers, E0, c1 and k25 are fitted. This needs **4 or more points in which temperature and pH change separately**, for example 2–3 buffers at 25 °C and one of them at other temperatures. With fewer points, or when every buffer was measured at a different temperature, the points cannot tell c1 from the slope, and a standard calibration is made (a note says so).
- The measured kT is used only when it can be measured: **two buffers at least 1 pH apart, each measured over 5 °C or more**, with five or more points, and only when the result is within 80–120 % of theory. One buffer at several temperatures cannot give kT; the Nernst value is then used.
- With one buffer only, the slope of the last calibration is kept and E0 and c1 are fitted.
- The result shows the temperature coefficient of the voltage at pH 7, the isopotential pH, and the temperature coefficient of the slope as a percentage of theory.
- Buffer pH changes with temperature, so use buffers with a table. A custom pH is not corrected for temperature.
- Change the buffer temperature with a water bath or similar, and wait until it is steady before measuring; the voltage is not stable while the temperature is changing.

### Buffer health

Every calibration gives a **deviation** for each buffer, kept in the history.

- **Deviation** = the pH this buffer reads with the electrode equation from the **other buffers** of the same calibration, minus its table pH.
  - The reference buffers are the ones that change little in air: below pH 8, such as phthalate and phosphate.
  - Alkaline buffers (borate, carbonate, calcium hydroxide) absorb CO₂ and their pH falls, so they are never used as the reference for other buffers.
  - With only one reference buffer, the slope comes from the history: the median of past slopes, without outliers.
  - **When a reference buffer itself has moved:** with three or more buffers per calibration, the program watches the slope given by the reference buffers. If that slope has changed over time by 0.3 % or more, one of them has moved. The one that moved is the buffer whose removal leaves a constant slope (the remaining buffers, alkaline ones included, then still give the electrode's slope). That buffer is taken out of the reference and reported; the other reference buffer cannot be judged then. If the slope changes whichever buffer is removed, the electrode slope itself has changed and no buffer is blamed.
  - Only buffers measured at about the same temperature (±3 °C) are compared.
- For each buffer, a robust straight line (Theil–Sen) is fitted to its deviations **since the buffer was last freshly made**. Outliers are found from the residuals and removed, and the line is fitted again. **Outliers are used for neither the scatter, the trend nor the baseline.**
- **Degradation** = current prediction − value when freshly made. **Health** = 100 % × (1 − |degradation| ÷ replacement limit). The rate of change gives the **predicted days until the replacement limit**.
- A new deviation more than 3.5σ and more than 0.01 pH from the prediction is reported as **Unusual**. When an alkaline buffer reads low, "possibly absorbed CO₂" is added. Buffers need 3 calibrations of history before they are judged ("Not enough history").
- When degradation is suspected, the program asks **Use (freshly made)**, **Use (already made, same as last time)** or **Don't use**. It asks in two cases: when you press the buffer button and its health from the history is below 50 %, and when the value just taken is unusual. The history may itself be wrong. If the buffer is freshly made, the degradation check restarts from that point.
- When you make a fresh buffer, choose **Freshly made** when you measure it. The history records which calibrations used a fresh buffer.
- The **buffer status** table in the Buffers tab lists for each buffer:
  - the date it was made
  - the number of calibrations and of outliers
  - the last deviation and the degradation
  - the rate (pH/week) and the time left until the replacement limit
  - the health

### Calibration check

The top of the calibration window, and the line under the latest values in the main window, show whether calibration is needed. When it is, they give the reasons and the **buffers to measure**, as buttons with temperature ranges.

- "Calibration needed" appears when any of these holds:
  - not calibrated yet
  - the validity period has passed
  - the drift of the voltage at pH 7, found from the history, has probably exceeded the allowed error
  - the last slope was outside 95–102 %
  - a buffer read unusually in the last calibration
  - a buffer's health is below 50 %
  - the recently measured pH or temperature is outside the calibrated range (pH ±0.5, temperature ±5 °C)
- Buffers are chosen from **the ones in the history and the favourites**: the ones just below and just above the recently measured pH range, plus one near pH 7 when they are far apart.
- If the history has no buffer that covers part of the range, the program gives a **pH range** instead, for example "A buffer of pH 2.5 or lower is needed (none in the history). For example: pH 1.68 oxalate".
- Temperatures are given as **ranges** from the recently measured temperatures, for example "at 23–27 °C".
- A **temperature calibration** is suggested when the temperature is far from the calibration temperature, or when the measuring temperature spans 8 °C or more. The buffer near pH 7 is then to be measured at both ends of the measuring temperature range: two ranges at least 8 °C apart.
- The recent measuring range is the 5–95 % range of the last 6 hours of recorded data. Data around calibration measurements is left out.
- When calibration is not needed, the program shows when the next calibration is due.

## Viewer

- Open it with **Open file (viewer)…** in the recording window, or with `start_viewer.bat` (Windows) or `./start_viewer.sh` (Linux and macOS; a file name may follow). A CSV file can also be dropped onto `start_viewer.bat` or onto the viewer window.
- It is the same screen as recording: range selection, statistics, traffic light, list of changes and display reset all work. The file path and the open-folder button are at the top.
- With a range selected, the traffic light shows the judgement **at the right edge of the range**, and the change panel shows the last change confirmed up to that point.
- **Reload** (F5) reads a file that is still being recorded, up to now.
- The quantity judged in the viewer is remembered separately from the one in the recording window, so changing it in the viewer does not change the recording window.
- Logs of the raw firmware output saved by a terminal program can also be opened. For those, pH with and without compensation is computed from the voltage and temperature with the theoretical calibration.

## Traffic light and change detection

The quantity to judge can be pH (compensated or not), voltage, temperature or thermistor resistance. The judgement uses two numbers in the Judgement panel, saved per quantity:

- **Seconds until stable** (default 30 s for pH)
- **Stable band** (default ±0.02 pH)

The value is first smoothed with a 1 s moving average. While it stays within a band of ± the stable band (largest − smallest ≤ 2 × band), that time counts as stable.

| Light | Condition |
|---|---|
| Blue (steady) | the value has stayed within ± the band for the seconds until stable |
| Yellow (stable) | the value is within the band, but not yet for that long; the panel shows the progress, for example "Within ±0.02 pH for 12 / 30 s" |
| Red (unstable) | the value has just left the band (it is changing) |
| All off | not enough data (start of recording, a gap, or just after the calibration changed) |

A wider band or fewer seconds makes the judgement less strict. Changes take effect at once, and all data shown is judged again. A strip under the graphs shows the judgement over time in colour. The automatic capture in calibration uses the "Voltage E" settings (default ±1 mV for 30 s) and a slope limit (see [pH calibration](#ph-calibration)).

**Slow recording intervals:** the judgement compares the rows inside the seconds until stable, so at least 3 rows must fit in that time. With a 30 s interval, set 90 s or more. When fewer fit, the light stays off and the panel says which value to raise; it is never shown as steady. The judgement is the same while recording and in the viewer.

**Rows without a value:** when the judged quantity has no value for longer than a data gap (10 s, or 20 rows at slow intervals), the judgement starts again when values return.

**Changes:** when the reading leaves blue and later returns to blue, and the two steady values differ by at least the "change counted as large", one change is recorded.

| Item | How it is found |
|---|---|
| Before | mean of the last "seconds until stable" before leaving the steady state |
| After | mean of the most recent half of the steady period, at the time the new steady state is confirmed (the first half can still contain the end of the approach) |
| Rate | mean rate from 10 % to 90 % of the change (0.8 × change ÷ time), shown per second and per minute |
| Fastest rate | largest slope of the smoothed values (in the list of changes) |
| 10→90 % time | a guide to the electrode response time |

While changing (after leaving steady and before the next steady state), the panel shows the value before, the current slope and, when it can be found, the **predicted stable value**:

- The electrode response is treated as first order (dx/dt = (x∞ − x) / τ). A straight line is fitted to the smoothed value against its slope, from the point of fastest change onward. This gives x∞ (the value it will settle at) and τ (the time constant).
- The panel shows "Predicted 4.012 pH" with the time constant and the time until the value is expected within the band. A dotted purple line on the graph marks the predicted value.
- The prediction appears once there are at least 2 s of data after the fastest point and the fit is good (R² ≥ 0.8). In a test with a 3-pH step and τ = 4 s, it came 5 s into the change with an error of 0.07 pH, and was within 0.01 pH after 10 s. The graph shows the before and after values (orange dashed lines) and the 10 % and 90 % points (circles). The **Changes** tab lists every change; double-click a row to zoom to it. The list can be copied (for Excel) or saved as CSV.

**Judgement settings** (Judgement settings tab, saved per quantity):

| Setting | Default for pH | Meaning |
|---|---|---|
| Time until stable | 30 s | same as "Seconds until stable" in the Judgement panel; make it at least 5 times the interval |
| Stable band (±) | 0.02 pH | same as "Stable band" in the Judgement panel |
| Change counted as large | 0.1 pH | |
| Moving average before the band check | 1 s | also used to find the change times and rate |
| Period for the slope and scatter display | 30 s | only for the slope and scatter shown in the panel |

The defaults for voltage are ±1.0 mV for 30 s and 5 mV for a large change. For temperature they are ±0.1 °C for 60 s and 0.5 °C. The rate is more accurate at short intervals: with 5 s averages, the 10→90 % time of a response with a 4 s time constant appears as 11.5 s instead of 8.8 s.

## Display language

In the **Language** menu (in the recording window and in the viewer), choose English, Japanese or Taiwanese Mandarin. The menu shows each language in its own script. A new installation starts in English. The windows change language while they stay open:

- The recording window, the calibration window and any open viewers are rebuilt in the new language.
- Kept as they are: recording and the connection to the recording process, the data shown, the zoom and scroll position, the selected range, the open tab, and a calibration in progress (measured points and a running measurement).
- Lines already in the log stay in the language they were written in. New lines use the new language.

The language is saved in `settings.json` and used from then on.

## Saved file format

UTF-8 CSV with a byte order mark, so Excel opens it directly.

```
# pH-Tracy 1.00  9618S direct logger (Pico 2)
# start=2026-12-20 14:05:03.100 start_epoch=1797829503.100
# port=COM6 interval_s=1 mode=average
# calibration id=20261220_140012 mode=standard e0=+3.999 e0_t=+0.0000 k25=57.681 k_t=0.19346 slope=97.50% points=3 t_fallback=25
# pH_noTC / pH_TC: pH from the PC calibration without / with temperature compensation
datetime,elapsed_s,pico_t_s,pH_noTC,pH_TC,E_mV,T_C,n_E,n_T,flag,Rth_ohm,n_avg
2026-12-20 14:05:04.100,1.000,1.0,4.0123,4.0081,176.5467,24.937,860,920,0,44235.1,10
# 2026-12-20 14:05:10.000 | pico # thermistor: R6 = 100000.0 ohm, ...
```

| Column | Content |
|---|---|
| `datetime` | PC time at the end of the interval. It comes from the Pico clock and the USB delay, so the spacing between rows follows the Pico clock exactly |
| `elapsed_s` | time since this file started [s] |
| `pico_t_s` | Pico time since its power-on [s] |
| `pH_noTC` | pH without temperature compensation, from the PC calibration |
| `pH_TC` | pH with temperature compensation, from the PC calibration |
| `E_mV` | electrode voltage [mV] |
| `T_C` | temperature [°C] |
| `n_E`, `n_T` | number of ADC conversions (electrode, temperature); the sum over the interval in average mode |
| `flag` | firmware flag (OR over the interval in average mode). 1: excitation voltage measured in this window (normal, once every 10 s), 2: no temperature, 4: no voltage, 8: command processed |
| `Rth_ohm` | thermistor resistance [Ω] |
| `n_avg` | number of rows averaged (1 when decimating) |

- Missing values are empty.
- Lines starting with `#` are notes: calibration changes, interval changes, Pico 2 replies, commands sent, USB unplugging and so on.
- **Every file notes the Pico 2 settings**: the firmware version, the thermistor constants (R6, R25, B) and the excitation voltage, as `# ... | pico # ...` lines. The Pico 2 sends them when the PC connects, but they do not always arrive (often not when the port is reopened within seconds). When they have not arrived 0.5 s after the port opens, and whenever a new file starts during a recording, the logger sends `show` itself. That one row then carries flag 8.
- Each row is written out at once, and the data is committed to disk every 5 s. If the PC stops suddenly, at most the last few seconds are lost.
- Unplugging USB does not stop recording. When the Pico is connected again, writing continues in the same file, also after a Pico restart.
- Recording can also be started before the Pico is connected (choose **Auto** as the port). The program waits, and writing starts when the Pico appears.

## Trying without a Pico

Choose **SIM** as the port to use a simulated Pico, which sends lines in the firmware format every 0.1 s.

- The solution pH goes 7.00 → 4.01 → 6.86 → 9.18 → 6.86, changing every 5 minutes, with an electrode time constant of 4 s.
- During the 4.01 stage there is a small disturbance (+0.04 pH for 5 s).
- 4.01, 6.86 and 9.18 follow the JIS tables with temperature.
- The electrode is slightly imperfect: +4.0 mV at pH 7, slope 97.5 %, and +0.10 mV/K temperature coefficient at pH 7. This lets you try calibration and temperature calibration.

These simulator-only commands can be sent from the **Pico 2 / recording log** tab:

| Command | Action |
|---|---|
| `sim temp <°C>` | change the solution temperature (approached with a 30 s time constant); `sim temp auto` goes back |
| `sim buffer <name>` | make the solution that buffer (for example `sim buffer jis_9.18`, `sim buffer 5.5`); `sim buffer auto` goes back |
| `sim co2 <name> <pH>` | make that buffer read off, as if it had absorbed CO₂ (for example `sim co2 jis_9.18 -0.04`) |

Setting the environment variable `PHLOG_SIM_SPEED` to 10 runs the simulator 10 times faster. The time stamps then follow the Pico time.
