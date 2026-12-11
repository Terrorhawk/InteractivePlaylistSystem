# Interactive Playlist System

IPS is a self-hosted jukebox for events. Guests request and vote for tracks from YouTube Music. Event managers configure request limits and fallback playlists. A connected IPS player plays the queue, and a TV monitor shows the current track, countdown, artwork and upcoming requests.

## Docker images and easy updates

Prebuilt server images are published to **GitHub Container Registry** for Intel/AMD and ARM64. Use `compose.registry.external-db.yaml` for an existing MariaDB or `compose.registry.yaml` for a standalone installation. Set `IPS_IMAGE_TAG` to a published version and keep your existing database and environment settings.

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
- **Portainer:** Build the local image with `docker build -t ips-multisite:0.2.20-alpha5 .`. Use `portainer-stack.yaml` for bundled MariaDB or `portainer-external-db.yaml` for an existing database. Set the corresponding environment variables in the stack.

This is an alpha release intended for testing.

## Development and verification

See [server structure, tests and rollback](REFACTORING.md) for the module boundaries and validation commands. Run `python -m unittest discover -s tests -p "test_*.py"` from this directory after installing `requirements.txt`. Node.js enables the frontend checks; MariaDB integration requires a separately configured disposable test server.

See [CHANGELOG.md](CHANGELOG.md) for changes since the 0.2.12 Alpha2 release and [the current release notes](RELEASE-NOTES-0.2.20-alpha5.md) for update instructions.

### Offline message formatting

Under **Layout settings → Monitor**, Enter adds a line break and an empty line creates spacing. Supported formatting: `<b>`/`<strong>`, `<i>`/`<em>`, `<u>`, `<br>`, `<hr>`, `<p>`, `<span style="color:#ffcc55">text</span>` and `<font color="red">text</font>`. Color accepts a named color or a 3/6-digit hex value. Other HTML and attributes are not enabled. The same formatting is used on the visitor page and monitor.

```html
<b>Tonight</b>

20:00 – Doors open
<hr>
<span style="color:#ffcc55">21:00 – Live show</span>
```
