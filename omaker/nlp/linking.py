"""Links drug, disease and symptom names to MeSH codes, so that two names of one concept become one individual.

Only the text and a bundled dictionary are used (omaker/resources/mesh.tsv.gz, built by omaker/nlp/mesh_build.py).
A name that is not in the dictionary is kept as it is: no guess is made.
"""
from __future__ import annotations

import gzip
import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from functools import lru_cache
from pathlib import Path

from omaker.domain.entities import Entity

GREEK = {"α": "alpha", "β": "beta", "γ": "gamma", "δ": "delta", "κ": "kappa", "ω": "omega", "µ": "mu", "μ": "mu"}
# Branches of the dictionary: R for drugs and chemicals, I for diseases and symptoms.
BRANCH = {"DRUG": "R", "DISEASE": "I", "SYMPTOM": "I"}
_PREFERRED_KINDS = ("H", "P")   # heading and the terms of the preferred concept


def name_key(text: str) -> str:
    """Comparison key: no case, accents or punctuation, Greek letters spelled out."""
    text = "".join(GREEK.get(c, c) for c in text)
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().casefold()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def _trim(text: str) -> str:
    """Without loose punctuation, unbalanced brackets or a leading article or preposition."""
    edge = " \t\n,.;:'\"/-"
    text = text.strip(edge)
    for opening, closing in ("()", "[]", "{}"):
        while text.count(opening) != text.count(closing):
            if text.count(opening) > text.count(closing):
                i = text.rfind(opening)
                text = text[:i] if text[:i].strip() else text[i + 1:]
            else:
                i = text.find(closing)
                text = text[:i] + text[i + 1:]
        text = text.strip(edge)
    if text.startswith("(") and text.endswith(")"):
        text = text[1:-1]
    return re.sub(r"^(the|a|an|of|in|with)\s+", "", text, flags=re.IGNORECASE).strip()


def abbreviations(text: str) -> dict[str, str]:
    """Short form -> long form, for definitions such as "type 2 diabetes (T2D)" (Schwartz and Hearst, 2003)."""
    found: dict[str, str] = {}
    for match in re.finditer(r"\(([^()]{2,12})\)", text):
        short = re.split(r"[,;]", match[1])[0].strip()
        if not (2 <= len(short) <= 10 and short[0].isalnum() and any(c.isupper() for c in short)):
            continue
        words = re.split(r"[.;:()]\s", text[:match.start()])[-1].split()
        candidate = " ".join(words[-min(len(short) + 5, len(short) * 2):])
        start = _long_form_start(short, candidate)
        if start is not None and len(candidate[start:].strip()) > len(short):
            found.setdefault(short, candidate[start:].strip())
    return found


def _long_form_start(short: str, candidate: str) -> int | None:
    """Matches the letters of the short form from right to left; its first letter must start a word."""
    j = len(candidate) - 1
    for i in range(len(short) - 1, -1, -1):
        letter = short[i].lower()
        if not letter.isalnum():
            continue
        while j >= 0 and (candidate[j].lower() != letter or (i == 0 and j > 0 and candidate[j - 1].isalnum())):
            j -= 1
        if j < 0:
            return None
        j -= 1
    return j + 1


def _singulars(key: str) -> Iterator[str]:
    head, _, last = key.rpartition(" ")
    for suffix, ending in (("ies", "y"), ("ses", "sis"), ("es", ""), ("s", "")):
        if last.endswith(suffix) and len(last) > len(suffix) + 2 and not (
                suffix == "s" and last.endswith(("ss", "us", "is"))):
            yield f"{head} {last[:-len(suffix)]}{ending}".strip()


def _sorted_words(key: str) -> str:
    return " ".join(sorted(key.split()))


class MeshLinker:
    def __init__(self, rows: Iterable[Sequence[str]]):
        """rows: (code, branches, kind, name)."""
        exact: dict[tuple[str, str], dict[str, int]] = defaultdict(dict)
        for code, branches, kind, name in rows:
            key = name_key(name)
            for branch in branches:
                # A descriptor (D) wins over a supplementary concept (C); then a preferred name wins.
                weight = 2 * code.startswith("D") + (kind in _PREFERRED_KINDS)
                codes = exact[branch, key]
                codes[code] = max(weight, codes.get(code, -1))
        self._exact = {k: self._best(codes) for k, codes in exact.items()}
        any_order: dict[tuple[str, str], dict[str, int]] = defaultdict(dict)
        for (branch, key), codes in exact.items():
            target = any_order[branch, _sorted_words(key)]
            for code, weight in codes.items():
                target[code] = max(weight, target.get(code, -1))
        self._any_order = {k: self._best(codes) for k, codes in any_order.items()}

    @staticmethod
    def _best(codes: Mapping[str, int]) -> str:
        return min(codes, key=lambda code: (-codes[code], code))

    @classmethod
    def load(cls, path: Path) -> MeshLinker:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            return cls([line.rstrip("\n").split("\t") for line in f if not line.startswith("#")])

    def _find(self, name: str, branch: str) -> str | None:
        key = name_key(name)
        if not key:
            return None
        forms = [key, *_singulars(key)]
        for form in forms:
            if (branch, form) in self._exact:
                return self._exact[branch, form]
        if " " in key:
            for form in forms:
                if (branch, _sorted_words(form)) in self._any_order:
                    return self._any_order[branch, _sorted_words(form)]
        return None

    def is_mesh_name(self, name: str, etype: str) -> bool:
        """The name is written in MeSH like this (it is not an abbreviation or a plural)."""
        return (BRANCH.get(etype, ""), name_key(name)) in self._exact

    def link(self, name: str, etype: str, short_forms: Mapping[str, str] | None = None) -> str | None:
        """MeSH code of the name, or None. short_forms: the abbreviations defined in the text."""
        branch = BRANCH.get(etype)
        if branch is None:
            return None
        short_forms = short_forms or {}
        trimmed = _trim(name)
        expanded = re.sub(r"[A-Za-z0-9-]+", lambda m: short_forms.get(m[0], m[0]), trimmed)
        if trimmed in short_forms:
            attempts = [short_forms[trimmed], name, trimmed]
        else:
            attempts = [name, trimmed, expanded]
        return next((code for attempt in attempts if (code := self._find(attempt, branch))), None)


@lru_cache(maxsize=1)
def mesh_linker() -> MeshLinker:
    from omaker.paths import package_resource

    return MeshLinker.load(package_resource("mesh.tsv.gz"))


def unify(entities: list[Entity], triples: list[tuple], text: str, linker: MeshLinker):
    """Joins the names of one concept: (entities, triples, links).

    A name that is in MeSH represents the concept (the longest one, if several are) and the others become its synonyms. Triples are renamed; a repeated
    fact keeps the best confidence, and a relation of a concept with itself is dropped.
    links: {name: {"code": MeSH code or None, "synonyms": [...]}}, only for names with something to say.
    """
    short_forms = abbreviations(text)
    groups: dict[tuple, list[Entity]] = {}
    codes: dict[tuple, str | None] = {}
    for e in entities:
        code = linker.link(e.text, e.type, short_forms)
        key = (BRANCH.get(e.type, e.type), code or name_key(e.text) or e.text.lower())
        groups.setdefault(key, []).append(e)
        codes[key] = code

    kept, links, chosen = [], {}, {}
    for key, group in groups.items():
        main = max(group, key=lambda e: (linker.is_mesh_name(e.text, e.type), len(e.text)))
        kept.append(main)
        synonyms = [e.text for e in group if e is not main]
        if codes[key] or synonyms:
            links[main.text] = {"code": codes[key], "synonyms": synonyms}
        for e in group:
            chosen[e.text.lower()] = main

    best: dict[tuple, tuple] = {}
    for sub, sub_type, rel, obj, obj_type, conf in triples:
        s, o = chosen.get(sub.lower()), chosen.get(obj.lower())
        sub, sub_type = (s.text, s.type) if s else (sub, sub_type)
        obj, obj_type = (o.text, o.type) if o else (obj, obj_type)
        fact = (sub.lower(), rel, obj.lower())
        if sub.lower() != obj.lower() and (fact not in best or (conf or 0) > (best[fact][5] or 0)):
            best[fact] = (sub, sub_type, rel, obj, obj_type, conf)
    return kept, list(best.values()), links
