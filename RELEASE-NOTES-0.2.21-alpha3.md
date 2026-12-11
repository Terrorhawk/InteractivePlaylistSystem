# Interactive Playlist System 0.2.21-alpha3

This prerelease includes all 0.2.21 changes since the published 0.2.20-alpha5 release.

## Screen messages and management

- Create and edit formatted screen messages in a modal, including uploaded JPG/PNG/WebP images or HTTPS image links, colors and a 16:9 preview.
- Rotate messages at a configurable interval and duration; test them on monitors. Optional start/end dates control automatic eligibility. Empty boundaries mean no date limit.
- Countdown/celebration takes priority; music continues during messages. Live-show and offline visibility are configurable.
- Management uses icon tiles with Screen messages as a separate task. Player controls are separate. Queue titles have more room and vote/admin actions are grouped.
- Screens includes installation help with the current server's installer command.

## Wi-Fi and Raspberry Pi displays

- Centrally managed known Wi-Fi profiles synchronize over HTTPS to enrolled devices once they can reach the server. An active profile is changed only after it is no longer in use.
- Improved Wi-Fi forms with aligned fields, grouped options, clear save/delete areas and responsive stacking.
- Includes the current agent, launcher, installer and full Plymouth boot-screen artwork/theme payload.
- Update Pi software from **Screens**, wait for completion and reboot to apply boot changes. No iOS/player application update is required.

## Playback and database recovery

- Monitor transition grace starts at the first non-playing observation during a confirmed crossover. After the grace expires, delayed updates show a status-refresh message instead of briefly claiming nothing is playing. Explicit pause/stop remains visible and clears the artwork.
- Temporary MariaDB connection failures return a clear HTTP 503 response with bounded retries. Recovery pages automatically return once the database is reachable. The web application can start while MariaDB is unavailable.
- Broken connection cleanup no longer replaces the outage response. Writes are never automatically replayed or reported as confirmed when their outcome is unknown.
- `/health` checks database readiness; `/health/live` checks application liveness without the database. Public monitor time and allowlisted Pi software downloads remain available during storage outages. Existing monitors retain their last received state while polling fails.

## Docker installation and updates

Public image for **linux/amd64** and **linux/arm64**:

```text
ghcr.io/terrorhawk/interactiveplaylistsystem:0.2.21-alpha3
```

Keep the existing `.env`, especially `IPS_SECRET_KEY`, the database connection, language and administration URL. Set `IPS_IMAGE_TAG=0.2.21-alpha3` and use `compose.registry.external-db.yaml` for the existing MariaDB:

```sh
docker compose -f compose.registry.external-db.yaml pull web
docker compose -f compose.registry.external-db.yaml up -d --no-deps web
```

For standalone installations use `compose.registry.yaml`; keep the same project name and database volume. Portainer can use these registry Compose files directly with stack environment variables. See [DOCKER.md](DOCKER.md) for Synology/Portainer migration and update instructions. Source builds remain supported.

Back up the database before upgrading. Startup creates the message-image and Wi-Fi tables and widens event settings to LONGTEXT when required. Do not delete database volumes. Refresh open management and monitor pages after updating.

## Verification

Automated source/package tests cover screen messages, frontend rendering, Pi jobs, crossovers and injected database disconnect/query/write/commit/cleanup failures. GitHub publication runs Python 3.12 tests and a non-root Docker application/Pi-version smoke test before publishing both architectures. MariaDB integration and real Pi boot/Wi-Fi/playback still require installation testing; no production server or Pi is automatically updated by this release.
