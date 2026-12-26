# 0.2.21-alpha7

## Raspberry Pi

- Write persistent state only when changed, flush it, and keep a recovery copy. Rebuild the last monitor URL from saved state after boot.
- Persist a client-generated enrollment secret before contacting the server. Retrying a lost response is safe with the updated server.
- New devices use an independent random ID. Existing device IDs are retained.
- Add interactive SSH help and the registration tool for controlled host moves.

Update the server first, then update Pi software from Global Admin. Existing lost enrollments still require recovery. FAT and SD cards can still fail during a power loss.
