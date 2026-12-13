# IPS Raspberry Pi monitor image

This image uses Raspberry Pi OS Lite 32-bit and a minimal X11/Openbox session. It does not install a desktop environment or LightDM. The `ips` account autologs in on tty1, `startx` starts Openbox, and Openbox starts Chromium in kiosk mode. X11 screen blanking and Linux console blanking are disabled. Chromium translation prompts and website notifications are blocked, scrollbars are hidden, and the mouse pointer hides after three idle seconds and reappears on movement. A custom Plymouth theme uses the supplied IPS boot artwork; its green bar follows the boot progress reported by systemd.

## Install

Copy this directory to the Pi and run `sudo ./install.sh https://your-ips-host.example`. The installer adds the required Xorg, fbdev, input, Openbox, Chromium, NetworkManager, `raspi-config`, Plymouth and setup-AP packages. It sets `dtoverlay=vc4-fkms-v3d` in `config.txt`, builds the Plymouth theme into the initramfs, and adds `quiet splash` to `cmdline.txt`. Reboot after installation to apply the boot video configuration and start the tty1 kiosk session.

`raspi-config` is installed for Pi administration. Its W1 option configures a LightDM login session; this image uses X11 directly through `startx` and Openbox, so LightDM is intentionally omitted.

The installer disables the unused Bluetooth, standalone dnsmasq, cloud-init, UART login console, NetworkManager wait-online, unattended apt timers, removable-drive automounting, and power-management services. It turns off boot-time camera detection and keeps Avahi for hostname discovery. The `dnsmasq` package remains because the agent uses it during Wi-Fi setup. NetworkManager selects the active wired or wireless connection. Check it with `nmcli device status`; the USB Wi-Fi dongle is active when its interface is `connected` (on the tested Pi it appears as `wlan0` with the USB driver). Netplan YAML files are restricted to root because NetworkManager otherwise repeatedly regenerates them at boot and emits permission warnings.

The `ips` account has sudo rights. The agent generates its random four-word password on first boot and reports it in the global admin tile. No device ID, enrollment token, Wi-Fi password, or SSH password is stored in the master image. Before cloning/finalizing the master image, log in as `ips` (or root) and run `sudo ./prepare-master-image.sh`; it removes the legacy `pi` account and clears device identity and credentials. On first boot each copy generates a fresh identity and password.

If no network is available, the agent waits 30 seconds for saved Wi-Fi or Ethernet to connect, then starts its temporary open `IPS-Setup-xxxx` Wi-Fi access point. The setup page shows a six-digit code on the Pi screen, redirects captive HTTP traffic to the portal, and is available at `http://192.168.4.1` without a port number. Nearby Wi-Fi networks refresh while the page is open. The setup hotspot stops after a Wi-Fi connection succeeds. It leaves an active or connecting network link alone. A not-yet-assigned screen also shows the local setup page. After it joins Wi-Fi or Ethernet and can reach the server, enrollment and screen assignment resume. The device keeps its last monitor URL and browser-cached monitor state while internet is down.

## Remote management

Tiles report hostname, board model, serial, MAC, IP, active network, OS, architecture, installed IPS monitor version, pending OS updates, and last heartbeat. The installed monitor version is compared with the IPS server release. Admin actions can change the hostname, rotate the `ips` password, update the OS and reboot, update the monitor agent, reboot, or shut down the Pi. Shutdown is scheduled 15 seconds after the worker reports success. OS upgrades reboot only after a successful upgrade.

Global administration can manage the default Wi-Fi profiles for all enrolled Pi screens. The agent downloads these profiles from the authenticated config endpoint over HTTPS and stores them in NetworkManager. A new Pi must first reach the server through Ethernet or the local Wi-Fi setup before it can receive the profiles. Centrally managed profiles use a low autoconnect priority, and changes to an active profile are deferred until the Pi is no longer using it.

A remote shutdown provides a graceful power-off when the Pi is reachable. It does not protect against unexpected power loss or someone pulling the plug; the device still needs a suitable UPS for that, or a separately designed read-only filesystem configuration. Do not remove power until the Pi has shut down.

## RAM overlay and durable device state

The installer stores `/var/lib/ips-monitor` and NetworkManager Wi-Fi profiles on the writable boot partition, then enables `overlayroot=tmpfs` for the root filesystem. Root changes made during normal operation are temporary and disappear at reboot; the boot partition remains writable for device identity, enrollment, the last monitor URL, job state, update staging and NetworkManager profiles. Hostname and the `ips` password hash are restored early at boot from that persistent state. The global master-image preparation script clears this partition state and must be run while the overlay is off; it refuses to continue when the root filesystem is currently overlaid.

An OS or IPS agent update displays an on-screen update notice. Updates use a two-reboot sequence: the first reboot temporarily starts with a writable root, then the update is applied; the second reboot re-enables and verifies the RAM overlay. The notice explains that the monitor may restart more than once and asks that power remain connected. An OS update requested before the first overlay setup may need one reboot to enable it. If overlay verification fails, the Pi leaves root writable and keeps an update error visible so it can be repaired remotely.

The boot partition deliberately remains writable and is not a read-only mount. This is required for update staging and durable state. Wi-Fi credentials on that partition are protected from normal Linux users by mount masks, but a person with physical access to the SD card can read them. The root overlay reduces filesystem writes and limits damage from an abrupt power cut; it does not prevent corruption of the boot partition or SD-card hardware failure. The browser profile/cache is temporary, so cached pages may need to download again after a reboot without internet. Keep the last monitor URL on the server reachable when the Pi is back online.

## Raspberry Pi compatibility

Pi 2 is the practical minimum target with 32-bit Raspberry Pi OS; Chromium performance may be limited. Pi 3 and Pi 4 are recommended. The agent itself is light, but Pi 1 is not a supported complete screen: current OS/browser availability, memory, and graphics performance make a reliable modern kiosk unlikely without an old, unsupported OS. Pi Zero W/2W may work with 32-bit OS; not validated.

A remote monitor software update downloads the agent, setup page, installer, and Plymouth artwork/theme from the IPS server release, then runs the installer as a separate systemd task so its own agent restart cannot interrupt the update. That reapplies the Openbox, Chromium kiosk, package, auto-login, display, and boot splash settings as well as updating the agent. The server software endpoint must allowlist these files; a release version change makes the admin tile offer the update.

Plymouth starts after the firmware and early kernel/initramfs stages, so a short blank/firmware interval can still appear before the artwork. The bar uses progress updates supplied by systemd through Plymouth; it can pause or jump because it reflects boot activity rather than elapsed time. The installer rebuilds the initramfs after installing the theme.

Commands with an ID run in a separate systemd worker (`jobs.py`). The worker persists and reports progress independently of the agent, so OS/software upgrades keep reporting while the agent reconnects. Command IDs prevent repeat execution. Old agents can perform the first software update using the installer bootstrap; detailed progress becomes available after this upgrade.
