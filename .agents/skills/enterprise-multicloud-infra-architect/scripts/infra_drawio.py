#!/usr/bin/env python3
"""Helper for the enterprise-multicloud-infra-architect skill.

Subcommands:
  scaffold <file.drawio> [--title T] [--force]   create the 8 standard empty pages
  set-page <file.drawio> <page> <xml_file>       offline fallback for mcp__drawio__set_page
  validate <file.drawio>                         structural + infra-completeness checks

Standard library only. Pages are stored uncompressed so the drawio MCP
get_page/set_page tools and git diffs both work.
"""
from __future__ import annotations

import argparse
import base64
import ipaddress
import re
import sys
import uuid
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path
from urllib.parse import unquote

PAGES = [
    "01-Multi-Cloud-Overview",
    "02-Network-Topology-IP-Plan",
    "03-Hybrid-Interconnect-DNS",
    "04-Edge-Ingress-Egress",
    "05-Security-Identity-Zones",
    "06-Compute-Platform",
    "07-Data-Storage-DR",
    "08-Observability-Governance",
]

# infraType tokens each page is expected to contain (WARN if missing).
PAGE_EXPECTATIONS = {
    0: {"cloud", "circuit", "legend", "title"},
    1: {"vpc", "subnet", "legend", "title"},
    2: {"circuit", "dns", "legend", "title"},
    3: {"lb", "firewall", "legend", "title"},
    4: {"firewall", "idp", "kms", "legend", "title"},
    5: {"k8s", "legend", "title"},
    6: {"db", "storage", "legend", "title"},
    7: {"siem", "legend", "title"},
}

CIDR_RE = re.compile(r"\b(\d{1,3}(?:\.\d{1,3}){3}/\d{1,2})\b")


def empty_model(title: str, page: str) -> ET.Element:
    model = ET.Element("mxGraphModel", {
        "adaptiveColors": "auto", "grid": "1", "gridSize": "10", "pageWidth": "2400",
        "pageHeight": "1500", "page": "1",
    })
    root = ET.SubElement(model, "root")
    ET.SubElement(root, "mxCell", {"id": "0"})
    ET.SubElement(root, "mxCell", {"id": "1", "parent": "0"})
    pid = page[:2]
    cell = ET.SubElement(root, "mxCell", {
        "id": f"p{pid}-title",
        "value": f"<b>{title} — {page}</b><br>v0.1 · draft",
        "style": "infraType=title;rounded=1;whiteSpace=wrap;html=1;fillColor=#263238;"
                 "fontColor=#ffffff;strokeColor=none;align=left;spacingLeft=12;",
        "vertex": "1", "parent": "1",
    })
    ET.SubElement(cell, "mxGeometry", {"x": "20", "y": "20", "width": "520", "height": "70",
                                       "as": "geometry"})
    return model


def decode_diagram(diagram: ET.Element) -> ET.Element | None:
    model = diagram.find("mxGraphModel")
    if model is not None:
        return model
    text = (diagram.text or "").strip()
    if not text:
        return None
    try:
        raw = zlib.decompress(base64.b64decode(text), -15).decode("utf-8")
        return ET.fromstring(unquote(raw))
    except Exception:  # noqa: BLE001
        return None


def cmd_scaffold(args: argparse.Namespace) -> int:
    out = Path(args.file)
    if out.exists() and not args.force:
        print(f"ERROR: {out} exists (use --force to overwrite)")
        return 1
    mxfile = ET.Element("mxfile", {"host": "drawio-mcp", "type": "device"})
    for name in PAGES:
        d = ET.SubElement(mxfile, "diagram", {"id": uuid.uuid4().hex[:20], "name": name})
        d.append(empty_model(args.title, name))
    out.parent.mkdir(parents=True, exist_ok=True)
    ET.indent(mxfile)
    out.write_text(ET.tostring(mxfile, encoding="unicode"), encoding="utf-8")
    print(f"Created {out} with {len(PAGES)} pages:")
    for i, n in enumerate(PAGES):
        print(f"  [{i}] {n}")
    return 0


def cmd_set_page(args: argparse.Namespace) -> int:
    path = Path(args.file)
    tree = ET.parse(path)
    diagrams = tree.getroot().findall("diagram")
    target = None
    for i, d in enumerate(diagrams):
        if args.page in (str(i), d.get("name"), d.get("id")):
            target = d
            break
    if target is None:
        print(f"ERROR: page '{args.page}' not found")
        return 1
    model = ET.fromstring(Path(args.xml_file).read_text(encoding="utf-8"))
    if model.tag != "mxGraphModel":
        print("ERROR: content root must be <mxGraphModel>")
        return 1
    for child in list(target):
        target.remove(child)
    target.text = None
    target.append(model)
    ET.indent(tree)
    tree.write(path, encoding="unicode")
    print(f"Updated page '{target.get('name')}'")
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    path = Path(args.file)
    errors: list[str] = []
    warns: list[str] = []
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as exc:
        print(f"ERROR: not well-formed XML: {exc}")
        return 1

    diagrams = root.findall("diagram")
    names = [d.get("name") for d in diagrams]
    for p in PAGES:
        if p not in names:
            warns.append(f"standard page missing: {p}")

    all_ids: dict[str, str] = {}
    # (network, page, cell id, ancestor ids of that cell)
    cidrs: list[tuple[ipaddress.IPv4Network, str, str, set[str]]] = []

    for idx, d in enumerate(diagrams):
        pname = d.get("name") or f"page{idx}"
        model = decode_diagram(d)
        if model is None:
            errors.append(f"[{pname}] cannot decode page content")
            continue
        cells = model.findall("./root/mxCell") + model.findall("./root/object/mxCell")
        objects = model.findall("./root/object")
        ids_here: dict[str, ET.Element] = {}
        for c in cells:
            cid = c.get("id")
            if cid is None:
                continue
            if cid in ids_here:
                errors.append(f"[{pname}] duplicate id on page: {cid}")
            ids_here[cid] = c
        for o in objects:
            if o.get("id"):
                ids_here[o.get("id")] = o
        for cid in ids_here:
            if cid in ("0", "1"):
                continue
            if cid in all_ids and all_ids[cid] != pname:
                warns.append(f"[{pname}] id '{cid}' also used on page '{all_ids[cid]}'")
            all_ids.setdefault(cid, pname)

        types: set[str] = set()
        content_cells = 0
        for c in cells:
            style = c.get("style") or ""
            cid = c.get("id")
            if c.get("parent") and c.get("parent") not in ids_here:
                errors.append(f"[{pname}] cell {cid} has unknown parent {c.get('parent')}")
            m = re.search(r"infraType=([a-z0-9_-]+)", style)
            if m:
                types.add(m.group(1))
            if c.get("vertex") == "1":
                content_cells += 1
                if "html=1" not in style:
                    warns.append(f"[{pname}] vertex {cid} missing html=1")
            if c.get("edge") == "1":
                for end in ("source", "target"):
                    ref = c.get(end)
                    if ref is None:
                        warns.append(f"[{pname}] edge {cid} has no {end} (floating)")
                    elif ref not in ids_here:
                        errors.append(f"[{pname}] edge {cid} {end} -> missing cell {ref}")
            value = c.get("value") or ""
            for cidr in CIDR_RE.findall(value):
                try:
                    net = ipaddress.ip_network(cidr, strict=False)
                except ValueError:
                    errors.append(f"[{pname}] invalid CIDR '{cidr}' in {cid}")
                    continue
                if "infraType=vpc" in style or "infraType=subnet" in style:
                    anc: set[str] = set()
                    cur = c.get("parent")
                    while cur and cur in ids_here and cur not in anc:
                        anc.add(cur)
                        cur = ids_here[cur].get("parent")
                    cidrs.append((net, pname, cid or "?", anc))

        if content_cells <= 1:
            errors.append(f"[{pname}] page is empty (only title)")
        exp = PAGE_EXPECTATIONS.get(PAGES.index(pname)) if pname in PAGES else None
        if exp:
            missing = exp - types
            if missing:
                warns.append(f"[{pname}] no element tagged infraType={sorted(missing)}")

    # Overlap check: VPC-vs-VPC and subnet-vs-subnet across different cells.
    seen: set[tuple[str, str]] = set()
    for i, (a, pa, ca, anc_a) in enumerate(cidrs):
        for b, pb, cb, anc_b in cidrs[i + 1:]:
            if ca == cb or pa != pb:
                continue  # same network re-drawn on another page is fine
            # a subnet drawn inside its own VPC container legitimately sits within the VPC CIDR
            nested = (cb in anc_a and a.subnet_of(b)) or (ca in anc_b and b.subnet_of(a))
            if a.overlaps(b) and not nested:
                key = tuple(sorted((str(a), str(b))))
                if key not in seen:
                    seen.add(key)
                    errors.append(f"CIDR overlap: {a} ({pa}/{ca}) vs {b} ({pb}/{cb})")

    for w in warns:
        print(f"WARN : {w}")
    for e in errors:
        print(f"ERROR: {e}")
    print(f"\n{len(diagrams)} pages, {len(errors)} error(s), {len(warns)} warning(s)")
    return 1 if errors else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scaffold")
    s.add_argument("file")
    s.add_argument("--title", default="Multi-Cloud Infrastructure")
    s.add_argument("--force", action="store_true")
    s.set_defaults(func=cmd_scaffold)
    p = sub.add_parser("set-page")
    p.add_argument("file")
    p.add_argument("page")
    p.add_argument("xml_file")
    p.set_defaults(func=cmd_set_page)
    v = sub.add_parser("validate")
    v.add_argument("file")
    v.set_defaults(func=cmd_validate)
    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
