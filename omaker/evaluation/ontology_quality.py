"""Qualidade de uma ontologia gerada: comparação com uma de referência e checagens de estrutura.

O HermiT diz se a ontologia é consistente, não se está certa: "Dengue causes Dengue" é consistente. Aqui a
ontologia gerada é comparada com uma de referência do mesmo texto (feita ou corrigida por uma pessoa) em cinco
dimensões, cada uma com precisão, revocação e F1:

- individuos: nomes dos indivíduos;
- tipos: (indivíduo, tipo-base), isto é, Drug, Disease, Symptom ou Gene;
- classes: classes além das classes-base, que toda ontologia do OMAKER tem;
- hierarquia: (classe, ancestral), com os ancestrais indiretos, para um nível a mais não zerar o ramo;
- relacoes: (sujeito, relação, objeto).

Os nomes são comparados pelo rótulo, sem diferenciar maiúsculas, espaços e "_". Não há casamento por sinônimo:
"LQTS" e "long QT syndrome" contam como nomes diferentes.

Uso: python -m omaker.evaluation.ontology_quality gerada.owl --reference referencia.owl [--json saida.json]
Sem --reference, saem só as checagens de estrutura.
"""
from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from omaker.domain.labels import BASE_CLASSES, RELATION_DOMAIN, ROOT_CLASS
from omaker.evaluation.metrics import PRF, set_prf
from omaker.ontology.alignment import camel_to_words, norm_term
from omaker.ontology.builder import load_world_ontology

DIMENSIONS = ("individuos", "tipos", "classes", "hierarquia", "relacoes")
_BASE = {norm_term(b) for b in BASE_CLASSES.values()}
_SKIP = {norm_term(camel_to_words(ROOT_CLASS)), "thing"}


@dataclass(frozen=True)
class OntologySummary:
    individuos: frozenset[str]
    tipos: frozenset[tuple]
    classes: frozenset[str]
    hierarquia: frozenset[tuple]
    relacoes: frozenset[tuple]


@dataclass(frozen=True)
class Comparison:
    scores: dict[str, PRF]
    missing: dict[str, list]            # na referência e não na gerada
    extra: dict[str, list]              # na gerada e não na referência
    modeled_differently: list[str]      # classe numa e indivíduo na outra


@dataclass(frozen=True)
class Structure:
    self_loops: list[tuple]             # (x, relação, x)
    mutual_pairs: list[tuple]           # (a, relação, b) quando (b, relação, a) também existe
    contradictions: list[tuple]         # (sujeito, objeto) com causes e também treats ou prevents
    isolated: list[str]                 # indivíduos fora de qualquer relação


def _class_name(cls) -> str:
    return norm_term(cls.label[0] if cls.label else camel_to_words(cls.name))


def _individual_name(ind) -> str:
    return norm_term(ind.label[0] if ind.label else ind.name)


def _ancestors(cls) -> set[str]:
    return {_class_name(a) for a in cls.ancestors() if a is not cls and hasattr(a, "label")} - _SKIP


def summarize(onto) -> OntologySummary:
    individuals: set[str] = set()
    types: set[tuple] = set()
    classes: set[str] = set()
    hierarchy: set[tuple] = set()
    relations: set[tuple] = set()
    for cls in onto.classes():
        name = _class_name(cls)
        if name in _BASE or name in _SKIP:
            continue
        classes.add(name)
        hierarchy |= {(name, ancestor) for ancestor in _ancestors(cls)}
    for ind in onto.individuals():
        name = _individual_name(ind)
        individuals.add(name)
        for cls in ind.is_a:
            if hasattr(cls, "ancestors"):
                types |= {(name, t) for t in ({_class_name(cls)} | _ancestors(cls)) & _BASE}
        for rel in RELATION_DOMAIN:
            relations |= {(name, rel, _individual_name(o)) for o in getattr(ind, rel, None) or []}
    return OntologySummary(frozenset(individuals), frozenset(types), frozenset(classes), frozenset(hierarchy),
                           frozenset(relations))


def compare(generated: OntologySummary, reference: OntologySummary) -> Comparison:
    scores, missing, extra = {}, {}, {}
    for dim in DIMENSIONS:
        got, want = getattr(generated, dim), getattr(reference, dim)
        if want:   # sem nada na referência não há com o que comparar: a dimensão fica de fora, não com zero
            scores[dim] = set_prf(set(want), set(got))
        missing[dim], extra[dim] = sorted(want - got), sorted(got - want)
    swapped = (generated.classes & reference.individuos) | (generated.individuos & reference.classes)
    return Comparison(scores, missing, extra, sorted(swapped))


def structure(onto: OntologySummary) -> Structure:
    rel = onto.relacoes
    causes = {(s, o) for s, r, o in rel if r == "causes"}
    helps = {(s, o) for s, r, o in rel if r in ("treats", "prevents")}
    linked = {s for s, _r, _o in rel} | {o for _s, _r, o in rel}
    return Structure(
        self_loops=sorted(t for t in rel if t[0] == t[2]),
        mutual_pairs=sorted((s, r, o) for s, r, o in rel if s < o and (o, r, s) in rel),
        contradictions=sorted(causes & helps),
        isolated=sorted(onto.individuos - linked),
    )


def _report(summary: OntologySummary, shape: Structure, comparison: Comparison | None) -> str:
    lines = ["Estrutura da ontologia gerada",
             f"  {len(summary.individuos)} indivíduos, {len(summary.classes)} classes além das classes-base, "
             f"{len(summary.relacoes)} relações",
             f"  laços: {len(shape.self_loops)}; pares mútuos: {len(shape.mutual_pairs)}; "
             f"contradições: {len(shape.contradictions)}; indivíduos sem relação: {len(shape.isolated)}"]
    lines += [f"    laço: {s} {r} {o}" for s, r, o in shape.self_loops]
    lines += [f"    mútuo: {s} {r} {o} (e o inverso)" for s, r, o in shape.mutual_pairs]
    lines += [f"    contradição: {s} causa e trata ou previne {o}" for s, o in shape.contradictions]
    if comparison is None:
        return "\n".join([*lines, "", "Comparação: sem ontologia de referência (use --reference)."])
    lines += ["", "Comparação com a referência", f"  {'dimensão':<12}{'P':>6}{'R':>6}{'F1':>6}  acertos/extras/faltam"]
    for dim, s in comparison.scores.items():
        lines.append(f"  {dim:<12}{s.precision:>6.2f}{s.recall:>6.2f}{s.f1:>6.2f}  {s.tp}/{s.fp}/{s.fn}")
    absent = [dim for dim in DIMENSIONS if dim not in comparison.scores]
    if absent:
        lines.append("  não medido (a referência não tem): " + ", ".join(absent))
    if comparison.modeled_differently:
        lines.append("  classe numa e indivíduo na outra: " + ", ".join(comparison.modeled_differently))
    for title, diff in (("faltam", comparison.missing), ("a mais", comparison.extra)):
        lines += [f"  {title}: {' '.join(t)}" for t in diff["relacoes"]]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Mede a qualidade de uma ontologia gerada pelo OMAKER.")
    ap.add_argument("generated", help="ontologia gerada (.owl)")
    ap.add_argument("--reference", help="ontologia de referência do mesmo texto (.owl)")
    ap.add_argument("--json", metavar="ARQUIVO", help="grava o resultado completo em JSON")
    args = ap.parse_args(argv)
    for path in filter(None, (args.generated, args.reference)):
        if not Path(path).is_file():
            ap.error(f"{path} não existe.")

    summary = summarize(load_world_ontology(args.generated)[1])
    shape = structure(summary)
    comparison = compare(summary, summarize(load_world_ontology(args.reference)[1])) if args.reference else None
    print(_report(summary, shape, comparison))
    if args.json:
        data: dict = {"gerada": args.generated, "referencia": args.reference, "estrutura": asdict(shape)}
        if comparison is not None:
            data["comparacao"] = {dim: asdict(s) for dim, s in comparison.scores.items()}
            data |= {"faltam": comparison.missing, "a_mais": comparison.extra,
                     "classe_ou_individuo": comparison.modeled_differently}
        Path(args.json).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
