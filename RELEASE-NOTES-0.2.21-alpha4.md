# Interactive Playlist System 0.2.21-alpha4

## Database

- Automatic schema-4 migration from whole-event JSON to indexed relational runtime tables. Tracks are shared through references; playlists, fallback order, requests, votes, history, player state and commands have separate rows.
- Unchanged status polls skip collection serialization and durable writes, and read without an event write lock. Changes update only affected rows. Snapshot/revision checks prevent stale monitor updates from overwriting newer player actions.
- Per-event migration is transactional and resumable. Tokens, command identities, reservations, owners and order are retained. The original JSON remains a historical migration copy, not a live rollback database.
- Case-sensitive video/playlist IDs and existing event-column collations are preserved, including databases moved to a server with different defaults.

## Raspberry Pi

- Includes the current installer, agent, launcher, job worker, setup page and complete boot-screen payload, plus `overlay_update.py` and `restore_state.py`.
- The installer enables a RAM overlay for root; device identity, enrollment, Wi-Fi profiles, update state and last monitor URL persist on the writable boot partition. Hostname and the IPS password hash are restored at boot.
- Staged OS/agent updates show a notice and verify the overlay after restarting before reporting completion. Keep power connected: an update may reboot more than once. Failed verification leaves a visible recovery error.
- Offline onboarding uses an open setup hotspot, a six-digit code shown on the Pi, captive HTTP redirection and automatic network-list refresh. The hotspot/redirect stops after connecting.

## Update an existing Portainer stack

1. Stop **all old IPS containers** using the same database. Take a consistent MariaDB backup and retain the current stack configuration/environment.
2. Open **Stacks → your IPS stack → Editor**. Replace only the web image:

   ```yaml
   image: ghcr.io/terrorhawk/interactiveplaylistsystem:0.2.21-alpha4
   ```

   There must be no `build:` entry. Keep ports, database connection, `IPS_SECRET_KEY`, administrator URL and other environment values. If the image uses `${IPS_IMAGE_TAG}`, change that environment variable to `0.2.21-alpha4` instead.
3. Choose **Update the stack**, enabling **Re-pull image and redeploy** if offered. Do not remove database volumes or create a second IPS instance against the same database.
4. Startup migrates the database automatically. Check logs, `/health` and the footer version. Reload management/monitor pages.
5. In **Global administration → Screens**, update Pi monitor software. Wait for each update/reboot sequence to finish; check the resulting version/status. Physical boot, network and overlay behavior still require testing on the target Pi.

See [STORAGE-MIGRATION.md](STORAGE-MIGRATION.md) for migration/rollback details and [DOCKER.md](DOCKER.md) for Synology/Portainer installation. **After migration, reverting only the Docker image is insufficient: restore the pre-upgrade database backup with the matching old application.**

No live server or Pi is automatically updated by publishing this image. The iOS/player application protocol is unchanged.
