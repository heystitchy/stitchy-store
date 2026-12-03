#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stitchy Store: validate submissions and build catalog.json.

    python3 tools/store.py validate [--base REF]   check every listing and package
    python3 tools/store.py build                   write catalog.json

Standard library only. Packages are read as JSON data and never executed.
The package rules mirror Stitchy's own decoder and importer
(StitchyExtension, ExtensionShare.importData, ExtensionFetcher) plus the
Store's stricter policy (HTTPS only, no secrets, no unknown fields).
"""
import argparse
import base64
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit, parse_qsl

ROOT = Path(__file__).resolve().parent.parent
EXT_DIR = ROOT / "extensions"

# --- Stitchy's limits (Stitchy/Features/Extensions/*.swift) ---------------
PACKAGE_VERSION = 1            # ExtensionShare.Package.stitchyExtensionPackage
FORMAT_VERSION = 2             # StitchyExtension.formatVersion
MAX_PACKAGE_BYTES = 1_000_000  # ExtensionShare.maxImportBytes
MAX_COMPONENTS = 500           # ExtensionShare.maxComponents
MAX_EXTRAS = 12                # ExtraSource.maxCount
MAX_AUTOMATIONS = 10           # ExtAutomation.maxPerExtension
MIN_REFRESH = 30               # DataSource.minimumRefresh
MIN_COOLDOWN = 1               # ExtAutomation.minimumCooldown
MAX_ICON_BYTES = 200_000       # ExtIconImage.maxBytes
ICON_SIDE = 128                # ExtIconImage.side
# The first Stitchy release that reads each extension format.
FORMAT_MIN_STITCHY = {1: "1.3.0", 2: "1.3.0"}

KINDS = {"text", "heading", "image", "icon", "number", "date", "countdown", "progress", "ring",
         "status", "list", "chart", "button", "divider", "container"}
AXES = {"vertical", "horizontal", "grid"}
DESIGNS = {"standard", "rounded", "serif", "monospaced"}
WEIGHTS = {"regular", "medium", "semibold", "bold", "heavy"}
ALIGNS = {"leading", "center", "trailing"}
AUTHS = {"none", "bearer", "apiKeyHeader", "apiKeyQuery"}
OPS = {"equals", "notEquals", "contains", "greater", "less", "isTrue", "isFalse", "exists", "missing", "changes"}
DELIVERIES = {"island", "islandAndNotification"}
# ExtensionShare.sensitive: values under these names must be empty in a package.
SENSITIVE = ["auth", "token", "key", "secret", "password", "passwd", "cookie", "session", "signature", "credential", "bearer"]
SECRET_PATTERNS = [re.compile(p) for p in [
    r"gh[pousr]_[A-Za-z0-9]{30,}", r"github_pat_[A-Za-z0-9_]{40,}", r"\bsk-[A-Za-z0-9_-]{20,}",
    r"\bAKIA[0-9A-Z]{16}\b", r"\bxox[abprs]-[A-Za-z0-9-]{10,}", r"\bAIza[0-9A-Za-z_-]{35}\b",
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----", r"(?i)\bbearer\s+[A-Za-z0-9._~+/-]{16,}",
    r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}",  # JWT
    r"/Users/[^/\s]+/", r"/home/[^/\s]+/", r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
]]

ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SEMVER_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})$")  # Swift .iso8601
UUID_RE = re.compile(r"^[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}$")
GITHUB_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
STATUSES = {"published", "unlisted", "deprecated", "removed"}
PERMISSION_KEYS = ["network", "credentials", "alerts", "openLinks", "remoteImages"]
LISTING_KEYS = {"id", "description", "author", "official", "categories", "tags", "status", "statusReason",
                "permissions", "screenshots", "versions"}
IMAGE_EXT = {".png", ".jpg", ".jpeg"}
MAX_SCREENSHOTS, MAX_IMAGE_BYTES = 6, 2_000_000


def semver(v):
    return tuple(int(x) for x in v.split("."))


def sha256(data):
    return hashlib.sha256(data).hexdigest()


class Errors:
    def __init__(self):
        self.items = []

    def add(self, where, msg):
        self.items.append(f"{where}: {msg}")


# --- Package checks -------------------------------------------------------

def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _is_num(v):
    return (isinstance(v, (int, float))) and not isinstance(v, bool)


TYPES = {
    "str": (lambda v: isinstance(v, str), "a string"),
    "int": (_is_int, "an integer"),
    "num": (_is_num, "a number"),
    "bool": (lambda v: isinstance(v, bool), "true or false"),
    "uuid": (lambda v: isinstance(v, str) and bool(UUID_RE.match(v)), "a UUID"),
    "date": (lambda v: isinstance(v, str) and bool(ISO_RE.match(v)), "an ISO 8601 date"),
    "list": (lambda v: isinstance(v, list), "an array"),
    "obj": (lambda v: isinstance(v, dict), "an object"),
}


def check_fields(obj, where, spec, required, err):
    """Strict: unknown keys are refused, known keys must have the right type."""
    if not isinstance(obj, dict):
        err.add(where, "must be an object")
        return False
    for k in obj:
        if k not in spec:
            err.add(where, f"unknown field '{k}'")
    for k in required:
        if k not in obj:
            err.add(where, f"missing required field '{k}'")
    for k, t in spec.items():
        if k in obj:
            ok, desc = TYPES[t]
            if not ok(obj[k]):
                err.add(where, f"'{k}' must be {desc}")
    return True


EXT_SPEC = {"formatVersion": "int", "id": "uuid", "name": "str", "icon": "str", "iconImage": "str", "summary": "str",
            "enabled": "bool", "dataSource": "obj", "extraSources": "list", "root": "obj", "automations": "list",
            "created": "date", "modified": "date"}
SOURCE_SPEC = {"url": "str", "method": "str", "query": "list", "headers": "list", "auth": "str", "authName": "str",
               "refreshSeconds": "int"}
PAIR_SPEC = {"id": "uuid", "key": "str", "value": "str"}
EXTRA_SPEC = {"id": "uuid", "name": "str", "source": "obj"}
COMP_SPEC = {"id": "uuid", "kind": "str", "binding": "str", "text": "str", "symbol": "str", "style": "obj",
             "children": "list", "axis": "str", "columns": "int", "maxItems": "int", "decimals": "int", "prefix": "str",
             "suffix": "str", "maximum": "num", "statusColors": "obj", "linkURL": "str", "invert": "bool",
             "sortBy": "str", "dedupeBy": "str", "dateFormat": "str"}
STYLE_SPEC = {"design": "str", "fontSize": "num", "weight": "str", "align": "str", "textColor": "str",
              "accentColor": "str", "background": "str", "backgroundOpacity": "num", "borderColor": "str",
              "borderWidth": "num", "cornerRadius": "num", "padding": "num", "spacing": "num", "width": "num",
              "height": "num", "hidden": "bool", "lineLimit": "int"}
AUTO_SPEC = {"id": "uuid", "name": "str", "enabled": "bool", "conditions": "list", "matchAll": "bool",
             "delivery": "str", "title": "str", "message": "str", "cooldownMinutes": "int"}
COND_SPEC = {"id": "uuid", "path": "str", "op": "str", "value": "str"}


def is_sensitive(name):
    n = name.lower()
    return any(s in n for s in SENSITIVE)


def check_source(src, where, err, primary):
    # DataSource uses Swift's synthesized decoder, so every field is required.
    if not check_fields(src, where, SOURCE_SPEC, SOURCE_SPEC.keys(), err):
        return None
    url = src.get("url", "")
    if src.get("method") != "GET":
        err.add(where, "method must be GET (Stitchy only sends GET requests)")
    if src.get("auth") not in AUTHS:
        err.add(where, f"unknown auth '{src.get('auth')}'")
    if not primary and src.get("auth", "none") != "none":
        err.add(where, "only the first API can use a token (Stitchy never sends it to extra APIs)")
    if _is_int(src.get("refreshSeconds")) and src["refreshSeconds"] < MIN_REFRESH:
        err.add(where, f"refreshSeconds must be at least {MIN_REFRESH}")
    for kind in ("query", "headers"):
        for i, p in enumerate(src.get(kind) or []):
            w = f"{where}.{kind}[{i}]"
            if check_fields(p, w, PAIR_SPEC, PAIR_SPEC.keys(), err) and is_sensitive(p.get("key", "")) and p.get("value"):
                err.add(w, f"'{p['key']}' looks like a secret; its value must be empty (Stitchy's export blanks it)")
    if not isinstance(url, str):
        return None
    # Data may only fill the path; scheme and host must be written out (ExtTemplate.resolveURL).
    m = re.match(r"^([A-Za-z][A-Za-z0-9+.-]*)://([^/]*)(/.*)?$", url)
    if not m:
        err.add(where, f"url must be a full https:// address, got '{url}'")
        return None
    scheme, authority = m.group(1).lower(), m.group(2)
    if scheme != "https":
        err.add(where, "url must use https:// (the Store does not accept http, even for localhost)")
    if "{" in authority or "}" in authority:
        err.add(where, "url host cannot contain {templates}")
    if "@" in authority:
        err.add(where, "url must not contain a user name or password")
    host = authority.rsplit(":", 1)[0].lower() if not authority.startswith("[") else authority
    if host in ("", "localhost", "127.0.0.1", "[::1]") or host.endswith(".local") or host.endswith(".localhost"):
        err.add(where, f"url host '{host}' is not a public address")
    if primary and "{" in url:
        err.add(where, "the first API's url cannot use {templates} (there is no data yet)")
    for k, v in parse_qsl(urlsplit(url).query, keep_blank_values=True):
        if is_sensitive(k) and v:
            err.add(where, f"url query '{k}' looks like a secret; its value must be empty")
    return host


def walk_components(comp, where, err, stats, depth=0):
    stats["count"] += 1
    if depth > 40:
        err.add(where, "components are nested too deeply")
        return
    if not check_fields(comp, where, COMP_SPEC, ["kind"], err):
        return
    kind = comp.get("kind")
    if kind not in KINDS:
        err.add(where, f"unknown component kind '{kind}'")
    if "axis" in comp and comp["axis"] not in AXES:
        err.add(where, f"unknown axis '{comp['axis']}'")
    if "style" in comp and check_fields(comp["style"], where + ".style", STYLE_SPEC, [], err):
        st = comp["style"]
        for k, allowed in (("design", DESIGNS), ("weight", WEIGHTS), ("align", ALIGNS)):
            if k in st and st[k] not in allowed:
                err.add(where + ".style", f"unknown {k} '{st[k]}'")
    if isinstance(comp.get("statusColors"), dict) and not all(isinstance(v, str) for v in comp["statusColors"].values()):
        err.add(where, "statusColors values must be strings")
    link = comp.get("linkURL", "")
    if isinstance(link, str) and link:
        stats["links"] = True
        if not (link.startswith("https://") or link.startswith("{")):
            err.add(where, "linkURL must start with https:// or a {path} (Stitchy opens https links only)")
    if kind == "button":
        stats["links"] = True
    if kind == "image":
        stats["images"] = True
    children = comp.get("children", [])
    if children and kind not in ("container", "list"):
        err.add(where, f"a {kind} cannot have children")
    if isinstance(children, list):
        for i, c in enumerate(children):
            walk_components(c, f"{where}.children[{i}]", err, stats, depth + 1)


def png_size(data):
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        return None
    return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")


def jpeg_ok(data):
    return data[:3] == b"\xff\xd8\xff"


def scan_strings(value, where, err):
    if isinstance(value, dict):
        for k, v in value.items():
            if k != "iconImage":
                scan_strings(v, f"{where}.{k}", err)
    elif isinstance(value, list):
        for i, v in enumerate(value):
            scan_strings(v, f"{where}[{i}]", err)
    elif isinstance(value, str):
        for p in SECRET_PATTERNS:
            if p.search(value):
                err.add(where, f"looks like a secret or personal data (matches {p.pattern!r})")
                break


def check_package(data, where, err):
    """Returns derived facts (name, summary, icon, permissions, formatVersion) or None."""
    if len(data) > MAX_PACKAGE_BYTES:
        err.add(where, f"package is {len(data)} bytes; Stitchy imports at most {MAX_PACKAGE_BYTES}")
        return None
    try:
        pkg = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        err.add(where, f"not valid UTF-8 JSON ({e})")
        return None
    n_before = len(err.items)
    if not check_fields(pkg, where, {"stitchyExtensionPackage": "int", "exported": "date", "extension": "obj"},
                        ["stitchyExtensionPackage", "exported", "extension"], err):
        return None
    if pkg.get("stitchyExtensionPackage") != PACKAGE_VERSION:
        err.add(where, f"stitchyExtensionPackage must be {PACKAGE_VERSION}")
    ext = pkg.get("extension")
    if not isinstance(ext, dict):
        return None
    w = where + ".extension"
    check_fields(ext, w, EXT_SPEC, ["id", "name", "root"], err)
    fmt = ext.get("formatVersion", 1)
    if not _is_int(fmt) or not 1 <= fmt <= FORMAT_VERSION:
        err.add(w, f"formatVersion must be 1…{FORMAT_VERSION}")
        fmt = FORMAT_VERSION
    name = ext.get("name", "") if isinstance(ext.get("name"), str) else ""
    if not name.strip() or len(name.strip()) > 60 or name != name.strip():
        err.add(w, "name must be 1–60 characters with no leading or trailing spaces")
    if isinstance(ext.get("summary"), str) and len(ext["summary"]) > 200:
        err.add(w, "summary must be at most 200 characters")

    icon = {"symbol": ext.get("icon", "puzzlepiece.extension.fill")}
    if isinstance(ext.get("iconImage"), str):
        try:
            img = base64.b64decode(ext["iconImage"], validate=True)
        except ValueError:
            img = b""
        if len(img) > MAX_ICON_BYTES or png_size(img) != (ICON_SIDE, ICON_SIDE):
            err.add(w, f"iconImage must be a {ICON_SIDE}×{ICON_SIDE} PNG of at most {MAX_ICON_BYTES} bytes")
        icon = {"image": True, "symbol": icon["symbol"]}

    hosts, credentials = set(), "none"
    if isinstance(ext.get("dataSource"), dict):
        h = check_source(ext["dataSource"], w + ".dataSource", err, primary=True)
        if h:
            hosts.add(h)
        credentials = ext["dataSource"].get("auth", "none") if ext["dataSource"].get("auth") in AUTHS else "none"
    extras = ext.get("extraSources", [])
    if isinstance(extras, list):
        if extras and "dataSource" not in ext:
            err.add(w, "extraSources need a dataSource")
        if len(extras) > MAX_EXTRAS:
            err.add(w, f"at most {MAX_EXTRAS} extraSources")
        names = set()
        for i, x in enumerate(extras):
            xw = f"{w}.extraSources[{i}]"
            if not check_fields(x, xw, EXTRA_SPEC, EXTRA_SPEC.keys(), err):
                continue
            nm = x.get("name", "")
            if not isinstance(nm, str) or not re.fullmatch(r"[a-z0-9_]{1,20}", nm):
                err.add(xw, "name must be 1–20 lowercase letters, digits or _")
            elif nm in names:
                err.add(xw, f"duplicate name '{nm}'")
            names.add(nm)
            if isinstance(x.get("source"), dict):
                h = check_source(x["source"], xw + ".source", err, primary=False)
                if h:
                    hosts.add(h)

    stats = {"count": 0, "links": False, "images": False}
    root = ext.get("root")
    if isinstance(root, dict):
        if root.get("kind") != "container":
            err.add(w + ".root", "root must be a container")
        walk_components(root, w + ".root", err, stats)
        if stats["count"] > MAX_COMPONENTS:
            err.add(w, f"{stats['count']} components; Stitchy imports at most {MAX_COMPONENTS}")

    alerts = "none"
    autos = ext.get("automations", [])
    if isinstance(autos, list):
        if len(autos) > MAX_AUTOMATIONS:
            err.add(w, f"at most {MAX_AUTOMATIONS} automations")
        for i, a in enumerate(autos):
            aw = f"{w}.automations[{i}]"
            if not check_fields(a, aw, AUTO_SPEC, AUTO_SPEC.keys(), err):
                continue
            if a.get("delivery") not in DELIVERIES:
                err.add(aw, f"unknown delivery '{a.get('delivery')}'")
            elif a["delivery"] == "islandAndNotification":
                alerts = "islandAndNotification"
            elif alerts == "none":
                alerts = "island"
            if _is_int(a.get("cooldownMinutes")) and a["cooldownMinutes"] < MIN_COOLDOWN:
                err.add(aw, f"cooldownMinutes must be at least {MIN_COOLDOWN}")
            for j, c in enumerate(a.get("conditions") or []):
                cw = f"{aw}.conditions[{j}]"
                if check_fields(c, cw, COND_SPEC, COND_SPEC.keys(), err) and c.get("op") not in OPS:
                    err.add(cw, f"unknown op '{c.get('op')}'")

    scan_strings(pkg, where, err)
    if len(err.items) > n_before:
        return None
    return {
        "name": name, "summary": ext.get("summary", ""), "icon": icon, "formatVersion": fmt,
        "components": stats["count"],
        "permissions": {"network": sorted(hosts), "credentials": credentials, "alerts": alerts,
                        "openLinks": stats["links"], "remoteImages": stats["images"]},
    }


# --- Listing checks -------------------------------------------------------

def load_json(path, err):
    try:
        return json.loads(path.read_text("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        err.add(str(path.relative_to(ROOT)), f"unreadable JSON ({e})")
        return None


def check_image(path, where, err):
    data = path.read_bytes()
    if path.suffix.lower() not in IMAGE_EXT or len(data) > MAX_IMAGE_BYTES:
        err.add(where, f"must be a PNG or JPEG of at most {MAX_IMAGE_BYTES} bytes")
    elif path.suffix.lower() == ".png" and not png_size(data):
        err.add(where, "is not a valid PNG")
    elif path.suffix.lower() != ".png" and not jpeg_ok(data):
        err.add(where, "is not a valid JPEG")


def check_listing(d, store, err):
    """Validates extensions/<id>/ and returns the catalog entry (or None)."""
    where = str(d.relative_to(ROOT))
    lp = d / "listing.json"
    if not lp.is_file():
        err.add(where, "missing listing.json")
        return None
    listing = load_json(lp, err)
    if listing is None:
        return None
    n_before = len(err.items)
    lw = where + "/listing.json"
    spec = {"id": "str", "description": "str", "author": "obj", "official": "bool", "categories": "list",
            "tags": "list", "status": "str", "statusReason": "str", "permissions": "obj", "screenshots": "list",
            "versions": "list"}
    check_fields(listing, lw, spec, ["id", "description", "author", "categories", "tags", "status", "permissions",
                                     "versions"], err)
    lid = listing.get("id")
    if lid != d.name or not isinstance(lid, str) or not ID_RE.match(lid) or len(lid) > 40:
        err.add(lw, "id must match the folder name: lowercase letters, digits and hyphens, at most 40")
    desc = listing.get("description", "")
    if isinstance(desc, str) and not 20 <= len(desc) <= 4000:
        err.add(lw, "description must be 20–4000 characters")

    author = listing.get("author") if isinstance(listing.get("author"), dict) else {}
    check_fields(author, lw + ".author", {"name": "str", "github": "str", "url": "str", "image": "str"},
                 ["name", "github"], err)
    if not (isinstance(author.get("name"), str) and 1 <= len(author["name"].strip()) <= 60):
        err.add(lw + ".author", "name must be 1–60 characters")
    if not (isinstance(author.get("github"), str) and GITHUB_RE.match(author["github"])):
        err.add(lw + ".author", "github must be a GitHub user name")
    if isinstance(author.get("url"), str) and not author["url"].startswith("https://"):
        err.add(lw + ".author", "url must start with https://")
    if isinstance(author.get("image"), str):
        ip = d / author["image"]
        if "/" in author["image"] or not ip.is_file():
            err.add(lw + ".author", "image must name a file in this folder, e.g. author.png")
        else:
            check_image(ip, f"{where}/{author['image']}", err)
    official = listing.get("official", False)
    if official and author.get("github") not in store["officialAuthors"]:
        err.add(lw, "official is reserved for the Stitchy team")

    cats = {c["id"] for c in store["categories"]}
    cl = listing.get("categories") if isinstance(listing.get("categories"), list) else []
    if not 1 <= len(cl) <= 3 or any(c not in cats for c in cl) or len(set(cl)) != len(cl):
        err.add(lw, f"categories: 1–3 of {sorted(cats)}")
    tl = listing.get("tags") if isinstance(listing.get("tags"), list) else []
    if len(tl) > 10 or len(set(tl)) != len(tl) or any(not isinstance(t, str) or not ID_RE.match(t) or len(t) > 24 for t in tl):
        err.add(lw, "tags: at most 10 unique lowercase-hyphenated words of up to 24 characters")
    status = listing.get("status")
    if status not in STATUSES:
        err.add(lw, f"status must be one of {sorted(STATUSES)}")
    if status in ("deprecated", "removed") and not listing.get("statusReason"):
        err.add(lw, f"a {status} listing needs a statusReason")

    shots = listing.get("screenshots") if isinstance(listing.get("screenshots"), list) else []
    if len(shots) > MAX_SCREENSHOTS:
        err.add(lw, f"at most {MAX_SCREENSHOTS} screenshots")
    for s in shots:
        if not (isinstance(s, str) and re.fullmatch(r"screenshots/[A-Za-z0-9._-]+", s) and (d / s).is_file()):
            err.add(lw, f"screenshot '{s}' must be a file under screenshots/")
        else:
            check_image(d / s, f"{where}/{s}", err)

    # Every file in the folder must be expected.
    allowed = {"listing.json"} | {s for s in shots if isinstance(s, str)}
    if isinstance(author.get("image"), str):
        allowed.add(author["image"])
    versions = listing.get("versions") if isinstance(listing.get("versions"), list) else []
    allowed |= {f"packages/{v.get('version')}.stitchyext" for v in versions if isinstance(v, dict)}
    for f in sorted(p for p in d.rglob("*") if p.is_file()):
        rel = f.relative_to(d).as_posix()
        if rel not in allowed and rel != ".DS_Store":
            err.add(f"{where}/{rel}", "unexpected file (only listing.json, packages/<version>.stitchyext, "
                                      "screenshots/ and an author image belong here)")

    if not versions:
        err.add(lw, "versions must list at least one version")
    entries, prev = [], None
    for i, v in enumerate(versions):
        vw = f"{lw}.versions[{i}]"
        if not check_fields(v, vw, {"version": "str", "date": "str", "notes": "str", "stitchy": "obj", "sha256": "str"},
                            ["version", "date", "notes", "stitchy", "sha256"], err):
            continue
        ver = v.get("version", "")
        if not isinstance(ver, str) or not SEMVER_RE.match(ver):
            err.add(vw, "version must be MAJOR.MINOR.PATCH")
            continue
        if prev and semver(ver) <= semver(prev):
            err.add(vw, f"versions must go up: {ver} after {prev}")
        prev = ver
        if not (isinstance(v.get("date"), str) and DATE_RE.match(v["date"])):
            err.add(vw, "date must be YYYY-MM-DD")
        stz = v.get("stitchy") if isinstance(v.get("stitchy"), dict) else {}
        check_fields(stz, vw + ".stitchy", {"min": "str", "max": "str"}, ["min"], err)
        for k in ("min", "max"):
            if k in stz and not (isinstance(stz[k], str) and SEMVER_RE.match(stz[k])):
                err.add(vw + ".stitchy", f"{k} must be MAJOR.MINOR.PATCH")
        pp = d / "packages" / f"{ver}.stitchyext"
        if not pp.is_file():
            if status != "removed":
                err.add(vw, f"missing package packages/{ver}.stitchyext")
            continue
        data = pp.read_bytes()
        digest = sha256(data)
        if v.get("sha256") != digest:
            err.add(vw, f"sha256 does not match packages/{ver}.stitchyext (it is {digest})")
        facts = check_package(data, f"{where}/packages/{ver}.stitchyext", err)
        if facts is None:
            continue
        need = FORMAT_MIN_STITCHY[facts["formatVersion"]]
        if SEMVER_RE.match(stz.get("min", "") or "") and semver(stz["min"]) < semver(need):
            err.add(vw + ".stitchy", f"min must be at least {need} for extension format {facts['formatVersion']}")
        if SEMVER_RE.match(stz.get("max", "") or "") and SEMVER_RE.match(stz.get("min", "") or "") \
                and semver(stz["max"]) < semver(stz["min"]):
            err.add(vw + ".stitchy", "max is below min")
        entries.append((v, pp, digest, len(data), facts))

    # Declared permissions must equal what the current package actually does.
    if entries:
        actual = entries[-1][4]["permissions"]
        declared = listing.get("permissions")
        if declared != actual:
            err.add(lw, "permissions do not match the package. Declare exactly:\n    "
                    + json.dumps(actual, indent=None))
    if len(err.items) > n_before:
        return None
    if not entries:
        # A removed listing whose packages were taken down still tells Stitchy to flag installed copies.
        return {"id": lid, "status": status, "statusReason": listing.get("statusReason", "")} if status == "removed" else None

    v, pp, digest, size, facts = entries[-1]
    base = store["downloadBase"]
    rel = lambda p: p.relative_to(ROOT).as_posix()
    icon = dict(facts["icon"])
    if icon.pop("image", False):
        icon["image"] = "embedded"  # the PNG travels inside the package (iconImage)
    return {
        "id": lid,
        "name": facts["name"],
        "summary": facts["summary"],
        "description": desc,
        "author": {k: author[k] for k in ("name", "github", "url") if k in author}
                  | ({"image": base + rel(d / author["image"])} if "image" in author else {}),
        "official": bool(official),
        "icon": icon,
        "categories": cl,
        "tags": tl,
        "screenshots": [base + rel(d / s) for s in shots],
        "status": status,
        **({"statusReason": listing["statusReason"]} if "statusReason" in listing else {}),
        "featured": lid in store["featured"],
        "published": versions[0]["date"],
        "updated": v["date"],
        "version": v["version"],
        "stitchy": v["stitchy"],
        "formatVersion": facts["formatVersion"],
        "components": facts["components"],
        "permissions": facts["permissions"],
        "download": {"url": base + rel(pp), "sha256": digest, "size": size},
        "versions": [{"version": e[0]["version"], "date": e[0]["date"], "notes": e[0]["notes"],
                      "stitchy": e[0]["stitchy"], "sha256": e[2], "url": base + rel(e[1])} for e in entries],
    }


def check_store(store, err):
    check_fields(store, "store.json", {"name": "str", "repository": "str", "downloadBase": "str",
                                       "officialAuthors": "list", "categories": "list", "featured": "list"},
                 ["name", "repository", "downloadBase", "officialAuthors", "categories", "featured"], err)


def collect(err):
    store = load_json(ROOT / "store.json", err)
    if store is None:
        return None, []
    check_store(store, err)
    if err.items:
        return store, []
    dirs = sorted(p for p in EXT_DIR.iterdir() if p.is_dir()) if EXT_DIR.is_dir() else []
    for p in EXT_DIR.iterdir() if EXT_DIR.is_dir() else []:
        if p.is_file() and p.name != ".DS_Store":
            err.add(str(p.relative_to(ROOT)), "only folders belong in extensions/")
    entries = [e for e in (check_listing(d, store, err) for d in dirs) if e]

    # Duplicates across listings.
    seen_names, seen_hashes = {}, {}
    for e in (e for e in entries if "name" in e):
        key = re.sub(r"[^a-z0-9]", "", e["name"].lower())
        if key in seen_names:
            err.add(f"extensions/{e['id']}", f"name '{e['name']}' duplicates extensions/{seen_names[key]}")
        seen_names.setdefault(key, e["id"])
        for v in e["versions"]:
            if v["sha256"] in seen_hashes and seen_hashes[v["sha256"]] != e["id"]:
                err.add(f"extensions/{e['id']}", f"package {v['version']} is identical to one in extensions/{seen_hashes[v['sha256']]}")
            seen_hashes.setdefault(v["sha256"], e["id"])
    for fid in store["featured"]:
        if fid not in {e["id"] for e in entries}:
            err.add("store.json", f"featured '{fid}' is not a valid listing")
    return store, entries


def check_against_base(base, err):
    """Published versions are immutable, and listings are never deleted (use status: removed)."""
    def git(*args):
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=False)
    r = git("ls-tree", "-r", "--name-only", base, "extensions/")
    if r.returncode:
        err.add("--base", f"cannot read {base}: {r.stderr.decode().strip()}")
        return
    for path in r.stdout.decode().splitlines():
        if path.endswith("/listing.json"):
            if not (ROOT / path).is_file():
                err.add(path, "listings cannot be deleted; set status to removed instead")
                continue
            try:
                old = json.loads(git("show", f"{base}:{path}").stdout)
                new = json.loads((ROOT / path).read_text("utf-8"))
            except (json.JSONDecodeError, OSError):
                continue
            new_versions = {v.get("version"): v for v in new.get("versions", []) if isinstance(v, dict)}
            for v in old.get("versions", []):
                if new_versions.get(v.get("version")) != v:
                    err.add(path, f"published version {v.get('version')} cannot be changed or removed")
        elif path.endswith(".stitchyext"):
            cur = ROOT / path
            listing = cur.parent.parent / "listing.json"
            removed = listing.is_file() and json.loads(listing.read_text("utf-8")).get("status") == "removed"
            if not cur.is_file():
                if not removed:
                    err.add(path, "published packages cannot be deleted (only from a removed listing)")
            elif cur.read_bytes() != git("show", f"{base}:{path}").stdout:
                err.add(path, "published packages cannot be changed; publish a new version instead")


def build_catalog(store, entries):
    return {
        "schemaVersion": 1,
        "name": store["name"],
        "repository": store["repository"],
        "categories": store["categories"],
        "extensions": entries,
    }


def dump(obj):
    return json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=False) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate", help="check every listing and package")
    v.add_argument("--base", help="git ref to compare against (published versions are immutable)")
    v.add_argument("--check-catalog", action="store_true", help="also fail if catalog.json is out of date")
    sub.add_parser("build", help="write catalog.json")
    args = ap.parse_args(argv)

    err = Errors()
    store, entries = collect(err)
    if args.cmd == "validate" and args.base:
        check_against_base(args.base, err)
    if err.items:
        print(f"✗ {len(err.items)} problem(s):", file=sys.stderr)
        for e in err.items:
            print(f"  - {e}", file=sys.stderr)
        return 1
    text = dump(build_catalog(store, entries))
    if args.cmd == "build":
        (ROOT / "catalog.json").write_text(text, "utf-8")
        print(f"✓ wrote catalog.json with {len(entries)} extension(s)")
    else:
        if args.check_catalog:
            cur = (ROOT / "catalog.json").read_text("utf-8") if (ROOT / "catalog.json").is_file() else ""
            if cur != text:
                print("✗ catalog.json is out of date: run python3 tools/store.py build", file=sys.stderr)
                return 1
        print(f"✓ {len(entries)} extension(s) valid")
    return 0


if __name__ == "__main__":
    sys.exit(main())
