"""Builds omaker/resources/mesh.tsv.gz, the dictionary used by omaker/nlp/linking.py.

Usage: python -m omaker.nlp.mesh_build FOLDER [--out FILE]
FOLDER has desc2026.gz and supp2026.gz, from https://nlmpubs.nlm.nih.gov/projects/mesh/MESH_FILES/xmlmesh/

Content: the names of the MeSH descriptors of chemicals and diseases, and of the supplementary disease concepts.
The supplementary chemicals stay out: they are most of the file and did not change the BioRED validation result.
"""
from __future__ import annotations

import argparse
import gzip
import io
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from pathlib import Path

HEADER = ("# Courtesy of the U.S. National Library of Medicine: subset of MeSH 2026 (chemicals and diseases). "
          "Columns: code, branches, kind, name.\n")
DISEASE_TREES = ("C", "F03", "F01.145", "F01.700")
Row = tuple[str, str, str, str]


def _records(path: Path, tag: str) -> Iterator[ET.Element]:
    with gzip.open(path, "rb") as f:
        root = None
        for event, element in ET.iterparse(f, events=("start", "end")):
            if root is None:
                root = element
            if event == "end" and element.tag == tag:
                yield element
                root.clear()   # the file has hundreds of MB: frees each record after use


def _names(record: ET.Element, code: str, branches: str, heading: str) -> Iterator[Row]:
    for concept in record.iterfind("ConceptList/Concept"):
        kind = "P" if concept.get("PreferredConceptYN") == "Y" else "N"
        for term in concept.iterfind("TermList/Term"):
            name = term.findtext("String") or ""
            yield code, branches, "H" if name == heading else kind, name


def mesh_rows(descriptors: Path, supplements: Path) -> Iterator[Row]:
    for r in _records(descriptors, "DescriptorRecord"):
        trees = [t.text or "" for t in r.iterfind("TreeNumberList/TreeNumber")]
        branches = "I" * any(t.startswith(DISEASE_TREES) for t in trees) + "R" * any(t.startswith("D") for t in trees)
        if branches:
            yield from _names(r, r.findtext("DescriptorUI") or "", branches, r.findtext("DescriptorName/String") or "")
    for r in _records(supplements, "SupplementalRecord"):
        if r.get("SCRClass") == "3":   # rare diseases
            yield from _names(r, r.findtext("SupplementalRecordUI") or "", "I",
                              r.findtext("SupplementalRecordName/String") or "")


def write(rows: list[Row], out: Path) -> None:
    # mtime=0 and no file name: the same input always gives the same bytes
    with open(out, "wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz, \
            io.TextIOWrapper(gz, encoding="utf-8", newline="\n") as f:
        f.write(HEADER)
        f.writelines("\t".join(row) + "\n" for row in rows)


def main(argv=None) -> None:
    from omaker.paths import package_resource

    ap = argparse.ArgumentParser(description="Gera o dicionário do MeSH usado na ligação de nomes.")
    ap.add_argument("folder", type=Path, help="pasta com desc2026.gz e supp2026.gz")
    ap.add_argument("--out", type=Path, default=package_resource("mesh.tsv.gz"))
    args = ap.parse_args(argv)
    mesh = sorted(set(mesh_rows(args.folder / "desc2026.gz", args.folder / "supp2026.gz")))
    write(mesh, args.out)
    print(f"{len(mesh)} nomes do MeSH, {args.out.stat().st_size / 1e6:.1f} MB em {args.out}")


if __name__ == "__main__":
    main()
