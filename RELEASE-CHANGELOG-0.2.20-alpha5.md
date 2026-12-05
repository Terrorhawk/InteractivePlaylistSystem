# Interactive Playlist System 0.2.20-alpha5

Changes since the last published release, [0.2.20-alpha1](https://github.com/Terrorhawk/InteractivePlaylistSystem/releases/tag/v0.2.20-alpha1).

## Monitor and layout

- Both configured waveform colors are now used in every background mode, including rightward movement.
- Added separate controls for movement speed and color-change speed under **Layout settings → Monitor**. Changes reach open monitors automatically.
- Waveform movement and color effects pause when the player is paused or stopped and resume with playback. Recognized track crossovers continue animating.
- Added editable offline and liveshow messages under **Layout settings → Monitor**. Existing offline messages are preserved and remain shared with the visitor page.
- Offline messages support Enter, blank lines and limited HTML: bold, italic, underline, paragraphs, line breaks, horizontal rules and text colors. Initial page rendering and live updates use the same sanitized formatting.
- Added Dutch and English guidance for these settings.

## Playback recovery

- Fixed a missing import that could cause HTTP 500 when a player reported `stalled` or `not-started`. This could prevent current-track and status updates from being saved even when music had started.
- Added regression coverage for recovery after a simulated eight-hour stop, retry idempotency, invalid fault IDs, normal restart and preserving an explicit stop.

## Raspberry Pi management

- Added **Shut down Pi** to the management actions, with an explicit confirmation checkbox.
- The updated Pi worker schedules graceful shutdown after 15 seconds and reports that scheduling succeeded.
- Included the current Pi agent and complete installer payload.

## Updating

1. Keep your existing `.env`, database and volumes.
2. Extract the complete build and rebuild the application container:

```sh
docker compose up -d --build
# Existing external MariaDB:
docker compose -f compose.external-db.yaml up -d --build
```

3. Fully reload management, visitor and monitor pages once after updating.
4. **Update the Pi monitor software from Screens before using the shutdown action.** Wait for the update to finish and the Pi to reconnect.

No database schema migration or iOS update is required. The shutdown status confirms scheduling, not completed power-off. A shut-down Pi must be powered on locally to reconnect.

## Validation

The extracted alpha5 package passed 113 tests; 2 MariaDB tests were skipped (115 total). Pi commands were simulated; Docker/MariaDB and real hardware remain deployment-environment checks.

Release tag: `v0.2.20-alpha5`. Build and SHA256 are available under `dist/` in the repository. This document covers released alpha5 functionality; narrowcasting is planned for 0.2.21.
