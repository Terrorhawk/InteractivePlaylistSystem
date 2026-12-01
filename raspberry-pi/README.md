# IPS Raspberry Pi monitor image

The image contains no device ID, enrollment token, Wi-Fi password, or SSH password. Use the same clean base image on every Pi. Before cloning/finalizing the image, clear both machine-ID locations (`/etc/machine-id` and `/var/lib/dbus/machine-id`) and remove `/var/lib/ips-monitor/`. On first boot systemd/agent creates a unique machine ID, generates a unique four-word SSH password, and enrolls when the server is reachable. Each device then appears in the global admin **Schermen** tab.

## Install

Use Raspberry Pi OS Lite. Copy this directory onto the Pi and run `sudo ./install.sh https://your-ips-host.example`. The user is `ips` with sudo rights; the generated password is shown on that device’s admin tile. The admin can rotate it. Kiosk starts when a graphical session/display manager is available.

If no network is available, the agent starts its temporary `IPS-Setup-xxxx` Wi-Fi AP and serves the Wi-Fi form at `http://192.168.4.1:8766`. A not-yet-assigned TV also shows that local setup form. After it joins Wi-Fi or Ethernet and can reach the server, enrollment and screen assignment resume automatically. The device keeps its last monitor URL and browser-cached monitor state while internet is down.

## Remote management

Tiles report hostname, board model, serial, MAC, IP, active network, OS, architecture, monitor version, pending OS updates, and last heartbeat. Actions are queued until the Pi checks in: change hostname, rotate the `ips` password, update OS and reboot, update monitor agent, or reboot. OS upgrades run `apt-get full-upgrade` and reboot only after success.

## Raspberry Pi compatibility

Pi 2 is the practical minimum target with 32-bit Raspberry Pi OS; Chromium performance may be limited. Pi 3 and Pi 4 are recommended. The agent itself is light, but Pi 1 is not a supported complete screen: current OS/browser availability, memory and graphics performance make a reliable modern kiosk unlikely without an old, unsupported OS. Pi Zero W/2W may work with 32-bit OS; not validated.

A remote monitor software update downloads the agent files served by the deployed IPS version. Updating the IPS server release is what makes a newer agent available.
