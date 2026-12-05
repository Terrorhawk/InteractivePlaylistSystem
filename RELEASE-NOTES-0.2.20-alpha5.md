# 0.2.20-alpha5

- **Pi management:** Added **Shut down Pi**, with an explicit confirmation checkbox. The Pi schedules a graceful shutdown after 15 seconds. The action status confirms scheduling, not proof of completed power-off.
- **Monitor:** Waveform movement and color animation pause with paused/stopped playback and resume automatically. Recognized crossovers continue animating.
- Retains alpha4 offline HTML formatting and the alpha3 playback-recovery correction.

## Install/update

Keep your existing `.env`, database and volumes. Extract the complete build and rebuild:

```sh
docker compose up -d --build
# Existing external MariaDB:
docker compose -f compose.external-db.yaml up -d --build
```

For Portainer, build `ips-multisite:0.2.20-alpha5` with the included Dockerfile and update the application image in your stack. Fully reload open management and monitor pages.

**Update the Pi monitor software from Screens before using the shutdown action**, so its worker supports the new command. Wait for the software update to finish and the Pi to reconnect. The shutdown action is under Management actions and requires confirmation. After shutdown the Pi must be powered on locally to reconnect.

No database schema migration or iOS update is required. Automated tests simulate Pi commands; no physical Pi was shut down. Docker/MariaDB and real hardware remain deployment-environment checks.
