# Changes since 0.2.12 Alpha2

This covers the changes after the GitHub release named **Interactive Playlist System 0.2.12 Alpha2**, through **0.2.20-alpha1**. That earlier release uses the tag `v0.2.12-alpha1`.

## 0.2.20-alpha1

- Replaced the monitor background with decorative audio-style waveforms. Choose Static, Slowly move right, or Color changes only; the secondary color is configurable per event. No audio input is required.
- Background effects respect reduced-motion preferences and pause in hidden tabs and during celebrations. Actual Pi load still needs testing.
- Fixed the monitor briefly showing an idle message during crossfades. The last confirmed title and artwork remain visible during a short recognized transition. Real pause/stop states and prolonged failures are still shown.
- Included the latest Raspberry Pi agent and installer: a network startup grace period avoids starting the setup hotspot while a saved connection is still connecting; boot/service optimizations reduce unnecessary appliance work.

## 0.2.19 alpha1–alpha4

- Added artist names on the monitor, including fallback metadata recovery. Paused/stopped playback clears artwork and track information and shows the appropriate idle status.
- Made the second celebration text line editable, with optional automatic year substitution.
- Added device removal from Screens, server-clock synchronization for monitor timing, and 15-second reboot scheduling.
- Replaced the external experimental fireworks demo with local Rockets. Both fireworks effects have event-specific frame rate, resolution, spark counts, launch interval and resource limits.
- Added separate explosion/rocket size, spark size and spark brightness controls. Fixed saving settings during a running monitor test so the new values take effect without restarting its countdown.
- Redesigned Layout settings with section navigation, effect cards, clear open/close controls, grouped settings and improved mobile presentation.
- Refactored the server into configuration, storage, authorization, playback and route modules; consolidated shared styling/scripts and translations. Existing routes, database schema and player contracts were retained.
- Fixed Pi SSH-password regeneration after enrollment and made the legacy updater use the complete installer.

## 0.2.18 alpha1–alpha2

- Added custom countdown start/target dates and celebration greetings for birthdays and other occasions.
- Added automatic Screens refresh with selectable intervals and queued/sent/running/succeeded/failed action status.
- Added durable Pi background jobs and progress reporting for OS/software updates, including agent restarts. OS upgrades reboot only after success.
- Added the per-event monitor background animation option and countdown/form refinements.

## 0.2.17 alpha1–alpha2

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

- Back up and retain `.env`, the existing database and its volume. No new database migration or iOS-player update is required for 0.2.20-alpha1.
- Replace the server source with the complete ZIP and rebuild the container using your existing Compose configuration.
- Reload all open `/monitor` pages, including those on Raspberry Pi devices, to load the new JavaScript.
- Update Pi monitor software from Screens to receive agent/installer changes. Review the Pi installation instructions before applying appliance changes.
- Physical-device playback, crossfade sound quality and the new background effects still need testing on the target installation.
