"""Checagens de integridade dos corpora PubTator, inspiradas nos testes do BigBio (Fries et al., 2022).

O leitor (`omaker.corpora.pubtator`) já recusa offsets que não batem com o texto e relações que citam um id sem
menção. Aqui entram as checagens que olham o arquivo inteiro ou mais de um arquivo:

- erros (o corpus não serve como está): linha malformada, PMID inválido, documento repetido, relação repetida,
  PMID em mais de uma divisão do mesmo corpus;
- avisos (o corpus serve, mas convém saber), somados por arquivo: menção sem id de conceito, menção repetida e
  relação de um id com ele mesmo (o BioRED oficial tem 4, todas entre genes, fora dos pares químico e doença);
- cruzamento entre corpora: resumos do BioRED que também estão no BC5CDR, conferidos contra a lista usada nas
  avaliações sem vazamento (`omaker/evaluation/gold/biored_test_em_bc5cdr.txt`).

Uso (sai com código 1 se houver erro):

    uv run python -m omaker.corpora.integrity [--data data] [--download]
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from omaker.corpora.pubtator import BC5CDR_FILES, BIORED_FILES, parse_pubtator
from omaker.domain.pmids import normalize_pmid, read_pmids

# Nome da pasta em data/, arquivos por divisão e separador de ids de conceito (os ids de variante do BioRED têm "|").
CORPORA = {"biored": (BIORED_FILES, ","), "bc5cdr": (BC5CDR_FILES, "|")}
LEAK_LIST = Path(__file__).resolve().parents[1] / "evaluation" / "gold" / "biored_test_em_bc5cdr.txt"


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    info: list[str] = field(default_factory=list)


@dataclass
class FileSummary:
    pmids: set[str]
    documents: int
    mentions: int
    relations: int


def check_pubtator(content: str, name: str, id_separator: str, report: Report) -> FileSummary:
    """Checa um arquivo PubTator e devolve os PMIDs e as contagens (vazios se o arquivo não pôde ser lido)."""
    titles = Counter(line.split("|", 1)[0] for line in content.splitlines() if "|t|" in line[:30])
    for pmid, n in sorted(titles.items()):
        if n > 1:
            report.errors.append(f"{name}: documento {pmid} aparece {n} vezes")
    try:
        docs = parse_pubtator(content, id_separator)
    except ValueError as exc:
        report.errors.append(f"{name}: {exc}")
        return FileSummary(set(), 0, 0, 0)

    pmids: set[str] = set()
    warned: dict[str, list[tuple[str, int]]] = {}
    for doc in docs:
        try:
            pmid = normalize_pmid(doc.pmid)
        except ValueError:
            report.errors.append(f"{name}: PMID inválido {doc.pmid!r}")
            continue
        if pmid != doc.pmid:
            report.errors.append(f"{name}: PMID {doc.pmid!r} fora da forma numérica ({pmid})")
        pmids.add(pmid)
        seen_relations = Counter((rtype, frozenset((a, b))) for rtype, a, b in doc.relations)
        for (rtype, pair), n in seen_relations.items():
            if n > 1:
                report.errors.append(f"{name}: PMID {doc.pmid}: relação {rtype} {sorted(pair)} repetida {n} vezes")
        found = {
            "relação(ões) de um id com ele mesmo": sum(1 for _, a, b in doc.relations if a == b),
            "menção(ões) sem id de conceito": sum(1 for m in doc.mentions if not m.ids),
            "menção(ões) repetida(s)": sum(n - 1 for n in Counter((m.start, m.end, m.type) for m in doc.mentions).values()),
        }
        for kind, n in found.items():
            if n:
                warned.setdefault(kind, []).append((doc.pmid, n))
    for kind, hits in warned.items():
        examples = ", ".join(pmid for pmid, _ in hits[:3])
        report.warnings.append(f"{name}: {sum(n for _, n in hits)} {kind} em {len(hits)} documento(s) "
                               f"(por exemplo PMID {examples})")
    return FileSummary(pmids, len(docs), sum(len(d.mentions) for d in docs), sum(len(d.relations) for d in docs))


def check_corpus(directory, files: dict[str, str], id_separator: str, report: Report, label: str = "") -> dict:
    """Checa as divisões de um corpus e a separação entre elas. Devolve {divisão: PMIDs}."""
    directory = Path(directory)
    label = label or directory.name
    pmids = {}
    for part, filename in files.items():
        path = directory / filename
        if not path.exists():
            report.errors.append(f"{label}: {filename} não existe em {directory}")
            continue
        summary = check_pubtator(path.read_text(encoding="utf-8"), f"{label}/{part}", id_separator, report)
        pmids[part] = summary.pmids
        report.info.append(f"{label}/{part}: {summary.documents} documentos, {summary.mentions} menções, "
                           f"{summary.relations} relações")
    names = list(pmids)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            shared = sorted(pmids[a] & pmids[b])
            if shared:
                report.errors.append(f"{label}: {len(shared)} PMID(s) em '{a}' e em '{b}' ao mesmo tempo: "
                                     f"{', '.join(shared[:10])}")
    return pmids


def check_cross(biored: dict, bc5cdr: dict, report: Report, leak_list=LEAK_LIST) -> None:
    """Resumos do BioRED que também estão no BC5CDR; a lista de vazamento das avaliações tem de bater."""
    bc5_all = set().union(*bc5cdr.values()) if bc5cdr else set()
    for part, pmids in biored.items():
        report.info.append(f"biored/{part} com PMID também no BC5CDR: {len(pmids & bc5_all)}")
    if "test" in biored and {"train", "dev"} <= set(bc5cdr):
        expected = biored["test"] & (bc5cdr["train"] | bc5cdr["dev"])
        listed = set(read_pmids(leak_list))
        if listed != expected:
            report.errors.append(f"{Path(leak_list).name} desatualizada: faltam {sorted(expected - listed)[:10]}, "
                                 f"sobram {sorted(listed - expected)[:10]}")


def check_all(data_dir) -> Report:
    data_dir = Path(data_dir)
    report = Report()
    found = {}
    for name, (files, separator) in CORPORA.items():
        if (data_dir / name).is_dir():
            found[name] = check_corpus(data_dir / name, files, separator, report, name)
        else:
            report.info.append(f"{name}: pasta {data_dir / name} ausente, não checado")
    if not found:
        report.errors.append(f"nenhum corpus em {data_dir}")
    if {"biored", "bc5cdr"} <= set(found):
        check_cross(found["biored"], found["bc5cdr"], report)
    return report


def main(argv=None) -> int:
    from omaker.paths import project_root

    ap = argparse.ArgumentParser(description="Checa a integridade dos corpora PubTator em data/.")
    ap.add_argument("--data", default=str(project_root() / "data"), help="pasta com biored/ e bc5cdr/")
    ap.add_argument("--download", action="store_true", help="baixa o BioRED e o BC5CDR antes (sha256 conferido no BC5CDR)")
    ap.add_argument("--max-warnings", type=int, default=20, help="quantos avisos mostrar (o total sempre aparece)")
    args = ap.parse_args(argv)
    data = Path(args.data)
    if args.download:
        from omaker.relations import bc5cdr, biored

        biored.download(data / "biored")
        bc5cdr.download(data / "bc5cdr")
    report = check_all(data)
    for line in report.info:
        print(line)
    for line in report.warnings[:args.max_warnings]:
        print(f"aviso: {line}")
    if len(report.warnings) > args.max_warnings:
        print(f"aviso: mais {len(report.warnings) - args.max_warnings} aviso(s)")
    for line in report.errors:
        print(f"ERRO: {line}")
    print(f"{len(report.errors)} erro(s), {len(report.warnings)} aviso(s).")
    return 1 if report.errors else 0


if __name__ == "__main__":
    sys.exit(main())
