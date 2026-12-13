# Interactive Playlist System

IPS is a self-hosted jukebox for events. Guests request and vote for tracks from YouTube Music. Event managers configure request limits and fallback playlists. A connected IPS player plays the queue, and a TV monitor shows the current track, countdown, artwork and upcoming requests.

## Docker images and easy updates

Prebuilt server images are published to **GitHub Container Registry** for Intel/AMD and ARM64. Use `compose.registry.external-db.yaml` for an existing MariaDB or `compose.registry.yaml` for a standalone installation. Set `IPS_IMAGE_TAG` to an available image version and keep your existing database and environment settings.

See **[Docker installation and updates](DOCKER.md)** for Synology Container Manager, Debian/Portainer, migration and release publishing. No source uploads or local builds are needed for this installation method. If you already run a newer local alpha than the published image, wait for that version's release rather than downgrading.

## Build from source

1. Download and extract the installation ZIP from [Releases](https://github.com/Terrorhawk/InteractivePlaylistSystem/releases), or clone this repository.
2. Copy `.env.example` to `.env`. Replace the example credentials and set `IPS_ADMIN_URL` to your full administration URL, such as `http://localhost:8044/manage`. Set `IPS_LANGUAGE` to `en` or `nl`.
3. Start IPS with its included MariaDB instance:

   ```sh
   docker compose up -d --build
   ```

## URLs and tasks

Use your site's base URL, for example `https://jukebox.example.com`, followed by the paths below. Replace `summer-party` with your event slug.

| Task | Path | Access |
| --- | --- | --- |
| Open the site's default event | `/` | Visitors; configure the default in site settings |
| Request songs and vote | `/summer-party/` | Visitors |
| Sign in for event management | `/summer-party/login` | Assigned event, site or global administrator |
| Control playback, manage fallback playlists and pair a player | `/summer-party/music` | Event management |
| Create an event / open existing event management | `/summer-party/admin` | Site/global administrator to create; existing events redirect to playback controls |
| Change event rules and offline message | `/summer-party/settings` | Event management |
| Change colors, monitor QR and New Year settings; test on monitors | `/summer-party/layout` | Event management |
| Show the TV/monitor view | `/summer-party/monitor` | Public display |
| Choose the site's default event | `/site/settings` | Site/global administrator |
| Sign in for site management | `/site/login` | Site/global administrator |
| Check server health and installed version | `/health` | Public status endpoint on a configured hostname |

**Global administration uses the exact URL configured in `IPS_ADMIN_URL`.** For example, with `IPS_ADMIN_URL=https://admin.example.com/manage`:

| Task | URL |
| --- | --- |
| Manage sites, events, users and access rights | `https://admin.example.com/manage` |
| Sign in as global administrator | `https://admin.example.com/manage/login` |
| Assign and manage Raspberry Pi displays | `https://admin.example.com/manage?tab=screens` |

Both the hostname (including any port) and the configured administration path must match. `/manage` on another hostname can return 404. If you choose a different administration path, replace `/manage` in these examples.

## Set up your first event

1. **Create a site.** Sign in at `IPS_ADMIN_URL` with the global administrator account from your `.env`. In **Sites**, choose a site name and add the hostname people will use to reach it. For a local test, enter `localhost`. For a hosted setup, enter a hostname such as `jukebox.example.com` without a scheme, port or path. A site can host multiple events.
2. **Choose an event URL.** On the site's hostname, open `/<event-slug>/admin`. For example, open `http://localhost:8044/summer-party/admin` to create an event with the slug `summer-party`. Sign in there if prompted. Use lowercase letters, numbers and hyphens for the slug.
3. **Create the event.** Enter the display name, review the request and voting rules, tick **Create this new event**, then click **Create event**. Repeat with a different slug to create another event on the same site.

A global or site administrator can choose a default event at `/site/settings` on the site's hostname. Visitors who open the hostname directly then go straight to that event. In global administration, use **Users** and **Access rights** to give someone access to a specific site or event.

## Run the jukebox

- **Manage playback.** Open `/<event-slug>/admin`. Use **Event settings** to change request rules. Under **Layout settings → Monitor**, customize the offline and live show messages; leave either empty for its translated default. The existing offline message is retained and also applies to the visitor page.
- **Connect a player.** Playback requires a compatible IPS player. Serve IPS over HTTPS with a trusted certificate, preserve the original `Host` header in your reverse proxy, and set `IPS_ADMIN_URL` to the public HTTPS administration URL. In the event's player controls, open **Pair or replace player** and scan its QR code in the player.
- **Add fallback music.** In **Fallback playlists**, add a YouTube Music playlist by URL or ID. IPS uses these tracks when no request is eligible to play. Click **Start queue** when you're ready.
- **Share the event.** Guests open `/<event-slug>/` to search for tracks, request songs and vote on the queue. Open `/<event-slug>/monitor` on a TV to show the current track, countdown and upcoming music.

The monitor shows the artist below the current track. When playback pauses or stops, the artwork and track information are replaced by an idle message and the player status. During a recognized crossfade, the monitor briefly retains the last confirmed track and shows a transition label until the next track is confirmed. A failed or prolonged transition does not retain the old track indefinitely.

## Raspberry Pi displays

Open **Screens** in global management to assign registered Pi displays to an event and manage them remotely. See the [Pi installation and master image instructions](raspberry-pi/README.md). The Pi agent files are included in the Docker image. The Screens page refreshes automatically every 10 seconds (select 5, 10, 30 or 60 seconds). Each device shows its last action: queued, sent, running, succeeded or failed. OS upgrades report progress and reboot only after success. Update the Pi monitor software to receive detailed results; older agents are shown as execution unconfirmed.

## Event appearance

Open **Layout settings** from the event administration block to change the event colors and enable or disable the visitor QR on the monitor. The QR opens the visitor page for that event. Changes to monitor colors, QR visibility and background animation appear automatically. The decorative waveform background has three modes: Static (default), Slowly move right, and Color changes only. All modes use a two-tone gradient from Monitor glow and Secondary waveform color under Colors. Color mode keeps the waveform in place and slowly swaps those colors. Changes to both colors apply live, including during rightward movement. Set movement speed (10–300 seconds per loop) and color speed (4–120 seconds per full cycle) separately under Monitor. Higher values are slower; defaults remain 75 and 24 seconds. The background does not follow the music. Effects pause in hidden tabs and during celebrations; reduced-motion preferences disable animation. Use Static for the lowest rendering load on a Pi.

In **Countdown and celebration** under Layout settings, choose annual New Year or a custom start and target date/time for birthdays and other occasions. Set the countdown label, celebration text, optional second line, time zone and display duration. Leave the second line empty to hide it, or use `{year}` for the automatic year. Test on all event monitors with the test/stop buttons; playback continues during live shows too. The lightweight fireworks run locally. The experimental **Rockets** effect also runs locally, with no external iframe. Use the effect selection cards in Layout settings. The selected effect opens automatically, with controls grouped into Size, Sparks, Rhythm, and Performance. Tune explosion size (50–250%) for both effects and rocket size (50–250%) for Rockets, separately from render resolution. Spark size (50–300%) controls the spark thickness/diameter independently of explosion spread. Spark brightness (50–250%) keeps sparks opaque longer at higher values, while still fading out at the end. Frame rate, spark counts, concurrent rockets and launch interval remain adjustable. The monitor test uses the values currently entered in the form; save them to keep them for scheduled celebrations. Pi performance still needs testing on your device.

## Other installation options

- **Existing MariaDB:** Create a dedicated database and user. Copy `.env.external-db.example` to `.env`, set the database connection values, and run `docker compose -f compose.external-db.yaml up -d --build`.
- **Portainer:** Build the local image with `docker build -t ips-multisite:0.2.21-alpha4 .`. Use `portainer-stack.yaml` for bundled MariaDB or `portainer-external-db.yaml` for an existing database. Set the corresponding environment variables in the stack.

This is an alpha release intended for testing.

## Development and verification

See [server structure, tests and rollback](REFACTORING.md) for the module boundaries and validation commands. Run `python -m unittest discover -s tests -p "test_*.py"` from this directory after installing `requirements.txt`. Node.js enables the frontend checks; MariaDB integration requires a separately configured disposable test server.

See [CHANGELOG.md](CHANGELOG.md) for changes since the 0.2.12 Alpha2 release and [the current release notes](RELEASE-NOTES-0.2.21-alpha4.md) for update instructions.

### Offline message formatting

Under **Layout settings → Monitor**, Enter adds a line break and an empty line creates spacing. Supported formatting: `<b>`/`<strong>`, `<i>`/`<em>`, `<u>`, `<br>`, `<hr>`, `<p>`, `<span style="color:#ffcc55">text</span>` and `<font color="red">text</font>`. Color accepts a named color or a 3/6-digit hex value. Other HTML and attributes are not enabled. The same formatting is used on the visitor page and monitor.

```html
<b>Tonight</b>

20:00 – Doors open
<hr>
<span style="color:#ffcc55">21:00 – Live show</span>
```

### Screen messages / narrowcasting

Open **Management → Screen messages**, or `/<event>/messages`. Management tiles and player controls are separate sections on the music page.

1. Click **New message**. Edit its title, text, colors and image in the modal. Select text and use the formatting buttons; Enter and blank lines work too. The 16:9 preview shows the result.
2. Upload a JPG, PNG or WebP (up to 2 MB), or enter an HTTPS image link. SVG uploads are not supported. An image-only message is also possible. Save the message.
3. Set a schedule: for example, every **10 minutes** for **60 seconds**. Enable messages and save. Messages rotate in list order; disabled messages are skipped.
4. Use **Test on monitors** to show a saved message for 30 seconds; **Stop test** cancels it. Save new edits before testing.

The interval runs from the start of one message to the next. The first message appears after one interval. Monitors use server time; after a message they return automatically to the music screen. Music playback is unaffected. By default messages also appear during live shows and are hidden while the jukebox is offline; both options are configurable. Countdown and celebration take priority.

Uploads are stored in a new database table, not a local Docker folder. No extra volume is needed; database backups include uploaded images. The server creates this table automatically and widens the MariaDB settings column to LONGTEXT once when required. Keep a database backup before upgrading and allow the same startup schema permissions used by earlier versions. Image bytes are served separately and cached; polling includes only the current or next message. This first version supports up to 20 messages per event, a 1–1440 minute interval and a 5–600 second duration shorter than the interval. External image availability remains dependent on its host.

### Installing a new Pi display from the server

Open the global administration **Screens** tab and click **Installation help**. The modal explains OS/SSH preparation, provides a copyable command using the current server URL, and covers rebooting and event assignment. Change the base URL if the Pi needs a different reachable address. The command downloads `/api/monitor/v1/software/install.sh` into a fresh temporary directory and runs it against that server; it uses the installer shipped by the installed server release. A separate link downloads the script for inspection.

Screen messages can have optional Visible from / Visible until date and time boundaries. Blank boundaries are unlimited. Dates control eligibility within the normal rotation, not permanent display. The editor shows the timezone and saved cards show their date window. Manual tests ignore these date limits; automatic messages stop at their end boundary.

### Temporary database outages

Temporary MariaDB connection/shutdown errors return HTTP 503 with Retry-After: 5. Pages show a connection message and automatically check readiness before navigating back with GET; write operations are not automatically replayed or reported as confirmed. Already open monitors retain their last received state while polling fails; new requests/votes cannot be confirmed until storage returns. Actual playback fallback remains the responsibility of the player.

The web application can start while MariaDB is unavailable and retries schema initialization on a later request. Per-worker connection attempts are limited during an outage; connection/read/write timeouts are 3/5/5 seconds. Cleanup failures on broken connections do not replace the error response. An outage produces a warning and recovery message rather than repeated connection tracebacks. Invalid credentials and SQL/schema errors remain genuine errors.

`/health` is database readiness (503 during a storage outage). `/health/live` is application liveness and does not require the database; use it for an external watchdog that should not restart the container merely because a scheduled database backup is running. The public monitor clock and allowlisted Pi software downloads also remain available without a database connection. Moving MariaDB later still uses the existing IPS_DB_HOST/PORT/NAME/USER/PASSWORD environment settings.

### Database migration (0.2.21-alpha4)

Version 0.2.21-alpha4 uses relational runtime tables with automatic migration from the whole-event JSON payload. See [storage migration and rollback](STORAGE-MIGRATION.md). Do not run old and migrated servers against the same database.
