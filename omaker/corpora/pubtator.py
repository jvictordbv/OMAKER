"""Formato PubTator (BioRED, BC5CDR): documentos com título, resumo, menções com offsets e relações entre ids.

Fica fora de `relations` e de `evaluation` porque os dois leem os mesmos arquivos (DT-02).
"""
from __future__ import annotations

from dataclasses import dataclass

# Arquivos da divisão oficial do BioRED, dentro do zip publicado pelo NCBI.
BIORED_FILES = {"train": "Train.PubTator", "dev": "Dev.PubTator", "test": "Test.PubTator"}
# Arquivos do BC5CDR (CDR.Corpus.v010516), dentro do zip do espelho do BigBio.
BC5CDR_FILES = {"train": "CDR_TrainingSet.PubTator.txt", "dev": "CDR_DevelopmentSet.PubTator.txt",
                "test": "CDR_TestSet.PubTator.txt"}


@dataclass(frozen=True)
class Mention:
    start: int
    end: int
    text: str
    type: str
    ids: tuple[str, ...]


@dataclass(frozen=True)
class Document:
    pmid: str
    text: str
    mentions: tuple[Mention, ...]
    relations: tuple[tuple[str, str, str], ...]   # (tipo, id1, id2)


def parse_pubtator(content: str, id_separator: str = ",") -> list[Document]:
    """id_separator: vírgula no BioRED (cujos ids de variante contêm "|"), barra vertical no BC5CDR."""
    docs: dict[str, dict] = {}
    for line in content.splitlines():
        if not line.strip():
            continue
        head = line[:30]
        if "|t|" in head or "|a|" in head:
            pmid, kind, body = line.split("|", 2)
            docs.setdefault(pmid, {"t": "", "a": "", "m": [], "r": []})[kind] = body
            continue
        fields = line.split("\t")
        doc = docs.setdefault(fields[0], {"t": "", "a": "", "m": [], "r": []})
        if len(fields) in (6, 7):   # 7: menção composta do BC5CDR (a última coluna repete os nomes)
            doc["m"].append(fields[:6])
        elif len(fields) in (4, 5) and not fields[1].isdigit():   # 5 no BioRED (novidade), 4 no BC5CDR
            doc["r"].append((fields[1], fields[2], fields[3]))
        else:
            raise ValueError(f"PMID {fields[0]}: linha com {len(fields)} campos: {line[:80]!r}")

    out = []
    for pmid, d in docs.items():
        text = d["t"] + " " + d["a"]
        mentions = []
        for _, s, e, mtext, mtype, ids in d["m"]:
            start, end = int(s), int(e)
            if text[start:end] != mtext:
                raise ValueError(f"PMID {pmid}: offsets {start}-{end} não batem com '{mtext}'")
            mentions.append(Mention(start, end, mtext, mtype, concept_ids(ids, id_separator)))
        known = {i for m in mentions for i in m.ids}
        for rtype, id1, id2 in d["r"]:
            if id1 not in known or id2 not in known:
                raise ValueError(f"PMID {pmid}: relação {rtype} entre {id1} e {id2} cita id sem menção no texto")
        out.append(Document(pmid, text, tuple(mentions), tuple(d["r"])))
    return out


def concept_ids(field: str, separator: str = ",") -> tuple[str, ...]:
    """Ids de conceito de uma menção; -1 (BC5CDR) quer dizer "sem id"."""
    return tuple(i for i in (x.strip() for x in field.split(separator)) if i and i != "-1")
