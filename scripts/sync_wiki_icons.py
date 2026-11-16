#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.15"
# dependencies = ["pillow==13.0.0"]
# ///
"""Fetch verified wiki icons, reuse local assets, and archive their provenance."""

import argparse
import hashlib
import io
from pathlib import Path
import sys
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from uuid import uuid4

from PIL import Image, __version__ as pillow_version, features

from import_wiki_data import API, ROOT, decode, digest, encode, read_json, require


def validate_mapping(mapping: dict) -> dict[str, str]:
    require(isinstance(mapping, dict) and mapping, "Expected an icon mapping")
    files = {}
    for identifier, entry in mapping.items():
        require(isinstance(entry, dict), f"{identifier}: invalid icon mapping")
        path = entry.get("assetPath")
        title = entry.get("wikiFile")
        require(
            isinstance(path, str) and path.startswith("assets/images/")
            and path.endswith(".webp") and ".." not in Path(path).parts,
            f"{identifier}: unsafe asset path",
        )
        require(
            isinstance(title, str) and title.startswith("File:")
            and title.endswith(".png"), f"{identifier}: expected a wiki PNG file title",
        )
        require(path not in files or files[path] == title, f"Conflicting sources: {path}")
        files[path] = title
    return files


def download(url: str) -> bytes:
    require(
        urlsplit(url).scheme == "https" and urlsplit(url).hostname == "satisfactory.wiki.gg",
        f"Unexpected source URL: {url}",
    )
    request = Request(url, headers={
        "User-Agent": "Conveyor-icons/1 (github.com/jorgenosberg/conveyor)",
        "Cache-Control": "no-transform",
    })
    with urlopen(request, timeout=60) as response:
        require(urlsplit(response.url).hostname == "satisfactory.wiki.gg",
                "Unexpected download redirect")
        return response.read()


def image_info(titles: list[str]) -> tuple[dict, list[dict]]:
    result = {}
    responses = []
    for start in range(0, len(titles), 50):
        params = {
            "action": "query", "titles": "|".join(titles[start:start + 50]),
            "prop": "imageinfo", "iiprop": "url|sha1|size|timestamp",
            "redirects": "1", "format": "json", "formatversion": "2",
        }
        response = decode(download(API + "?" + urlencode(params)))
        require("error" not in response, f"Wiki API error: {response.get('error')}")
        query = response["query"]
        aliases = {
            entry["from"]: entry["to"]
            for field in ("normalized", "redirects") for entry in query.get(field, [])
        }
        pages = {page["title"]: page for page in query["pages"]}
        for title in titles[start:start + 50]:
            canonical = title
            visited = set()
            while canonical in aliases:
                require(canonical not in visited, f"Cyclic wiki redirect: {title}")
                visited.add(canonical)
                canonical = aliases[canonical]
            page = pages[canonical]
            require(page.get("imageinfo"), f"Wiki icon does not exist: {title}")
            result[title] = page["imageinfo"][0] | {"title": canonical}
        responses.append(response)
    return result, responses


def convert_png(raw: bytes) -> bytes:
    with Image.open(io.BytesIO(raw)) as image:
        require(image.format == "PNG", "Expected PNG image bytes")
        require(image.width <= 4096 and image.height <= 4096, "Icon is too large")
        output = io.BytesIO()
        image.convert("RGBA").save(output, format="WEBP", lossless=True, method=6)
        return output.getvalue()


def sync(mapping_path: Path, archive: Path) -> None:
    require(not archive.exists(), f"Archive already exists: {archive}")
    mapping_raw = mapping_path.read_bytes()
    files = validate_mapping(decode(mapping_raw))
    info, responses = image_info(sorted(set(files.values())))
    pending = {}
    originals = {}
    records = {}
    for path, title in sorted(files.items()):
        target = ROOT / path
        source = info[title]
        exists = target.is_file()
        if exists:
            output = target.read_bytes()
            with Image.open(io.BytesIO(output)) as image:
                image.verify()
        else:
            # Avoid cached CDN recompression so the wiki's original checksum applies.
            url = source["url"] + ("&" if "?" in source["url"] else "?")
            url += "download=1&conveyor-original=" + uuid4().hex
            raw = download(url)
            require(len(raw) == source["size"],
                    f"Size mismatch: {title} (received {len(raw)}, expected {source['size']})")
            require(hashlib.sha1(raw).hexdigest() == source["sha1"],
                    f"Wiki checksum mismatch: {title}")
            output = convert_png(raw)
            originals[digest(raw) + ".png"] = raw
            pending[path] = output
        records[path] = {
            "kind": "existing" if exists else "downloaded",
            "wikiFile": source["title"], "url": source["url"],
            "descriptionUrl": source["descriptionurl"],
            "wikiTimestamp": source["timestamp"], "wikiSha1": source["sha1"],
            "assetSha256": digest(output),
        }
        if not exists:
            records[path]["sourceSha256"] = digest(raw)
            records[path]["downloadUrl"] = url
    # Install only after every mapping, source file, and conversion has succeeded.
    archive.mkdir(parents=True, exist_ok=False)
    (archive / "mapping.json").write_bytes(mapping_raw)
    (archive / "imageinfo.json").write_bytes(encode(responses))
    (archive / "originals").mkdir()
    for name, raw in originals.items():
        (archive / "originals" / name).write_bytes(raw)
    (archive / "manifest.json").write_bytes(encode({
        "schemaVersion": 1,
        "mappingSha256": digest(mapping_raw),
        "imageInfoSha256": digest(encode(responses)),
        "converter": {"pillow": pillow_version, "libwebp": features.version("webp"),
                      "lossless": True, "method": 6},
        "images": records,
    }))
    for path, raw in pending.items():
        target = ROOT / path
        require(not target.exists(), f"Refusing to overwrite an asset: {path}")
        target.write_bytes(raw)
    print(f"Mapped {len(decode(mapping_raw))} identifiers to {len(files)} icons: "
          f"{len(files) - len(pending)} reused, {len(pending)} downloaded")


def restore(archive: Path) -> None:
    manifest = read_json(archive / "manifest.json")
    require(manifest.get("schemaVersion") == 1, "Unknown icon archive schema")
    for name, checksum in (("mapping.json", "mappingSha256"),
                           ("imageinfo.json", "imageInfoSha256")):
        require(digest((archive / name).read_bytes()) == manifest[checksum],
                f"Archive checksum mismatch: {name}")
    files = validate_mapping(read_json(archive / "mapping.json"))
    require(files.keys() == manifest["images"].keys(), "Archive mappings do not match images")
    pending = {}
    for path in files:
        record = manifest["images"][path]
        target = ROOT / path
        raw = None
        if record["kind"] == "downloaded":
            source_hash = record["sourceSha256"]
            require(isinstance(source_hash, str) and len(source_hash) == 64
                    and all(character in "0123456789abcdef" for character in source_hash),
                    "Invalid archived source hash")
            raw = (archive / "originals" / (source_hash + ".png")).read_bytes()
            require(digest(raw) == source_hash, f"Source checksum mismatch: {path}")
        if target.exists():
            require(digest(target.read_bytes()) == record["assetSha256"],
                    f"Existing asset checksum mismatch: {path}")
            continue
        require(record["kind"] == "downloaded", f"Restore existing icon from Git: {path}")
        output = convert_png(raw)
        require(digest(output) == record["assetSha256"],
                f"Converted asset differs: {path}; use the recorded Pillow/libwebp versions")
        pending[path] = output
    for path, raw in pending.items():
        (ROOT / path).write_bytes(raw)
    print(f"Verified {len(files)} icons; restored {len(pending)} from archived PNGs")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mapping", type=Path, default=ROOT / "scripts/wiki_icons.json")
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--restore", action="store_true",
                        help="Verify assets and restore missing downloads offline")
    args = parser.parse_args()
    try:
        if args.restore:
            restore(args.archive)
        else:
            sync(args.mapping, args.archive)
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"Icon sync failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
