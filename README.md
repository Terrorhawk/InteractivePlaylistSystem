# Interactive Playlist System

IPS is a self-hosted jukebox for events. Guests request and vote for tracks from YouTube Music. Event managers configure request limits and fallback playlists. A connected IPS player plays the queue, and a TV monitor shows the current track, countdown, artwork and upcoming requests.

## Quick start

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

- **Manage playback.** Open `/<event-slug>/admin`. Use **Event settings** to change request rules or the offline message.
- **Connect a player.** Playback requires a compatible IPS player. Serve IPS over HTTPS with a trusted certificate, preserve the original `Host` header in your reverse proxy, and set `IPS_ADMIN_URL` to the public HTTPS administration URL. In the event's player controls, open **Pair or replace player** and scan its QR code in the player.
- **Add fallback music.** In **Fallback playlists**, add a YouTube Music playlist by URL or ID. IPS uses these tracks when no request is eligible to play. Click **Start queue** when you're ready.
- **Share the event.** Guests open `/<event-slug>/` to search for tracks, request songs and vote on the queue. Open `/<event-slug>/monitor` on a TV to show the current track, countdown and upcoming music.

The monitor shows the artist below the current track. When playback pauses or stops, the artwork and track information are replaced by an idle message and the player status.

## Raspberry Pi displays

Open **Screens** in global management to assign registered Pi displays to an event and manage them remotely. See the [Pi installation and master image instructions](raspberry-pi/README.md). The Pi agent files are included in the Docker image. The Screens page refreshes automatically every 10 seconds (select 5, 10, 30 or 60 seconds). Each device shows its last action: queued, sent, running, succeeded or failed. OS upgrades report progress and reboot only after success. Update the Pi monitor software to receive detailed results; older agents are shown as execution unconfirmed.

## Event appearance

Open **Layout settings** from the event administration block to change the event colors and enable or disable the visitor QR on the monitor. The QR opens the visitor page for that event. Changes to monitor colors, QR visibility and background animation appear automatically. Background animation is disabled by default; enable it per event for animated waves and glow. Keep it disabled for lower Pi CPU usage.

In **Countdown and celebration** under Layout settings, choose annual New Year or a custom start and target date/time for birthdays and other occasions. Set the countdown label, celebration text, optional second line, time zone and display duration. Leave the second line empty to hide it, or use `{year}` for the automatic year. Test on all event monitors with the test/stop buttons; playback continues during live shows too. The lightweight fireworks run locally. The experimental **Original Firework demo** embeds [tinluuVTL/Firework](https://github.com/tinluuVTL/Firework) from its external demo site, requires internet and may be too heavy for a Pi 2. It loads only during the celebration; choose the lightweight option to return to the local effect.

## Other installation options

- **Existing MariaDB:** Create a dedicated database and user. Copy `.env.external-db.example` to `.env`, set the database connection values, and run `docker compose -f compose.external-db.yaml up -d --build`.
- **Portainer:** Build the local image with `docker build -t ips-multisite:0.2.19-alpha1 .`. Use `portainer-stack.yaml` for bundled MariaDB or `portainer-external-db.yaml` for an existing database. Set the corresponding environment variables in the stack.

This is an alpha release intended for testing.
