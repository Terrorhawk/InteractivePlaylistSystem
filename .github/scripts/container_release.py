"""Publish exact release tags or explicitly versioned alpha commits on main."""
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


def source_version(path):
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    values = [ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign)
              and any(isinstance(target, ast.Name) and target.id == "VERSION" for target in node.targets)]
    if len(values) != 1 or not isinstance(values[0], str) or not VERSION.fullmatch(values[0]):
        raise ValueError("Source must declare exactly one literal IPS version.")
    return values[0]


def check_version(path, expected):
    values = [source_version(path)]
    if values != [expected]:
        raise ValueError(f"Release tag and release_info.VERSION differ: {expected!r} / {values!r}")


def select_alpha_push(event, source):
    if event.get("ref") != "refs/heads/main" or not re.fullmatch(r"[0-9a-f]{40}", event.get("after", "")):
        raise ValueError("Only an exact main commit can publish an alpha preview.")
    version = source_version(source)
    if not re.fullmatch(r"\d+\.\d+\.\d+-alpha[.-]?\d+", version):
        raise ValueError("Main pushes publish alpha versions only; other versions require a release.")
    return event["after"], version


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check-source")
    parser.add_argument("--version")
    parser.add_argument("--push-source")
    args = parser.parse_args()
    if args.check_source:
        check_version(args.check_source, args.version)
        return
    repository = os.environ["GITHUB_REPOSITORY"]
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    if os.environ.get("GITHUB_EVENT_NAME") == "push":
        ref, version = select_alpha_push(event, args.push_source)
        source_url = f"https://github.com/{repository}/commit/{ref}"
    else:
        ref, version, source_url = published_source(repository, event)
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        output.write(f"source_ref={ref}\nsource_url={source_url}\nversion={version}\nimage=ghcr.io/{repository.lower()}\n")
    print(f"Building {ref} as ghcr.io/{repository.lower()}:{version}")


def published_source(repository, event):
    headers = {"Accept": "application/vnd.github+json", "Authorization": "Bearer " + os.environ["GH_TOKEN"]}
    releases = []
    for page in range(1, 21):
        request = Request(f"https://api.github.com/repos/{repository}/releases?per_page=100&page={page}", headers=headers)
        with urlopen(request, timeout=30) as response:
            batch = json.load(response)
        releases.extend(batch)
        if len(batch) < 100:
            break
    tag, version = select_release(event, releases, os.environ.get("REQUESTED_TAG", ""))
    return f"refs/tags/{tag}", version, f"https://github.com/{repository}/releases/tag/{tag}"


if __name__ == "__main__":
    main()
