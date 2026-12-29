# 0.2.21-alpha8

- Schema 5 stores fixed runtime, player, monitor and event-rule fields in database columns. It imports the active alpha7 state, verifies the result, then deletes the old runtime rows and historical JSON payload in the same transaction. Later startups skip the migration.
- Visitor polls read the queue and use indexed vote lookups. Monitor polls read only a limited fallback preview. Fallback totals and the configuration version update when the list changes. An iPad with the current version keeps its cache.
- Layout and screen messages remain presentation documents. Visitor and player polling do not fetch them.
- The image includes the alpha7 Raspberry Pi software and keeps the existing player protocol.

## Portainer update

1. Stop other IPS instances that share this database and take a full database backup before the update.
2. In **Stacks → IPS → Editor**, use `image: ghcr.io/terrorhawk/interactiveplaylistsystem:0.2.21-alpha8`. If your stack uses `IPS_IMAGE_TAG`, set its value to `0.2.21-alpha8` instead. Keep the existing environment and volumes.
3. Use **Update the stack** with **Re-pull image and redeploy** if offered. Check the container logs and `/health` after startup.

Rolling back to alpha7 requires restoring the matching database backup as well as the old image. [Migration details](STORAGE-MIGRATION.md)
