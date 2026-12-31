# Install and update with GitHub Docker images

Image: `ghcr.io/terrorhawk/interactiveplaylistsystem` ([packages](https://github.com/Terrorhawk/InteractivePlaylistSystem/pkgs/container/interactiveplaylistsystem)). Supports **linux/amd64** (Intel/AMD Synology and Debian VMs) and **linux/arm64**. This is the IPS server image; Pi displays still use the separate monitor installer.

Use a specific version, without the leading `v`, for example `0.2.21-alpha10`. Published GitHub releases and explicitly versioned alpha commits on main get an image. Unpublished local changes are not included. **Do not switch to an older image if your installation already runs a newer alpha.**

## Existing MariaDB: Synology or Debian Compose

Keep `compose.registry.external-db.yaml` and your existing `.env` in the same project directory. Keep every existing setting, especially `IPS_SECRET_KEY`, the database connection and `IPS_ADMIN_URL`. Add or update:

```dotenv
IPS_IMAGE_TAG=0.2.21-alpha10
```

For a new installation, start with `.env.external-db.example` and fill in the values. The database host must be reachable **from the container**; `localhost` refers to the container, not the NAS or VM.

```sh
docker compose -f compose.registry.external-db.yaml pull web
docker compose -f compose.registry.external-db.yaml up -d --no-deps web
```

Docker replaces the web container with the downloaded image. No source ZIP, local build, manual deletion or `down` command is needed. The external database is untouched by these commands; IPS may apply the schema updates described in the selected release notes when starting.

For subsequent updates, change `IPS_IMAGE_TAG` to the new published version and run those same two commands. Check `/health` and the footer version afterwards, then reload open browser/monitor pages. Do not remove the database, its volumes or the `.env` file.

### Synology Container Manager

For a **Project**, use `compose.registry.external-db.yaml` as its Compose configuration and retain the existing project environment. When switching an existing project, remove its old `build:` entry and use the GHCR image reference above. For the next update, change the version and use the project update/rebuild action that **downloads the new image and recreates the container**. Wording depends on the Synology version; the Compose commands above are the equivalent over SSH. A plain restart keeps the existing image.

If the current container was created outside a Project, create a Project once with the same port, environment and external database. Stop the old web container before starting the replacement on the same port. Keep the old image until the replacement is verified. Do not run both IPS versions against the same event database at once.

## Debian VM with Portainer

1. Select the Docker Standalone environment and open **Stacks → Add stack**.
2. Paste `compose.registry.external-db.yaml` into the web editor.
3. Add all `.env` values in the stack's **Environment variables** section (or load the file), including `IPS_IMAGE_TAG`. Deploy the stack. No local image build or source checkout is required.
4. For an update, open the same stack, change `IPS_IMAGE_TAG`, and choose **Update the stack**, enabling **Re-pull image and redeploy** when offered.

Retain the same `IPS_SECRET_KEY`, public administration URL and database credentials when moving from Synology. Point `IPS_DB_HOST` at the reachable MariaDB address. Move the reverse proxy to the VM once the old IPS instance is stopped and the new instance is verified. If moving the database too, transfer a consistent database backup separately; changing the Docker image does not copy data.

## Standalone installation with included MariaDB

Use `compose.registry.yaml` with `.env.example`. The database stays in the existing `ips-alpha-db` named volume.

```sh
docker compose -f compose.registry.yaml up -d
```

For application updates, set `IPS_IMAGE_TAG` and run:

```sh
docker compose -f compose.registry.yaml pull web
docker compose -f compose.registry.yaml up -d --no-deps web
```

Retain the same Compose project name when switching an existing installation, so Docker uses the same named volume. Never use `down -v` for an update. Back up the database before upgrades; restoring an older image does not undo a database migration. The existing source-build Compose and Portainer files remain available for local development.

## Publishing images (maintainers)

The **Publish Docker image** GitHub Actions workflow runs when a GitHub release or prerelease is published. A versioned alpha can also be published directly by pushing its complete sources and updated `release_info.py` to `main`; this checks out that exact commit, not a moving branch. It does not create a GitHub release. Stable/beta/rc builds still require a published release. Push the complete versioned server sources to `main` first, then create the release with its tag at that commit. The tag (optional `v` prefix) must match `VERSION` in `release_info.py`, for example `v0.2.21-alpha10` / `0.2.21-alpha10`.

The workflow checks out the **release tag** (or exact main commit for an alpha preview), runs the server/frontend tests, builds and smoke-tests the image, then publishes AMD64/ARM64 variants to GHCR. It uses GitHub's built-in `GITHUB_TOKEN` with package write permission; no Docker Hub account or personal access token is required. Images are tagged with their exact version; prereleases never replace a `latest` tag. The run summary contains the image digest.

To backfill an existing release, open **Actions → Publish Docker image → Run workflow**, select `main`, and enter its published tag. A blank tag chooses the newest published versioned release, including prereleases. Changes to the publication workflow rebuild the current versioned alpha on main. Use the manual published-tag option to backfill an older release. Drafts, branch names and mismatched versions are rejected. The workflow does not create releases, deploy containers or update Pi devices.

The IPS package is **public**, and anonymous access to the first image was verified. Synology and Portainer need no registry login. For a fork or a new package, verify its visibility after the first publication; if it is private, use **Package settings → Change visibility → Public** once. If GitHub blocks workflow creation or package publication, check that Actions are enabled and this repository may publish packages. See [GitHub's package visibility guidance](https://docs.github.com/en/packages/learn-github-packages/configuring-a-packages-access-control-and-visibility).
The reverse proxy should preserve Host and overwrite X-Forwarded-Proto with the original protocol. Restrict direct access to the application port to trusted clients because the server trusts this protocol header from one proxy.
