"""PMIDs do PubMed: normalização, listas em arquivo e checagem de sobreposição entre conjuntos.

Corpora biomédicos reaproveitam resumos uns dos outros: 21 dos 100 resumos de teste do BioRED estão no treino ou
na validação do BC5CDR, em que foi treinado o NER opcional. Medir sem esses resumos, e garantir que a validação e
o teste nunca entram no treino, exige comparar PMIDs.
"""
from __future__ import annotations

import re
from pathlib import Path

_PMID = re.compile(r"^(?:pmid)?[\s:_-]*0*(\d+)$", re.IGNORECASE)


def normalize_pmid(value) -> str:
    """'PMID:12345', 'pmid-12345', ' 0012345 ' e 12345 viram '12345'."""
    match = _PMID.match(str(value).strip())
    if not match:
        raise ValueError(f"PMID inválido: {value!r}")
    return match.group(1)


def read_pmids(path) -> frozenset[str]:
    """Um PMID por linha; linhas vazias e as que começam com # são ignoradas."""
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return frozenset(normalize_pmid(line) for line in lines if line.strip() and not line.lstrip().startswith("#"))


def check_disjoint(parts: dict[str, set[str]]) -> None:
    """Falha se um PMID aparece em mais de um conjunto (por exemplo, treino e teste)."""
    names = list(parts)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            shared = sorted(set(parts[a]) & set(parts[b]))
            if shared:
                raise ValueError(f"{len(shared)} PMID(s) em '{a}' e em '{b}' ao mesmo tempo (vazamento): "
                                 f"{', '.join(shared[:10])}")
