"""Mirror a public Kaggle dataset version to downloadable GitHub release assets."""

import argparse
import base64
import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path
from http.client import HTTPException
from urllib.error import URLError
from urllib.request import Request, urlopen


SLUGS = {
    "gdelt": "findkg-gdelt-based-financial-news-and-mentions",
    "wikidata": "findkg-wikidata-entity-enrichment-kg",
    "sec": "sec-edgar-filings-index",
}
API = "https://www.kaggle.com/api/v1/datasets"
PART_SIZE = 2_000_000_000
BLOCK_SIZE = 4 * 1024 * 1024


def stage(info, tag, directory, local_archive):
    handle = info["ref"]
    version = info["currentVersionNumber"]
    url = f"{API}/download/{handle}?datasetVersionNumber={version}"
    headers = {"Range": "bytes=0-0"} if local_archive else {}
    with urlopen(Request(url, headers=headers), timeout=120) as response:
        if local_archive:
            content_range = response.headers.get("Content-Range", "")
            match = re.fullmatch(r"bytes 0-0/(\d+)", content_range)
            if response.status != 206 or not match:
                raise ValueError("Kaggle did not confirm the pinned archive size")
            size = int(match[1])
        else:
            if response.status != 200:
                raise ValueError(f"Unexpected Kaggle download status {response.status}")
            size = int(response.headers["Content-Length"])
        if size <= 0:
            raise ValueError("Empty Kaggle archive")
        hashes = ",".join(response.headers.get_all("x-goog-hash", []))
        source_md5 = re.search(r"(?:^|,\s*)md5=([^,]+)", hashes)
        if not source_md5:
            raise ValueError("Kaggle storage did not return its archive MD5")
        if local_archive:
            with local_archive.open("rb") as source:
                manifest = write_parts(source, size, tag, directory)
        else:
            manifest = write_parts(response, size, tag, directory)
    if manifest["md5_base64"] != source_md5[1]:
        raise ValueError("Download differs from the pinned Kaggle archive")
    manifest.update(source=f"https://www.kaggle.com/datasets/{handle}/versions/{version}",
                    version=version, updated=info["lastUpdated"], license=info["licenseName"])
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    (directory / "SHA256SUMS").write_text("".join(
        f"{asset['sha256']}  {asset['name']}\n" for asset in manifest["assets"]
    ))
    return manifest


def write_parts(source, size, tag, directory):
    sha = hashlib.sha256()
    md5 = hashlib.md5(usedforsecurity=False)
    assets = []
    for index, offset in enumerate(range(0, size, PART_SIZE), start=1):
        name = f"{tag}.zip"
        if size > PART_SIZE:
            name += f".part{index:04d}"
        remaining = part_size = min(PART_SIZE, size - offset)
        part_sha = hashlib.sha256()
        with (directory / name).open("wb") as output:
            while remaining:
                block = source.read(min(remaining, BLOCK_SIZE))
                if not block:
                    raise OSError("Incomplete Kaggle download")
                if offset == 0 and remaining == part_size and not block.startswith(b"PK\x03\x04"):
                    raise ValueError("Kaggle did not return a ZIP archive")
                output.write(block)
                part_sha.update(block)
                sha.update(block)
                md5.update(block)
                remaining -= len(block)
        assets.append({"name": name, "bytes": part_size, "sha256": part_sha.hexdigest()})
    if source.read(1):
        raise ValueError("Archive exceeds its advertised length")
    return {"archive": f"{tag}.zip", "bytes": size, "sha256": sha.hexdigest(),
            "md5_base64": base64.b64encode(md5.digest()).decode(), "assets": assets}


def release(tag):
    result = subprocess.run(["gh", "release", "view", tag, "--json", "isDraft,databaseId"],
                            capture_output=True, text=True)
    if result.returncode and result.stderr.strip().lower() == "release not found":
        return None
    if result.returncode:
        raise RuntimeError(result.stderr.strip())
    return json.loads(result.stdout)


def uploaded_assets(repo, release_id):
    endpoint = f"repos/{repo}/releases/{release_id}/assets?per_page=100"
    pages = json.loads(subprocess.check_output(["gh", "api", "--paginate", "--slurp", endpoint]))
    return {asset["name"]: (asset["size"], asset.get("digest"), asset["state"])
            for page in pages for asset in page}


def publish(info, manifest, tag, directory, existing):
    archive = manifest["archive"]
    notes = (f"Kaggle version {manifest['version']}, updated {manifest['updated'][:10]}. "
             f"[Kaggle dataset]({manifest['source']})\n\n"
             "Download the data files and SHA256SUMS from Assets. Verify in the download directory.\n\n"
             "```sh\nsha256sum -c SHA256SUMS\n")
    if len(manifest["assets"]) > 1:
        notes += f"cat {archive}.part* > {archive}\n"
    notes += f"echo '{manifest['sha256']}  {archive}' | sha256sum -c -\n```\n"
    if existing is None:
        subprocess.run(["gh", "release", "create", tag, "--draft", "--title",
                        f"{info['title']} ({tag})", "--notes", notes], check=True)
        existing = release(tag)
    repo = os.environ["GH_REPO"]
    release_id = existing["databaseId"]
    expected = {a["name"]: (a["bytes"], "sha256:" + a["sha256"], "uploaded")
                for a in manifest["assets"]}
    for name in ("SHA256SUMS", "manifest.json"):
        data = (directory / name).read_bytes()
        expected[name] = (len(data), "sha256:" + hashlib.sha256(data).hexdigest(), "uploaded")
    remote = uploaded_assets(repo, release_id)
    if remote.keys() - expected.keys():
        raise ValueError(f"Draft {tag} contains unexpected assets")
    for name, signature in expected.items():
        if remote.get(name) != signature:
            subprocess.run(["gh", "release", "upload", tag, str(directory / name), "--clobber"], check=True)
    if uploaded_assets(repo, release_id) != expected:
        raise ValueError(f"GitHub asset sizes or digests differ for {tag}")
    subprocess.run(["gh", "release", "edit", tag, "--draft=false", "--notes", notes], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", choices=SLUGS)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--publish", action="store_true")
    mode.add_argument("--output", type=Path, help="stage verified release files in this directory")
    parser.add_argument("--archive", type=Path, help="reuse a local ZIP that matches the current Kaggle version")
    args = parser.parse_args()
    handle = f"verracodeguacas/{SLUGS[args.dataset]}"
    with urlopen(f"{API}/view/{handle}", timeout=60) as response:
        info = json.load(response)
    if info["ref"] != handle or info["isPrivate"] is not False:
        raise ValueError(f"Expected public Kaggle dataset {handle}")
    tag = f"{args.dataset}-v{int(info['currentVersionNumber'])}"
    existing = None
    if args.publish:
        existing = release(tag)
        if existing and not existing["isDraft"]:
            print(f"{tag} is already published")
            return
    if args.output:
        args.output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output) as tmp:
        directory = Path(tmp)
        for attempt in range(3):
            try:
                manifest = stage(info, tag, directory, args.archive)
                break
            except (URLError, HTTPException, TimeoutError, ConnectionError):
                if attempt == 2:
                    raise
                time.sleep(2 ** attempt)
        if args.publish:
            publish(info, manifest, tag, directory, existing)
        else:
            destination = args.output / tag
            destination.mkdir(exist_ok=True)
            for path in directory.iterdir():
                path.replace(destination / path.name)
        print(f"{tag}: {manifest['bytes']} bytes, SHA-256 {manifest['sha256']}", flush=True)


if __name__ == "__main__":
    main()
