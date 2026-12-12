"""Download and validate public, aggregate source files."""

import csv
import hashlib
import json
import os
import re
import stat
import tempfile
from datetime import UTC, datetime
from pathlib import Path, PureWindowsPath
from urllib.parse import urlsplit
from zipfile import ZipFile

import requests
import yaml
from requests.adapters import HTTPAdapter
from urllib3.util import Retry


FORMATS = {"csv", "xls", "xlsx", "json", "geojson", "zip", "pdf", "shp", "shx", "dbf", "prj"}
CATEGORIES = {"nfhs", "ncrb", "census", "boundaries", "literature"}
MANIFEST_VERSION = 1


def secure_url(value):
    url = urlsplit(value)
    return url.scheme == "https" and url.hostname and not (url.username or url.password)


def load_sources(path):
    sources = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(sources, dict) or not isinstance(sources.get("sources"), list):
        raise ValueError("Expected a sources list")
    ids, paths = set(), set()
    for item in sources["sources"]:
        if not isinstance(item, dict):
            raise ValueError("Source entries must be mappings")
        required = ("id", "title", "publisher", "landing", "category", "filename", "format")
        if any(not isinstance(item.get(key), str) or not item[key].strip() for key in required):
            raise ValueError(f"Incomplete source: {item.get('id')}")
        name, fmt = item["filename"], item["format"]
        key = (item["category"], name.casefold())
        urls = item.get("urls", [])
        if (
            item["id"] in ids or key in paths
            or not re.fullmatch(r"[a-z0-9_]+", item["id"])
            or item["category"] not in CATEGORIES or fmt not in FORMATS
            or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", name)
            or Path(name).suffix.lower() != f".{fmt}" or PureWindowsPath(name).is_reserved()
            or not secure_url(item["landing"]) or not isinstance(urls, list)
            or any(not isinstance(url, str) or not secure_url(url) for url in urls)
            or (not urls and not isinstance(item.get("manual"), str))
        ):
            raise ValueError(f"Invalid or duplicate source: {item['id']}")
        ids.add(item["id"])
        paths.add(key)
    return sources["sources"]


def checked_members(archive, max_bytes=536870912):
    members, names = [], {}
    for member in archive.infolist():
        name = member.orig_filename.replace("\\", "/").rstrip("/")
        parts = name.split("/")
        mode = stat.S_IFMT(member.external_attr >> 16)
        if (
            any(not part or part in {".", ".."} or ":" in part
                or part.rstrip(" .") != part or PureWindowsPath(part).is_reserved()
                or any(ord(char) < 32 or char in '<>"|?*' for char in part)
                for part in parts)
            or mode not in {0, stat.S_IFDIR, stat.S_IFREG}
            or member.flag_bits & 1 or name.casefold() in names
        ):
            raise ValueError(f"Unsafe ZIP member: {member.orig_filename!r}")
        names[name.casefold()] = member.is_dir()
        members.append((member, parts))
    if not members or sum(member.file_size for member, _ in members) > max_bytes:
        raise ValueError("Empty ZIP or uncompressed-size limit exceeded")
    for _, parts in members:
        if any(names.get("/".join(parts[:i]).casefold()) is False for i in range(1, len(parts))):
            raise ValueError("ZIP member has a regular file as a parent")
    return members


def extract_archive(path, destination):
    """Extract validated members to a new directory; refuse existing destinations."""
    with ZipFile(path) as archive:
        members = checked_members(archive)
        if archive.testzip() is not None:
            raise ValueError("ZIP CRC check failed")
        destination.mkdir()
        for member, parts in members:
            target = destination.joinpath(*parts)
            if member.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(member) as source, target.open("xb") as output:
                    while block := source.read(1024 * 1024):
                        output.write(block)


def validate_file(path, fmt):
    with path.open("rb") as stream:
        head = stream.read(4096)
    if not head or re.match(rb"\s*(?:<!doctype\s+html|<html|<head|<body|<\?xml)", head.removeprefix(b"\xef\xbb\xbf"), re.I):
        raise ValueError("Empty file or unexpected HTML/XML response")
    if fmt == "pdf":
        with path.open("rb") as stream:
            stream.seek(max(0, path.stat().st_size - 4096))
            valid = head.startswith(b"%PDF-") and b"%%EOF" in stream.read()
    elif fmt == "xls":
        import xlrd

        valid = head.startswith(bytes.fromhex("D0CF11E0A1B11AE1"))
        if valid:
            with xlrd.open_workbook(str(path), on_demand=True) as workbook:
                valid = bool(workbook.nsheets)
    elif fmt in {"shp", "shx"}:
        valid = len(head) >= 100 and head.startswith(bytes.fromhex("0000270a"))
        valid = valid and int.from_bytes(head[24:28], "big") * 2 == path.stat().st_size
    elif fmt == "dbf":
        header_length = int.from_bytes(head[8:10], "little")
        record_length = int.from_bytes(head[10:12], "little")
        records = int.from_bytes(head[4:8], "little")
        valid = len(head) >= 32 and head[0] in {0x03, 0x30, 0x31, 0x32, 0x83, 0xF5}
        valid = valid and header_length >= 33 and record_length > 0
        valid = valid and header_length + record_length * records <= path.stat().st_size
    elif fmt == "prj":
        from pyproj import CRS

        CRS.from_wkt(path.read_text(encoding="utf-8-sig"))
        valid = True
    elif fmt in {"xlsx", "zip"}:
        with ZipFile(path) as archive:
            members = checked_members(archive)
            names = {"/".join(parts) for _, parts in members}
            valid = archive.testzip() is None
            if fmt == "xlsx":
                valid = valid and {"[Content_Types].xml", "xl/workbook.xml"} <= names
    elif fmt in {"json", "geojson"}:
        with path.open(encoding="utf-8-sig") as stream:
            value = json.load(stream)
        valid = isinstance(value, (dict, list))
        if fmt == "geojson":
            valid = isinstance(value, dict) and value.get("type") == "FeatureCollection"
            valid = valid and isinstance(value.get("features"), list)
            valid = valid and all(
                isinstance(feature, dict) and feature.get("type") == "Feature"
                for feature in value["features"]
            )
    elif fmt == "csv":
        with path.open(encoding="utf-8-sig", newline="") as stream:
            sample = stream.read(65536)
            stream.seek(0)
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
            except csv.Error:
                dialect = csv.excel
            rows = (row for row in csv.reader(stream, dialect, strict=True) if row)
            header = next(rows, [])
            valid = len(header) >= 2 and all(len(row) == len(header) for row in rows)
    else:
        raise ValueError(f"Unsupported format: {fmt}")
    if not valid:
        raise ValueError(f"Content failed {fmt.upper()} validation")


def timestamp():
    return datetime.now(UTC).isoformat(timespec="seconds")


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False
    ) as stream:
        temp = Path(stream.name)
    try:
        temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def fetch(session, url, path, source, settings):
    timeouts = (settings["connect_timeout_seconds"], settings["read_timeout_seconds"])
    with session.get(url, stream=True, timeout=timeouts) as response:
        response.raise_for_status()
        if not secure_url(response.url) or "text/html" in response.headers.get("Content-Type", "").lower():
            raise ValueError("Unexpected HTML or insecure final URL")
        size = 0
        with path.open("wb") as stream:
            for block in response.iter_content(1024 * 128):
                size += len(block)
                if size > settings["max_bytes"]:
                    raise ValueError("Download size limit exceeded")
                stream.write(block)
        validate_file(path, source["format"])
        return response.url


def acquire_source(session, root, raw, source, settings, previous, offline):
    path = raw / source["category"] / source["filename"]
    entry = {
        "id": source["id"], "title": source["title"], "publisher": source["publisher"],
        "landing": source["landing"], "format": source["format"],
        "path": path.relative_to(root).as_posix(), "checked_at": timestamp(),
        "downloaded_at": None, "url": None, "size_bytes": None, "sha256": None,
        "attempts": [], "manual": source.get("manual"),
    }
    if path.exists():
        try:
            digest = checksum(path)
            if previous.get("sha256") and previous["sha256"] != digest:
                raise ValueError("Checksum changed since verification. Preserve and review the raw file.")
            validate_file(path, source["format"])
            entry.update(
                status="cached" if previous.get("sha256") else "local_verified",
                sha256=digest, size_bytes=path.stat().st_size,
                downloaded_at=previous.get("downloaded_at"), url=previous.get("url"),
                attempts=previous.get("attempts", []),
            )
        except Exception as error:
            entry.update(status="invalid_local", error=str(error), sha256=previous.get("sha256"))
        return entry
    if not source.get("urls"):
        return dict(entry, status="manual_required")
    if offline:
        status = "failed" if previous.get("status") == "failed" else "offline_missing"
        return dict(entry, status=status, attempts=previous.get("attempts", []))
    path.parent.mkdir(parents=True, exist_ok=True)
    for url in source["urls"]:
        with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".part", delete=False) as stream:
            temp = Path(stream.name)
        try:
            final_url = fetch(session, url, temp, source, settings)
            digest, size = checksum(temp), temp.stat().st_size
            # Windows rename refuses to replace an existing file. A hard link
            # provides the same no-clobber behavior on POSIX.
            if os.name == "nt":
                temp.rename(path)
            else:
                path.hardlink_to(temp)
            entry["attempts"].append({"url": url, "status": "downloaded"})
            return dict(
                entry, status="downloaded", url=final_url,
                size_bytes=size, sha256=digest, downloaded_at=timestamp(),
            )
        except Exception as error:
            entry["attempts"].append({"url": url, "status": "failed", "error": str(error)})
        finally:
            temp.unlink(missing_ok=True)
    return dict(entry, status="failed")


def download_all(root, config, sources, offline=False):
    manifest_path = root / config["paths"]["day1"] / config["outputs"]["manifest"]
    previous = {}
    if manifest_path.exists():
        saved = json.loads(manifest_path.read_text(encoding="utf-8"))
        if saved.get("schema_version") != MANIFEST_VERSION:
            raise ValueError("Unsupported manifest version")
        previous = {entry["id"]: entry for entry in saved["datasets"]}
    settings = config["acquisition"]
    retry = Retry(total=settings["retries"], backoff_factor=0.5, status_forcelist=[429, 500, 502, 503, 504],
                  respect_retry_after_header=False)
    with requests.Session() as session:
        session.mount("https://", HTTPAdapter(max_retries=retry))
        session.headers["User-Agent"] = settings["user_agent"]
        session.max_redirects = 8
        entries = [
            acquire_source(
                session, root, root / config["paths"]["raw"], source, settings,
                previous.get(source["id"], {}), offline,
            )
            for source in sources
        ]
    manifest = {"schema_version": MANIFEST_VERSION, "generated_at": timestamp(), "datasets": entries}
    write_json(manifest_path, manifest)
    return manifest
