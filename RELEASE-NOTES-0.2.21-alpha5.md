# Interactive Playlist System 0.2.21-alpha5

- Fixes Pi installation when copying state to the FAT boot partition.
- Wi-Fi profiles synchronize over HTTPS independently of the internal admin URL. Monitor links retain their event domain.
- The Pi installation command uses the origin of the open management page. No extra public URL setting is required.

## Update

Back up MariaDB and retain the existing stack environment. Update the web image to `ghcr.io/terrorhawk/interactiveplaylistsystem:0.2.21-alpha5` and redeploy. Keep the database volume and secret key. Ensure the reverse proxy preserves Host and overwrites X-Forwarded-Proto, and restrict direct access to the application port. Update Pi software from Screens and wait for its reboot sequence.
