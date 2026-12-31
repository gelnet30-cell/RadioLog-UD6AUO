# UD6AUO Amateur Radio Logbook

[Русская версия / Russian version](README.ru.md)

A clean, straightforward QSO logbook for Windows with a graphical interface.
One Python file, no mandatory third-party libraries: just Python, Tkinter and
SQLite. `pyserial` is only needed optionally for transceiver CAT control.

![Logbook](docs/screenshot.png)

## Features

- QSO logging: date, unified UTC time (set automatically on save), callsign,
  band, frequency, mode, RST, name, QTH, QTH locator, country, operator and
  comment.
- Large UTC clock in the upper right corner, above the **QSO Information**
  panel: time with seconds and current date are visible from anywhere in the
  window.
- Persistent New QSO form in the left panel — no need to open a dialog for
  every contact. After saving, the correspondent fields are cleared while
  band, frequency and mode stay for the next QSO.
- Hint below the callsign field: "New callsign" or "Worked: N QSO" with the
  date of the last contact. New country, new locator square, new band, new
  mode and award codes are highlighted separately. Base callsigns are also
  matched (R1ABC/P → R1ABC).
- **QSO Information** panel on the right shows details of the selected record
  and the list of recent contacts with the same callsign (date, time, band,
  mode, RST).
- Seven color themes: Dark, Light, Nord, Dracula, Gruvbox, Solarized and the
  previous light (system) theme. Choose in the **View** menu or with `Ctrl+D`.
- Interface language: **Russian** or **English**, switchable in
  **View → Language / Language** (the choice is saved in `settings.json` and
  applied after a restart).
- Callsign lookup and autofill: QRZ.RU, HamQTH and HamLog.online (see below).
- Transceiver CAT control: **Xiegu G90 / X6100 / X6200**,
  **Yaesu FT-450 / FT-450D**, **Yaesu FT-710**, **Yaesu FT-1000MP Mark-V**,
  **Yaesu FT-600 (System 600)**, **Yaesu FT-850 / FT-890** and
  **uSDX / uSDX+**. Frequency, mode (and S-meter where available) appear in
  the status bar and the **"From …"** button in the QSO form.
- Storage in SQLite (`radio_log.db` next to the program).
- Sortable table with a details panel; it also shows how many QSOs have been
  made with the callsign and when the last contacts took place.
- Search across callsign, name, QTH, country, locator and comment.
- Filters by band, mode and date range.
- Statistics: total QSOs, unique callsigns, countries, breakdown by band,
  mode, country and year, award progress.
- **ADIF** import/export — the standard interchange format for loggers
  (WSJT-X, Log4OM, N1MM, HamLog, etc.).
- **CSV** export of the current selection for Excel.
- Data validation, automatic frequency fill when choosing a band, and
  duplicate warnings.
- Demo data for a quick introduction.
- Built-in quick guide: **Help → Quick Guide** or `F1` (sections 1–19,
  including all new features). The full user manual `dist/README.md` is
  included in the release folder.
- Contests calendar (contest logging removed): **Help → Contests and
  Competitions…** — upcoming competitions from QRZ.RU (updated over the
  internet) and links to contest calendars.
- Direct auto-update: **Help → Check for Updates…** (also automatic on startup
  in the EXE build) reads `version.json` from a public Yandex Disk folder and,
  when a newer version is available, downloads the release ZIP or EXE directly
  over HTTPS, verifies its **SHA256**, cleanly closes the logbook and replaces
  the installation via a separate updater process (`.bak` backup, rollback on
  failure), then relaunches the program. For the `onedir` ZIP distribution,
  `radio_log.db`, `backups\` and user files are carried over automatically;
  `settings.json` lives in `%APPDATA%` and is never touched. The folder URL is
  configured in **Help → Update Settings…**.
- Automatic database backup on exit: the `backups` folder next to
  `radio_log.db` keeps the last 10 copies. A manual backup is available in
  **File → Backup Database…**.
- Distance and bearing to the correspondent from their QTH locator. Enter
  your own locator in **Tools → My Station…** to see the values in the
  details panel.
- **Field logbook on your phone** — ready-to-use `phone_qso.apk` (Android 5+)
  or `phone_qso.html` works as a standalone offline app: QSOs are stored on
  the phone and sent home as ADIF over the local Wi-Fi network. Duplicates
  are checked, so sending the same file twice adds nothing. Configured in
  **Tools → Phone Reception Settings…** (port 8765, token, address for the
  phone). The settings dialog shows a QR code: scanning it with the camera
  opens the app with the address and token already filled in (QR generation
  uses the optional `segno` package, otherwise a text link is shown). No
  internet or cloud services required. Sources and the APK rebuild script
  are in `android_app/`. The APK icon is generated from `app.ico`
  (`android_app/make_icons.py`).
- **WSJT-X / JTDX over UDP** — with UDP reception enabled, a decode fills in
  the callsign and locator, and `Log QSO` immediately saves the contact with
  duplicate checking. Address and port are configured in
  **Tools → UDP Settings…** (`127.0.0.1:2237` by default). Autosave can be
  disabled to only prefill the form.
- **DX clusters** — the "DX Cluster" window (`Ctrl+K`) with automatic spot
  updates over telnet: callsigns, frequencies, bands, modes, UTC time,
  distance/bearing and a "needed" flag based on your logbook. Filters by
  band, "needed only", "DX only" and "hide own callsign"; clicking a spot
  fills in the QSO form, and the **QSY** button retunes the connected
  transceiver. See below for details.
- **JTDX** — automatic QSO import from the JTDX ADIF file:
  **Tools → JTDX Settings…**. Specify the path to the JTDX `.adi` file and
  enable auto-import on startup. The **JTDX** toolbar button imports manually.
- Connection map (**Tools → Map and Distance…** or `Ctrl+M`): azimuthal map
  centered on your station or a regular world map, great-circle short path
  and all marked QSOs. Three projections are available: azimuthal, "World"
  and **"Globe (3D)"**, rotatable with the mouse. The map works offline with
  no third-party mapping libraries.
- **HF/VHF propagation forecast for 85 regions of Russia**:
  **Tools → Propagation Forecast (HF/VHF)…** or the **Forecast** toolbar
  button. Opens a choropleth map and a table in the browser with MUF/LUF for
  9 HF bands, tropospheric inversion, sporadic E and aurora. Your QTH is
  taken from the station settings and can be changed right inside the report.
- Station profile: callsign, QTH, locator, power and equipment. The callsign
  is automatically inserted into new QSOs.
- QSL card tracking: "sent" and "received" flags, dates and methods (paper,
  LoTW, eQSL). The **QSL** toolbar filter offers "Awaiting reply",
  "Received" and "Not sent".
- Awards and progress: the **Awards** field accepts codes such as
  `RDA: MO-01`, `RAFA: RA-03`, `IOTA: EU-001`, `WFF: RFF-1234`. The
  **Awards** tab in statistics shows worked/confirmed counts for DXCC, RDA,
  RAFA, IOTA, WFF and locator squares.

## Running

Requires Python 3.9+ with Tkinter (included in the standard Windows Python
installer).

Double-click `run.bat`, or run from the command line:

```bat
python radio_log.py
```

Use a different database file:

```bat
python radio_log.py --db "D:\logs\my_log.db"
```

By default the database (`radio_log.db`) is created next to the program; the
path can be overridden with `--db`.

## Themes

| Theme | Character |
|---|---|
| **Dark** | neutral dark gray |
| **Light** | clean light interface |
| **Nord** | cool blue-gray tones |
| **Dracula** | dark with a purple accent |
| **Gruvbox** | warm earthy tones, amber accent |
| **Solarized** | soft light theme with a warm background |
| **Light (legacy)** | pre-dark-theme appearance: system Windows widgets and classic menu bar |

Select a theme in the **View** menu, or press `Ctrl+D` to cycle through them.
The choice is saved in `settings.json` and applied on the next launch. The
window title bar is also themed when supported by Windows.

Standard Windows dialogs (warnings, file pickers) keep the system appearance:
they are drawn by the OS, not by the program.

## How to use

1. The New QSO form is always open in the left panel. The **New QSO**
   toolbar button or `Ctrl+N` moves the cursor to the callsign field.
2. Fill in the callsign, date, band and mode. UTC time runs on the clock in
   real time and is recorded automatically on save. Default RST in
   **RST sent** and **RST received** is `59`; replace it if needed (for
   example `599` or `57`). Frequency is filled in automatically and can be
   edited. If a transceiver is connected, band, frequency and mode are
   filled in automatically; the **"From …"** button forces a manual refresh.
3. Click **Save QSO** or press `Enter` in any field except the comment
   (there, use `Ctrl+Enter`). After saving, the correspondent fields are
   cleared while band, frequency and mode stay — ready for the next contact.
4. Double-click a table row to open the record in a separate edit window.
5. To search, just start typing in the **Search** field — the list updates
   automatically.

On first launch you can load examples via
**Tools → Add Demo Data** (only for an empty logbook).

## Propagation forecast

The **Forecast** button or **Tools → Propagation Forecast (HF/VHF)…** opens
a standalone HTML report from the `propagation/` folder in your browser. The
report uses real NOAA SWPC data (F10.7, sunspot number, Kp) and Open-Meteo
(850 hPa temperature) with caching.

The locator from the station settings (`my_grid`) is inserted automatically:
the report opens with `#loc=...` and immediately recalculates the map and
table for your QTH. Inside the report there is a **QTH locator** field —
enter a different square and press Enter to recalculate for another location
without restarting the logbook.

The report is linked to your logbook: it shows QSOs and confirmations per
region, a list of "gaps" (good propagation with no QSO yet) and a status
filter. The **"Forecast to this locator →"** link in the QSO details panel
opens the propagation estimate to the selected correspondent.

Refresh the bundled report data with:

```bat
python propagation/propagation_ru.py --locator KO85
```

Details, file layout and model description are in `propagation/README.md`.
This is an estimation model, not VOACAP: terrain along the path is not taken
into account.

## Callsign lookup (autofill)

Next to the **Callsign** field in the New QSO form there is a **Find**
button. Enter a callsign and click it — the program looks up the data and
fills in **name, QTH, QTH locator and country**. Fields you have already
filled in are not overwritten without confirmation; lookups run in the
background and do not block the UI. The same button works in the edit
dialog.

Sources and order:

1. **QRZ.RU XML API** — official callbook API. Provides name, city (QTH) and
   country. Requires a free XML API account: sign in to your QRZ.RU account →
   Personal Data → XML API and create one. Enter the login and password in
   **Tools → Callsign Lookup Settings…**. The API is intended for personal
   hardware logbooks, no more than one request every 3 seconds.
2. **Public qrz.ru page** — enabled with a checkbox, works without an
   account. Provides name, city and country, but no locator. Used when the
   XML API is not configured or unavailable.
3. **HamQTH** (optional) — free callbook that usually contains the
   **QTH locator**, which QRZ.RU does not provide. Register at
   [hamqth.com](https://www.hamqth.com/) and enter your username/password in
   the settings.
4. **HamLog.online** — public progress check only. Shows whether the
   callsign exists and activity (HQSL, awards). **HamLog.online does not
   publicly provide name and QTH.** The old `hamlog.ru` is closed and no
   longer provides these services.

Settings are stored separately from the logbook in
`%APPDATA%\RadioLog\settings.json` (Windows). Passwords are stored in plain
text there — do not use this file on someone else's computer.

If `certifi` is installed, the program uses its root certificate bundle for
HTTPS. This is optional: without `certifi`, Windows system certificates are
used.

## Transceiver CAT control (Xiegu, Yaesu and uSDX)

The logbook can read frequency, mode and S-meter from a connected transceiver
and insert them into a QSO. The transceiver must be **powered on**.

Supported models:

| Model | Protocol | Cable / port | Defaults |
| --- | --- | --- | --- |
| Xiegu G90 | Icom CI-V | DE-19, ACC + CIV | 19200 baud, 8N1 |
| Xiegu X6100 / X6200 | Icom CI-V | USB | 19200 baud, 8N1 |
| Yaesu FT-450 / FT-450D | ASCII CAT | USB-COM | 4800 baud, 8N2 |
| Yaesu FT-710 | ASCII CAT ("new CAT") | USB Type-C (COM port) | 9600 baud, 8N1 |
| Yaesu FT-1000MP Mark-V | binary CAT | RS-232 | 4800 baud, 8N2 |
| Yaesu FT-600 (System 600) | binary CAT | CLONE (6-pin mini-DIN) | 4800 baud, 8N2 |
| Yaesu FT-850 / FT-890 | binary CAT | CAT (6-pin mini-DIN) | 4800 baud, 8N2 |
| uSDX / uSDX+ | Kenwood (TS-480) | USB (CDC/FTDI) | 9600 baud, 8N1 |

Details on commands and pinouts are in
[`docs/CAT_YAESU.md`](docs/CAT_YAESU.md) and
[`docs/CAT_KENWOOD.md`](docs/CAT_KENWOOD.md).

### Setup

1. Install the optional package:

   ```bat
   pip install pyserial
   ```

2. Open **Tools → Transceiver Settings (CAT)…**.
3. Select the model. For the G90 use **19200** baud; for Yaesu **4800**
   (set menu 017 on the FT-450, menu 8-1 on the FT-1000MP), for the FT-710
   **9600** (8N1, must match the transceiver CAT menu; 4800…115200 allowed),
   for uSDX/uSDX+ **9600** (must match the firmware: 38400 in QCX-SSB and
   older (tr)uSDX, 115200 in newer (tr)uSDX R2.00t+).
4. Specify the COM port (**Detect Port** finds it automatically) and click
   **Test Connection** — on success the frequency and mode appear.
5. Optionally enable **Connect on program startup**.
6. Connect/disconnect via **Tools → Connect … / Disconnect …**.

Once connected, the status bar shows for example
`G90 COM6 · 14.155 MHz · USB · S-meter 89`,
`FT-450 COM4 · 14.250 MHz · USB`, or `uSDX COM5 · 14.250 MHz · USB`.

### Filling in a QSO

While connected, frequency, band and mode are **inserted automatically**.
As long as the callsign field is empty, the form follows the transceiver:
turn the VFO or change mode and the values update. After saving a QSO,
autofill resumes.

The **"From …"** button (e.g. "From G90", "From FT-450" or "From uSDX")
remains for manual insertion, including in the edit dialog. Already filled
fields are not overwritten without confirmation. Mode mapping:
`USB`/`LSB` → `SSB`, `CWR`/`CW-R` → `CW`, `RTTY` → `RTTY`,
`DATA-USB`/`PKT` → `PACKET`.

### Notes

- **Xiegu G90**: CI-V-like protocol, transceiver address `0x70`, controller
  `0xE0`, 19200 baud, 8N1. The program forces **DTR and RTS low** — without
  this the G90 does not respond.
- **Yaesu FT-450** uses text CAT (`FA014250000;`, `MD02;`). Menu 017
  "CAT RATE" must match the speed in the program.
- **Yaesu FT-710** connects via USB Type-C (virtual COM port) using "new"
  text CAT: 8N1, frequency as 11 digits (`FA00014250000;`), mode `MD0x`,
  S-meter `SM0;`, response to `ID;` contains `0800`. Speed is selected in
  the transceiver CAT menu (4800…115200 baud, 9600 by default).
- **Yaesu FT-1000MP Mark-V, FT-600 and FT-850/FT-890** use 5-byte binary
  commands (opcode last). Frequency is read from the status block (command
  `10H`), so a single request suffices. The FT-600 uses a different
  connector ("CLONE") and needs an adapter.
  **FT-850 and FT-890 are the same radio**, with a 19-byte status block,
  frequency in bytes 2–4 and mode in byte 7 (code `3` — AM).
- **uSDX / uSDX+** uses Kenwood-compatible ASCII CAT
  (`FA00014250000;`, `MD2;`, `ID020;`), 8N1. Speed must match the firmware:
  9600 by default, 38400 in QCX-SSB and older (tr)uSDX, 115200 in newer
  (tr)uSDX R2.00t+. The uSDX does not report S-meter over CAT, so no S-meter
  appears in the status bar.
- **S-meter** shows the "raw" CAT value (usually 0–255), not S-points or
  watts/SWR: manufacturers do not publish calibration for these meters.
- If the port is occupied by another program (CAT controller, WSJT-X, etc.),
  close it or free the port.
- CAT settings are stored in the same
  `%APPDATA%\RadioLog\settings.json` file.

## JTDX

The logbook automatically imports QSOs from the JTDX ADIF file:

### Setup

1. Open **Tools → JTDX Settings…**.
2. Enter the full path to the JTDX ADIF file:
   `C:\Users\Your_Callsign\JTDX\Logs\*.adi`
3. Enable **Automatically import on startup** — QSOs will be added each time
   the program starts.
4. You can also import manually with the **JTDX** toolbar button.

### How it works

- JTDX automatically saves QSOs to its ADIF file after each contact.
- The program reads the file and adds new records to the logbook.
- Duplicates are not created — only unique QSOs are added.
- The last 10 records are considered on import (configurable in code).

## DX clusters

The **DX Cluster** panel sits on the right side of the main window right
after **QSO Information**; **Tools → Clusters…** or `Ctrl+K` focuses it and
connects if reception was off. Connection runs over telnet in a background
thread with automatic reconnect; the buffer holds the **last 200 spots for
30 minutes** (deduplicated). The default node is `dxc.w1nr.net:23`. The
server, port and your callsign for login are set in
**Tools → DX Cluster Settings…**, and reception is toggled in
**Tools → DX Cluster: Enable** (the setting is saved for the next launch).

**The login callsign is not tied to a specific person.** If "Your callsign"
in the cluster settings is left empty, the program asks the person at the
computer for their callsign when enabling the cluster, then uses the callsign
of the active station profile (switching profiles reconnects the cluster
under the new callsign). If there are no profiles, the old "My Station"
fields are not used — the callsign is always requested. Setting an explicit
callsign in the cluster settings overrides this, which is not recommended on
a shared computer. The node may ask you to add an SSID (`UD6AUO-1`) on a
repeated login — the program does this automatically.
The default band filter is "All" (can be switched to "From QSO form").

The table shows UTC time, callsign, frequency (cluster spots usually arrive
in kHz and are converted to MHz), band, mode/comment, spotter, distance and
bearing (if the spot includes a locator and your `my_grid` is set), plus a
status: **needed**, **worked** or **own**. The "needed" flag is derived from
your logbook using the base callsign (new callsign, new band or new mode);
"DX" is determined by distance from your QTH or by the first letter of the
prefix if the spot has no locator.

Filters above the table: band ("From QSO form", "All" or a specific band),
"Needed only", "DX only" and "Hide own". Double-clicking a row or clicking
**"To QSO form"** fills in the callsign, frequency, band and mode; the
**QSY** button additionally retunes the CAT-connected transceiver to the
spot's frequency. Recording the QSO still requires manual confirmation —
spots can contain errors and do not always specify a mode.

An internet connection is required; individual nodes may be unavailable, in
which case the program retries automatically every 5 seconds.

## Map and distance

Set your QTH locator in **Tools → My Station…**. Then select a QSO in the
table and click **Map** on the toolbar, press `Ctrl+M`, or choose
**Tools → Map and Distance…**.

- **Azimuthal map** centered on your station: north is up, the bearing to
  the correspondent is a straight line from the center. Rings show 5,000,
  10,000 and 15,000 km.
- **World map** shows the same contact in a regular projection; the
  great-circle path goes across the Pacific if that is shorter.
- **Click on a point** (left or right button) selects that QSO in the
  logbook and shows a nearby label: callsign, date, time, band, mode and
  locator. Double-click opens the record for editing. If points overlap,
  the nearest one is chosen.
- **Mouse wheel** changes zoom (25–400%); dragging with the left button pans
  the map.
- Below the map, distance in kilometers and miles, direct and reverse
  bearings, compass direction and the correspondent's coordinates are shown.
- The **"Show all QSOs"** checkbox marks every contact in the logbook that
  has a QTH locator.
- The **"In browser"** button opens the correspondent's point on
  OpenStreetMap (requires internet).
- Land outlines are built into the program, so the map works offline and
  needs no mapping libraries. Natural Earth 1:110m data (public domain) was
  used.

## Station profiles

The logbook can store several station profiles (callsign, QTH, locator,
power, equipment and HamLog API key). Open the manager with
**Tools → Station Profiles…**, and switch profiles quickly from the
drop-down on the toolbar. In the manager you can add, edit, activate and
**delete** profiles (including the last one; `Delete` in the list). You can
also right-click a profile in the toolbar list to delete it. The active
profile supplies its callsign to the operator field of a new QSO and is used
when uploading to HamLog.online.

## Uploading QSOs to HamLog.online

- Sign in to hamlog.online via WWPass and open the agent page (the
  **"Get key…"** button in settings). The key arrives as a
  `hamlogagent://setapikey?apikey=…` link — paste the whole link or just the
  `apikey` value into **Tools → Callsign Lookup Settings… → HamLog.online**.
  There are also **"Check key"** and **"Take key from agent"** buttons (if
  the official HAMLOG Agent is installed and has received a key).
- **File → Upload to HamLog.online…** (or the **"To HamLog"** toolbar
  button) sends the selected QSOs, or the entire logbook if nothing is
  selected.
- Uploading runs in the background in batches of 50; ADIF includes
  `STATION_CALLSIGN` and `MY_GRIDSQUARE` from the active profile. QSOs
  missing required fields are skipped, and a report is shown at the end.

## Import and export

- **File → Import ADIF…** reads `.adi`/`.adif` in UTF-8 and Windows-1251.
  Records without a date or callsign are skipped; exact duplicates are not
  added. If band is missing it is derived from frequency; USB/LSB are mapped
  to SSB and SUBMODE (e.g. FT8) is taken into account.
- **File → Export ADIF…** saves the entire logbook in ADIF 3.1.4.
- **File → Export CSV…** saves the **current selection** (respecting
  filters) to CSV with `;` separator and a UTF-8 BOM so Excel opens Russian
  text correctly.

Make a backup of the database file before important changes.

## Contests and competitions

**Help → Contests and Competitions…** opens a window with upcoming events
and links to contest sites. Contest logging (a separate contest database,
contest QSO form, Cabrillo and contest ADIF export) has been removed — only
the competitions calendar remains.

- **Upcoming contests** are loaded from the QRZ.RU iCalendar feed
  ([qrz.ru/contest](https://www.qrz.ru/contest/)) and refreshed over the
  internet. Date, UTC time, title, bands and modes are shown. The
  **Refresh** button fetches fresh data; without internet the links remain
  available.
- **Calendars and useful sites** open in the browser:
  [QRZ.RU](https://www.qrz.ru/contest/) — Russian and international
  contests, rules and results;
  [WA7BNM Contest Calendar](https://www.contestcalendar.com/) — world
  schedule for 8 days, 5 weeks and 12 months;
  [ARRL Contest Calendar](https://www.arrl.org/contest-calendar);
  [SRR — HF contests](https://srr.ru/sorevnovaniya/radiosvyaz-na-kv/tablitsa-sorevnovanij-po-radiosvyazi-kw/)
  and [VHF/UHF](https://srr.ru/sorevnovaniya/radiosvyaz-na-ukv/tablitsa-sorevnovanij-po-radiosvyazi-n/);
  [contest.run](https://contest.run/) — online results table;
  [CQ WW](https://www.cqww.com/).
- **Calendar subscription.** The
  [qrz-contest.ics](https://www.qrz.ru/contest/qrz-contest.ics) feed can be
  added to Google Calendar, Outlook or a phone as an internet calendar
  (iCalendar) so the schedule is always at hand.

## Keyboard shortcuts

| Keys | Action |
|---|---|
| `Ctrl+N` | focus the New QSO form |
| `Ctrl+E` | edit the selected QSO |
| `Delete` | delete selected QSOs |
| `Ctrl+F` | focus the Search field |
| `Esc` | clear the Search field (when focused) |
| `F5` | refresh the list |
| `Ctrl+T` | statistics |
| `Ctrl+M` | map and distance |
| `Ctrl+I` | import ADIF |
| `Ctrl+Shift+E` | export ADIF |
| `Ctrl+Shift+C` | export CSV |
| `Ctrl+D` | next theme |
| `Ctrl+K` | DX Cluster panel |
| `F1` | quick guide |

## Project structure

```
radio_log.py            — application (UI, database, ADIF, CAT, clusters, …)
auto_update.py          — direct update download, SHA256 check and updater process
i18n.py, i18n/en.json   — language support and English translation catalog
README.md               — this file (English)
README.ru.md            — Russian version
run.bat                 — launch by double-click
radio_log.spec          — PyInstaller build spec
tests/test_radio_log.py — automated tests
propagation/            — HF/VHF propagation forecast generator and report
android_app/            — Android field logbook sources
docs/                   — CAT protocol notes and screenshots
```

## Tests

```bat
python -m unittest discover -s tests -v
```

Tests cover data validation, database operations, ADIF export/import
round-trip, QRZ.RU/HamQTH/HamLog.online response parsing, callsign lookup
settings, QRZ.RU contest calendar parsing, Xiegu/Yaesu/Kenwood CAT responses,
DX cluster parsing and monitoring, UDP/phone sync and GUI startup (including
a mock transceiver).

## Building the EXE (optional)

```bat
pip install pyinstaller pyserial
pyinstaller --noconfirm --clean radio_log.spec
```

`radio_log.spec` already includes `pyserial`, `phone_qso.html` and the
propagation report assets. The resulting file
`Радиолюбительский_журнал_UD6AUO.exe` appears in `dist/` (alongside the
detailed Russian manual `dist/README.md`). The database is created next to
the executable (or pass a custom path with `--db`).
