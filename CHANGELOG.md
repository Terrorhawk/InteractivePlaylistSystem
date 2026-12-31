# Changes since 0.2.12 Alpha2

This covers the changes after the GitHub release named **Interactive Playlist System 0.2.12 Alpha2**, through **0.2.21-alpha10**. That earlier release uses the tag `v0.2.12-alpha1`.

## 0.2.21-alpha10

- Show larger, bold queue positions in the event accent color on the full-screen monitor.

## 0.2.21-alpha9

- Show artist and track duration for requests and upcoming fallback songs on the voting page. The monitor and voting page use the same track metadata.

## 0.2.21-alpha8

- Load only the runtime data needed for each request. Monitor previews read a bounded fallback window and player syncs reuse a matching configuration version.
- Store fixed player, track, command, device and event-rule fields in typed database columns.
- Migrate active schema 4 state to schema 5. Verify the imported data before deleting obsolete runtime rows and historical payloads.
- Skip migration at startup once schema 5 has committed. Batch fallback previews and playback metadata, maintain fallback totals on writes, and use indexed vote checks for visible requests.

## 0.2.21-alpha7

- Reduce boot-partition writes. Flush changed state and keep a recovery copy; restore an empty state from the copy.
- Persist an enrollment secret before registration so a lost response can be retried safely. Generate independent device IDs for new installations.
- Add SSH help and a registration tool for moving hosts and controlled recovery.
- Apply 720p60 in Openbox when supported, with a persistent display-mode override. Keep FKMS and CPU settings unchanged.

## 0.2.21-alpha6

- Fix NetworkManager profile creation with the RAM overlay. Migrate existing profiles to a real keyfile directory and persist a separate boot copy restored before NetworkManager starts. Recreate missing centrally managed profiles.

## 0.2.21-alpha5

- Fix Pi state migration to FAT without preserving ownership.
- Synchronize Wi-Fi profiles over HTTPS independently of the admin URL. Preserve each event domain for monitor links.

## 0.2.21-alpha4

- Adds a tmpfs root overlay to the Pi image while keeping device identity, enrollment, Wi-Fi profiles, update state and monitor URL on the writable boot partition. OS and agent updates show an on-screen status notice and use a staged reboot sequence that re-enables and verifies the overlay; master-image preparation clears persistent credentials.
- Improves offline Raspberry Pi onboarding: uses an open setup hotspot with a six-digit code shown only on the Pi screen, redirects captive HTTP traffic to the portal, hides the port from setup instructions, and refreshes nearby Wi-Fi networks automatically. Removes the captive redirect after a network connection succeeds and logs setup connection outcomes.
- Migrates event runtime JSON into indexed relational tables while retaining player contracts, tokens and command IDs. Original JSON is kept as a historical migration copy.
- Writes only changed runtime rows; unchanged status polls skip serialization and durable writes, and read without an event write lock. Optimistic revision checks protect against stale GET side effects.
- Adds automatic, resumable per-event schema-4 migration, metadata deduplication and case-sensitive identifiers. See [migration/rollback instructions](STORAGE-MIGRATION.md).

## 0.2.21-alpha3

- Published prebuilt AMD64 and ARM64 Docker images through GitHub Container Registry, with registry Compose files and Synology/Portainer installation and update instructions.
- Refined Wi-Fi profile cards with aligned fields, grouped options and separate save/delete actions; narrow layouts stack the controls.
- Fixed monitor crossover handling: the short transition grace starts when the gap is first observed. Delayed updates show a playback-status refresh instead of a false idle message. Explicit pause/stop still clears the track.
- Added recovery from temporary MariaDB outages, including startup during downtime, bounded timeouts, retry backoff and automatic recovery pages. Failed writes are not replayed or shown as confirmed.
- Added `/health/live` as a database-independent liveness endpoint; `/health` remains database readiness. Public monitor time and Pi software downloads remain accessible during database outages.
- Includes all 0.2.21 screen-message, management, Wi-Fi and Pi boot-screen changes from alpha1/alpha2.

## 0.2.21-alpha2

- Added optional start/end date and time to screen messages. Empty boundaries mean no date limit; messages still participate in the configured rotation. The message editor shows the timezone and overview cards show the saved period. Expiry cuts off an active message at its exact end time.
- Fixed spacing between message-card action buttons.
- Replaced management links with icon tiles, moved Screen messages into Management, separated player controls, and improved admin queue titles and grouped voting buttons.
- Added Screens installation help with an editable server URL and a copyable command that downloads the current server installer into a fresh temporary directory.
- Included the latest shared Pi installer, agent and launcher: central known Wi-Fi profile management and Plymouth boot artwork/theme with a boot-progress bar. All theme and artwork files are included in both the package and software-download allowlist.

## 0.2.21-alpha1

- Added per-event screen messages (narrowcasting), with a modal editor, basic text formatting, colors and a 16:9 preview.
- Upload JPG/PNG/WebP images up to 2 MB, or provide an HTTPS image link. Uploaded images are stored in the database and served separately with immutable caching.
- Rotate up to 20 messages with configurable interval and display duration. The interval is measured start-to-start and the first scheduled message appears after one interval.
- Monitors use the shared server clock, pre-load the next image and return automatically to the music screen. Playback continues; countdown/celebration has priority.
- Added live-show/offline visibility options and per-message 30-second test/stop controls.
- Startup creates the image table and widens MariaDB event settings to LONGTEXT when necessary. Back up the database before upgrading.

## 0.2.20-alpha5

- Added a confirmed shutdown action to the Pi management page. The updated Pi worker schedules a graceful power-off after 15 seconds and reports that it has been scheduled.
- Waveform movement and color effects pause when playback is paused or stopped and resume when music returns. Recognized crossovers remain active.
- Included the current Pi software payload and all alpha4 offline-message formatting and alpha3 playback-recovery fixes.

## 0.2.20-alpha4

- Offline messages now preserve Enter and blank lines on both the visitor page and monitor.
- Added restricted HTML formatting: bold, italic, underline, paragraphs, line breaks, horizontal rules and text colors. Supported colors are named colors or 3/6-digit hex values; scripts, URLs and extra attributes are not enabled.
- Initial rendering and live updates use the same server-sanitized notice. A single content block keeps formatted notices centered correctly.
- Added formatting guidance in Dutch and English and included all alpha3 playback-recovery fixes.

## 0.2.20-alpha3

- Fixed a missing `IDENTIFIER` import in playback recovery. A `stalled` or `not-started` observation could raise `NameError`, turn sync into HTTP 500 and prevent current-track/status updates from being persisted, even though a player had already started music.
- Added regression coverage for restarting after an eight-hour simulated stop, both recovery kinds, retry idempotency, invalid fault IDs, a healthy restart and preservation of an explicit stop.
- No database schema, iOS addon or Pi agent behavior changes.

## 0.2.20-alpha2

- Waveforms now use both Monitor glow and Secondary waveform color in every mode, including rightward movement. Color-only mode fades between the two-tone gradient and its reversed colors.
- Added separate per-event controls for rightward movement speed (10Ã¢â‚¬â€œ300 seconds per loop) and color changes (4Ã¢â‚¬â€œ120 seconds per cycle). Higher values mean slower animation; open monitors receive changes automatically.
- Moved the existing custom offline message to Layout settings Ã¢â€ â€™ Monitor and added a custom liveshow message. Leaving either field empty restores its translated default. The existing offline message remains shared with the visitor page.
- Retained the current Pi agent and complete installer payload.

## 0.2.20-alpha1

- Replaced the monitor background with decorative audio-style waveforms. Choose Static, Slowly move right, or Color changes only; the secondary color is configurable per event. No audio input is required.
- Background effects respect reduced-motion preferences and pause in hidden tabs and during celebrations. Actual Pi load still needs testing.
- Fixed the monitor briefly showing an idle message during crossfades. The last confirmed title and artwork remain visible during a short recognized transition. Real pause/stop states and prolonged failures are still shown.
- Included the latest Raspberry Pi agent and installer: a network startup grace period avoids starting the setup hotspot while a saved connection is still connecting; boot/service optimizations reduce unnecessary appliance work.

## 0.2.19 alpha1Ã¢â‚¬â€œalpha4

- Added artist names on the monitor, including fallback metadata recovery. Paused/stopped playback clears artwork and track information and shows the appropriate idle status.
- Made the second celebration text line editable, with optional automatic year substitution.
- Added device removal from Screens, server-clock synchronization for monitor timing, and 15-second reboot scheduling.
- Replaced the external experimental fireworks demo with local Rockets. Both fireworks effects have event-specific frame rate, resolution, spark counts, launch interval and resource limits.
- Added separate explosion/rocket size, spark size and spark brightness controls. Fixed saving settings during a running monitor test so the new values take effect without restarting its countdown.
- Redesigned Layout settings with section navigation, effect cards, clear open/close controls, grouped settings and improved mobile presentation.
- Refactored the server into configuration, storage, authorization, playback and route modules; consolidated shared styling/scripts and translations. Existing routes, database schema and player contracts were retained.
- Fixed Pi SSH-password regeneration after enrollment and made the legacy updater use the complete installer.

## 0.2.18 alpha1Ã¢â‚¬â€œalpha2

- Added custom countdown start/target dates and celebration greetings for birthdays and other occasions.
- Added automatic Screens refresh with selectable intervals and queued/sent/running/succeeded/failed action status.
- Added durable Pi background jobs and progress reporting for OS/software updates, including agent restarts. OS upgrades reboot only after success.
- Added the per-event monitor background animation option and countdown/form refinements.

## 0.2.17 alpha1Ã¢â‚¬â€œalpha2

- Added full-screen monitor wave backgrounds, followed by lighter static/animated behavior for slower displays.
- Reduced fireworks load, retaining alternating single/double bursts.
- Added NTP/time synchronization to the Pi installer and documented task URLs and the configurable global administration URL.

## 0.2.16-alpha1

- Added the annual New Year countdown and celebration view, configurable start time, label, timezone and duration.
- Added monitor test/stop controls. Countdown and celebration also work during live shows.
- Improved the Raspberry Pi kiosk installation/master-image setup.

## 0.2.15-alpha1

- Added global Raspberry Pi display management: enrollment, device details, event assignment and remote administration.
- Improved device cards, model identification, compact actions and last-seen presentation.

## 0.2.14-alpha1

- Added fallback playlist information popovers with track count, total duration and playlist URL.

## 0.2.13-alpha1

- Reduced recurring status traffic by excluding full fallback playlists from polling responses while retaining compact previews and summary information.

## Updating

- Back up and retain `.env`, the existing database and its volume. No new database migration or iOS-player update is required for 0.2.20-alpha2.
- Replace the server source with the complete ZIP and rebuild the container using your existing Compose configuration.
- Reload all open `/monitor` pages, including those on Raspberry Pi devices, to load the new JavaScript.
- Update Pi monitor software from Screens to receive agent/installer changes. Review the Pi installation instructions before applying appliance changes.
- Physical-device playback, crossfade sound quality and the new background effects still need testing on the target installation.
