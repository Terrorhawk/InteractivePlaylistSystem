# 0.2.20-alpha1

This build includes the monitor crossfade-display fix, decorative waveform backgrounds (static/rightward/color-only), the latest Pi agent/installer and all preceding alpha changes. See [CHANGELOG.md](CHANGELOG.md) for the complete changes since 0.2.12 Alpha2.

## Install/update

Retain the existing `.env`, database and volumes. Extract the complete build and rebuild:

```sh
docker compose up -d --build
# Existing external MariaDB:
docker compose -f compose.external-db.yaml up -d --build
```

Reload already open monitor tabs, including those on Pi displays. Choose the waveform mode under Layout settings → Monitor; the secondary waveform color is under Colors. Static remains the default. Existing events with animation enabled map to rightward movement.

Update monitor software from Screens to receive the Pi agent/installer changes. This release adds no schema migration or iOS app changes. Physical Pi performance and audible crossfades require target-device checks. Local validation uses automated tests, rendered JavaScript, synthetic playback transitions and release-content checks; Docker/MariaDB require their own available test environment.
