"""Select a published IPS release; never publish an unversioned main snapshot."""
import argparse
import ast
import json
import os
from pathlib import Path
import re
from urllib.request import Request, urlopen

VERSION = re.compile(r"v?(\d+\.\d+\.\d+(?:-(?:alpha|beta|rc)[.-]?\d+)?)\Z")


def select_release(event, releases, requested=""):
    published = [r for r in releases if not r.get("draft") and r.get("published_at") and VERSION.fullmatch(r["tag_name"])]
    if event.get("release"):
        requested = event["release"]["tag_name"]
    if requested:
        release = next((r for r in published if r["tag_name"] == requested), None)
    else:
        release = max(published, key=lambda r: r["published_at"], default=None)
    if not release:
        raise ValueError("Choose an existing published versioned GitHub release, not a branch or draft.")
    return release["tag_name"], VERSION.fullmatch(release["tag_name"]).group(1)


def check_version(path, expected):
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    values = [ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign)
              and any(isinstance(target, ast.Name) and target.id == "VERSION" for target in node.targets)]
    if values != [expected]:
        raise ValueError(f"Release tag and release_info.VERSION differ: {expected!r} / {values!r}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check-source")
    parser.add_argument("--version")
    args = parser.parse_args()
    if args.check_source:
        check_version(args.check_source, args.version)
        return
    repository = os.environ["GITHUB_REPOSITORY"]
    headers = {"Accept": "application/vnd.github+json", "Authorization": "Bearer " + os.environ["GH_TOKEN"]}
    releases = []
    for page in range(1, 21):
        request = Request(f"https://api.github.com/repos/{repository}/releases?per_page=100&page={page}", headers=headers)
        with urlopen(request, timeout=30) as response:
            batch = json.load(response)
        releases.extend(batch)
        if len(batch) < 100:
            break
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    tag, version = select_release(event, releases, os.environ.get("REQUESTED_TAG", ""))
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        output.write(f"tag={tag}\nversion={version}\nimage=ghcr.io/{repository.lower()}\n")
    print(f"Building published release {tag} as ghcr.io/{repository.lower()}:{version}")


if __name__ == "__main__":
    main()
