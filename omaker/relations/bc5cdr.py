"""Leitor do BC5CDR (Li et al., 2016) como dados extras de treino do PURE.

O BC5CDR anota químicos, doenças e a relação CID ("o químico induz a doença") por documento, em 1.500 resumos.
A conversão segue a do BioRED (omaker/relations/biored.py): Chemical vira DRUG, Disease vira DISEASE, CID vira
causes, e cada par na mesma frase gera um exemplo. Diferenças que importam:

- o BC5CDR não anota tratamento: um par em que o fármaco trata a doença aparece como sem relação. Por isso, por
  padrão, só os exemplos positivos (causes) entram no treino; `negatives=True` inclui também os no_relation;
- 21 dos 100 resumos de teste do BioRED (e outros da validação) também estão no BC5CDR. Os resumos com PMID da
  validação ou do teste do BioRED são sempre tirados, e a montagem confere que nenhum sobrou.

O corpus é baixado na hora do uso (não fica no repositório): o zip do espelho do BigBio no Hugging Face, numa
revisão fixa e conferido pelo sha256. Uso:

    uv run python -m omaker.relations.bc5cdr --download
"""
from __future__ import annotations

import argparse
import hashlib
from collections import Counter
from pathlib import Path

from omaker.domain.labels import NO_RELATION
from omaker.paths import project_root
from omaker.relations.biored import _extract, _fetch, document_examples, parse_pubtator
from omaker.relations.data import RelationExample

BC5CDR_REVISION = "6ba1463320d003e8232dfa0c3ee9aaa2559998ec"
BC5CDR_URL = f"https://huggingface.co/datasets/bigbio/bc5cdr/resolve/{BC5CDR_REVISION}/CDR_Data.zip"
BC5CDR_SHA256 = "0a359a7f038d283a7b05b084fa73de014e7410e1f5d7034bf3fd01f016fc2444"
FILES = {"train": "CDR_TrainingSet.PubTator.txt", "dev": "CDR_DevelopmentSet.PubTator.txt",
         "test": "CDR_TestSet.PubTator.txt"}
TYPE_MAP = {"Chemical": "DRUG", "Disease": "DISEASE"}
LABEL_MAP = {"CID": "causes"}
DEFAULT_DIR = project_root() / "data" / "bc5cdr"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(dest=DEFAULT_DIR, url: str = BC5CDR_URL, sha256: str = BC5CDR_SHA256, fetch=_fetch) -> Path:
    """Baixa, confere e extrai os três PubTator em dest. Pula o que já existe; um download parcial não conta."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    if all((dest / f).exists() for f in FILES.values()):
        return dest
    zip_path = dest / "CDR_Data.zip"
    if zip_path.exists() and _sha256(zip_path) != sha256:
        zip_path.unlink()
    if not zip_path.exists():
        part = dest / "CDR_Data.zip.part"
        try:
            fetch(url, part)
            if _sha256(part) != sha256:
                raise ValueError(f"sha256 do BC5CDR baixado não confere com {sha256}")
        except BaseException:
            part.unlink(missing_ok=True)
            raise
        part.replace(zip_path)
    _extract(zip_path, dest, FILES.values())
    return dest


def training_examples(directory, exclude_pmids: set[str], negatives: bool = False
                      ) -> tuple[list[RelationExample], dict]:
    """Exemplos dos três conjuntos do BC5CDR, sem os resumos de exclude_pmids. Devolve também um resumo
    (documentos usados e excluídos, contagem por rótulo) para o manifesto do treino."""
    directory = Path(directory)
    missing = [f for f in FILES.values() if not (directory / f).exists()]
    if missing:
        raise FileNotFoundError(f"{directory / missing[0]} não existe. Baixe com: "
                                f"uv run python -m omaker.relations.bc5cdr --download")
    docs = [d for f in FILES.values()
            for d in parse_pubtator((directory / f).read_text(encoding="utf-8"), id_separator="|")]
    kept = [d for d in docs if d.pmid not in exclude_pmids]
    examples = [e for d in kept for e in document_examples(d, TYPE_MAP, LABEL_MAP)
                if negatives or e.relation != NO_RELATION]
    info = {"source": "BC5CDR", "revision": BC5CDR_REVISION, "documents": len(kept),
            "excluded_documents": len(docs) - len(kept), "negatives": negatives,
            "mapping": dict(LABEL_MAP), "types": dict(TYPE_MAP),
            "counts": dict(sorted(Counter(e.relation for e in examples).items()))}
    return examples, info


def main(argv=None) -> Path:
    ap = argparse.ArgumentParser(description="Baixa o BC5CDR (dados extras de treino do PURE).")
    ap.add_argument("--download", action="store_true", help="baixa e extrai o corpus")
    ap.add_argument("--dest", default=str(DEFAULT_DIR))
    args = ap.parse_args(argv)
    if not args.download:
        ap.error("use --download")
    dest = download(args.dest)
    print(f"BC5CDR em {dest}")
    return dest


if __name__ == "__main__":
    main()
