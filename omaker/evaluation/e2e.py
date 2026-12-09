"""Avaliação de ponta a ponta: texto para triplas (sujeito, relação, objeto), contra um gabarito de documentos.

    uv run python -m omaker.evaluation.e2e --systems llm ner+llm pure

Casamento estrito (principal): sujeito e objeto iguais depois de normalizar (norm_term) e a mesma relação.
Casamento tolerante (só para comparação): um nome contido no outro ("diabetes" casa "type 2 diabetes").
As "armadilhas" do gabarito são pares que o texto menciona sem afirmar relação (negação, mera co-ocorrência).

Sistemas comparados (baselines):
- llm: entidades e relações pelo LLM;
- ner+llm: entidades pelo NER e pelo LLM, relações pelo LLM;
- pure: entidades pelo NER, relações pelo PURE treinado (exige checkpoint);
- both+pure: entidades pelo NER e pelo LLM, relações pelo PURE (compara o classificador com ner+llm
  usando as mesmas entidades).
A taxonomia não é pedida ao LLM aqui: ela não entra na métrica. O LLM roda com temperatura 0 e semente
fixa (OMAKER_LLM_SEED). Os totais saem para todos os documentos e, à parte, só para os held-out.
Para os sistemas com PURE, as frases do gabarito são comparadas com os textos de treino guardados no
checkpoint (contaminação). O F1 estrito sai com intervalo de confiança de 95% por bootstrap de documentos.
Com o teste do BioRED, `--exclude-pmids` tira resumos que um modelo pode ter visto no treino (por exemplo,
omaker/evaluation/gold/biored_test_em_bc5cdr.txt para o NER do BC5CDR).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from omaker.config import ner_model
from omaker.domain.pmids import normalize_pmid, read_pmids
from omaker.domain.text import split_sentences
from omaker.evaluation.biored_gold import BioredGoldDoc, load_biored_gold, score_doc
from omaker.evaluation.metrics import PRF, _prf, document_f1_ci, set_prf
from omaker.llm.client import LLMError
from omaker.ontology.alignment import norm_term
from omaker.paths import default_checkpoint_path, project_root

GOLD_SAMPLES = Path(__file__).parent / "gold" / "samples.json"
TRAIN_HINT = "uv run python -m omaker.relations.train --config configs/pure_base.toml --install"

SYSTEMS = {
    "llm": {"OMAKER_ENTITIES": "llm", "relations": "llm"},
    "ner+llm": {"OMAKER_ENTITIES": "both", "relations": "llm"},
    "pure": {"OMAKER_ENTITIES": "ner", "relations": "pure"},
    "both+pure": {"OMAKER_ENTITIES": "both", "relations": "pure"},
}
EVAL_SEED = 0
EVAL_TEMPERATURE = 0.0


@dataclass(frozen=True)
class GoldDoc:
    id: str
    text: str
    triples: frozenset
    traps: tuple   # ((sub, obj, motivo), ...)
    heldout: bool = False


def load_gold(path=GOLD_SAMPLES) -> list[GoldDoc]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return [GoldDoc(d["id"], d["text"], frozenset(tuple(t) for t in d["triples"]),
                    tuple((t["sub"], t["obj"], t["why"]) for t in d.get("traps", [])), bool(d.get("heldout")))
            for d in data["docs"]]


def strict_key(sub, rel, obj) -> tuple:
    return (norm_term(sub), rel, norm_term(obj))


def _same(a: str, b: str) -> bool:
    a, b = norm_term(a), norm_term(b)
    return a == b or a in b or b in a


def lenient_match(pred, gold) -> bool:
    return _same(pred[0], gold[0]) and pred[1] == gold[1] and _same(pred[2], gold[2])


def _lenient(gold, preds) -> PRF:
    matched = sum(any(lenient_match(p, g) for g in gold) for p in preds)
    hit = sum(any(lenient_match(p, g) for p in preds) for g in gold)
    precision = matched / len(preds) if preds else 0.0
    recall = hit / len(gold) if gold else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return PRF(precision, recall, f1, hit, len(preds) - matched, len(gold) - hit)


@contextmanager
def system_environment(name: str):
    """Aplica o ambiente do sistema durante a avaliação e restaura o anterior depois."""
    spec = SYSTEMS[name]
    changes = {"OMAKER_ENTITIES": spec["OMAKER_ENTITIES"]}
    if spec["relations"] == "llm":  # força as relações pelo LLM mesmo que exista um checkpoint treinado
        changes["OMAKER_CHECKPOINT"] = str(project_root() / "runs" / "_sem-checkpoint-para-baseline-llm.pt")
    saved = {k: os.environ.get(k) for k in changes}
    os.environ.update(changes)
    try:
        yield
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def default_extract(text: str, model: str) -> list[tuple[str, str, str]]:
    from omaker.pipeline.engine import HybridEngine

    try:
        _tax, triples = HybridEngine.extrair(text, model, EVAL_TEMPERATURE, lambda _msg: None, with_taxonomy=False)
    except ValueError as err:
        if "No biomedical entities" in str(err):  # nenhuma entidade: o sistema não previu nada neste documento
            return []
        raise
    return [(t[0], t[2], t[3]) for t in triples]


def check_preconditions(systems) -> None:
    """Falha antes de rodar qualquer sistema (os do LLM são lentos) se faltar o checkpoint do PURE."""
    if any(SYSTEMS[name]["relations"] == "pure" for name in systems) and not default_checkpoint_path().exists():
        raise FileNotFoundError(f"Os sistemas com PURE precisam de um checkpoint treinado em "
                                f"{default_checkpoint_path()}. Treine com: {TRAIN_HINT}")


def _sha256(path) -> str | None:
    path = Path(path)
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def contamination(docs) -> list[dict] | None:
    """Frases do gabarito que estão entre os textos de treino do checkpoint do PURE (None: não verificável)."""
    import torch

    try:
        ckpt = torch.load(default_checkpoint_path(), map_location="cpu", weights_only=True)
    except Exception:  # noqa: BLE001  arquivo que não é um checkpoint legível: contaminação não verificável
        return None
    from omaker.relations.data import text_fingerprint

    if not isinstance(ckpt, dict):
        return None
    if ckpt.get("train_text_hashes") is not None:   # checkpoint publicado: só os hashes das frases
        seen = set(ckpt["train_text_hashes"])
    elif ckpt.get("train_texts") is not None:        # checkpoints antigos guardavam o texto
        seen = {text_fingerprint(t) for t in ckpt["train_texts"]}
    else:
        return None
    hits = []
    for doc in docs:
        for start, end in split_sentences(doc.text):
            sentence = doc.text[start:end].strip()
            if text_fingerprint(sentence) in seen:
                hits.append({"doc": doc.id, "sentence": sentence})
    return hits


def _evaluate_biored(name, docs, extract, model, done, on_doc) -> dict:
    tp = fp = fn = ignored = 0
    per_doc: list[dict] = []
    errors: dict[str, str] = {}
    with system_environment(name):
        for doc in docs:
            preds = _predict(doc, extract, model, done, on_doc, errors)
            s = score_doc(doc, preds)
            tp, fp, fn, ignored = tp + s.tp, fp + s.fp, fn + s.fn, ignored + s.ignored
            per_doc.append({"doc": doc.id, "strict": asdict(_prf(s.tp, s.fp, s.fn)), "ignored": s.ignored,
                            "predicted": [list(p) for p in preds], **_error_field(doc, errors)})
    total = asdict(_prf(tp, fp, fn))
    result = {"system": name, "strict": total, "strict_ci": _strict_ci(per_doc), "heldout_strict": total,
              "lenient": total, "traps_hit": [], "ignored": ignored, "llm_errors": len(errors), "per_doc": per_doc}
    if SYSTEMS[name]["relations"] == "pure":
        result["contamination"] = contamination(docs)
    return result


def _strict_ci(per_doc: list[dict]) -> list[float]:
    """IC de 95% do F1 estrito, reamostrando documentos (DT-18)."""
    return list(document_f1_ci([(d["strict"]["tp"], d["strict"]["fp"], d["strict"]["fn"]) for d in per_doc]))


def _error_field(doc, errors: dict) -> dict:
    return {"error": errors[doc.id]} if doc.id in errors else {}


def _predict(doc, extract, model, done, on_doc, errors: dict) -> list[tuple]:
    """Previsões de um documento; reaproveita as já gravadas (retomada) e avisa on_doc das novas.

    Se o LLM falhar (por exemplo, em laço até o limite de tokens), o documento conta como sem previsões,
    o erro fica em `errors` e ele não vai para o parcial: a retomada tenta de novo.
    """
    if done is not None and doc.id in done:
        return [tuple(p) for p in done[doc.id]]
    try:
        preds = [tuple(p) for p in extract(doc.text, model)]
    except LLMError as err:
        errors[doc.id] = str(err)
        print(f"[aviso] {doc.id}: {err} Contado como sem previsões.", file=sys.stderr, flush=True)
        return []
    if on_doc is not None:
        on_doc(doc.id, preds)
    return preds


def evaluate_system(name: str, docs, extract=None, model: str = "qwen3:8b", temperature: float = 0.0,
                    done: dict | None = None, on_doc=None) -> dict:
    check_preconditions([name])
    extract = extract or default_extract
    if docs and isinstance(docs[0], BioredGoldDoc):
        return _evaluate_biored(name, docs, extract, model, done, on_doc)
    per_doc: list[dict] = []
    traps_hit: list = []
    errors: dict[str, str] = {}
    tp = fp = fn = 0
    held = [0, 0, 0]
    lenient_preds, lenient_gold = [], []
    with system_environment(name):
        for doc in docs:
            preds = _predict(doc, extract, model, done, on_doc, errors)
            strict = set_prf({strict_key(*g) for g in doc.triples}, {strict_key(*p) for p in preds})
            tp, fp, fn = tp + strict.tp, fp + strict.fp, fn + strict.fn
            if doc.heldout:
                held = [held[0] + strict.tp, held[1] + strict.fp, held[2] + strict.fn]
            lenient_preds += [(doc.id, p) for p in preds]
            lenient_gold += [(doc.id, g) for g in doc.triples]
            for p in preds:
                why = next((w for s, o, w in doc.traps if _same(p[0], s) and _same(p[2], o)), None)
                if why:
                    traps_hit.append({"doc": doc.id, "pred": list(p), "why": why})
            per_doc.append({"doc": doc.id, "strict": asdict(strict), "lenient": asdict(_lenient(doc.triples, preds)),
                            "predicted": [list(p) for p in preds], **_error_field(doc, errors)})
    total_strict = _prf(tp, fp, fn)
    by_doc_gold = {d.id: d.triples for d in docs}
    matched = sum(any(lenient_match(p, g) for g in by_doc_gold[d]) for d, p in lenient_preds)
    hit = sum(any(lenient_match(p, g) for dd, p in lenient_preds if dd == d) for d, g in lenient_gold)
    precision = matched / len(lenient_preds) if lenient_preds else 0.0
    recall = hit / len(lenient_gold) if lenient_gold else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    total_lenient = PRF(precision, recall, f1, hit, len(lenient_preds) - matched, len(lenient_gold) - hit)
    result = {"system": name, "strict": asdict(total_strict), "strict_ci": _strict_ci(per_doc),
              "heldout_strict": asdict(_prf(*held)),
              "lenient": asdict(total_lenient), "traps_hit": traps_hit, "llm_errors": len(errors),
              "per_doc": per_doc}
    if SYSTEMS[name]["relations"] == "pure":
        result["contamination"] = contamination(docs)
    return result


def _report(results: list[dict], gold_path, model, metadata: dict | None = None) -> str:
    rows = ["| Sistema | P estrita | R estrita | F1 estrito | IC 95% | F1 estrito (held-out) | F1 tolerante "
            "| Armadilhas |",
            "|---|---|---|---|---|---|---|---|"]
    notes = []
    for r in results:
        s, le, h = r["strict"], r["lenient"], r.get("heldout_strict", {"f1": 0.0})
        ci = r.get("strict_ci")
        ci_text = f"{ci[0]:.2f} a {ci[1]:.2f}" if ci else "-"
        rows.append(f"| {r['system']} | {s['precision']:.2f} | {s['recall']:.2f} | {s['f1']:.2f} | {ci_text} "
                    f"| {h['f1']:.2f} | {le['f1']:.2f} | {len(r['traps_hit'])} |")
        if "ignored" in r:
            notes.append(f"- {r['system']}: {r['ignored']} previsão(ões) fora do que o BioRED anota (ignoradas).")
        if r.get("llm_errors"):
            notes.append(f"- {r['system']}: {r['llm_errors']} documento(s) em que o LLM falhou, contados como sem "
                         f"previsões (ver `error` em per_doc).")
        if "contamination" in r:
            c = r["contamination"]
            notes.append(f"- {r['system']}: contaminação não verificável (checkpoint sem textos de treino)." if c is None
                         else f"- {r['system']}: {len(c)} frase(s) do gabarito estão no treino do PURE"
                              + (": " + "; ".join(x["sentence"] for x in c) if c else "."))
    md = metadata or {}
    header = f"Gabarito: `{gold_path}`. Modelo do LLM: `{model}`."
    if md.get("ner_model"):
        header += f" NER: `{md['ner_model']}`."
    if md.get("exclude_pmids"):
        header += (f" Documentos: {md['n_docs']}, sem os {md['n_excluded']} PMIDs de `{md['exclude_pmids']}`.")
    notes.append("- IC 95%: bootstrap de documentos (1000 reamostragens, semente 0) sobre o F1 estrito.")
    return "\n".join([f"# {datetime.now():%Y-%m-%d}: avaliação de ponta a ponta", "", header, "", *rows, "",
                      *notes, ""])


# Retomar só faz sentido se o que define o resultado não mudou.
RESUME_MUST_MATCH = ("gold_sha256", "limit", "model", "temperature", "llm_seed", "checkpoint_sha256", "ner_model",
                     "exclude_pmids_sha256")
# Valor de execuções gravadas antes de a chave existir.
RESUME_LEGACY = {"ner_model": "d4data", "exclude_pmids_sha256": None}


def biored_pmid(doc) -> str:
    return normalize_pmid(doc.id.removeprefix("biored-"))


def main(argv=None) -> Path:
    ap = argparse.ArgumentParser(description="Avaliação de ponta a ponta com casamento estrito.")
    ap.add_argument("--systems", nargs="+", default=list(SYSTEMS), choices=list(SYSTEMS))
    ap.add_argument("--gold", default=str(GOLD_SAMPLES))
    ap.add_argument("--model", default="qwen3:8b")
    ap.add_argument("--runs-dir", default=str(project_root() / "runs"))
    ap.add_argument("--seed", type=int, default=EVAL_SEED, help="semente enviada ao Ollama")
    ap.add_argument("--resume", metavar="PASTA_DO_RUN", help="continua uma avaliação interrompida (runs/<pasta>)")
    ap.add_argument("--gold-biored", nargs="?", const=str(project_root() / "data" / "biored"), metavar="PASTA",
                    help="usa o teste oficial do BioRED como gabarito (padrão: data/biored)")
    ap.add_argument("--limit", type=int, default=None, help="avalia só os N primeiros documentos")
    ap.add_argument("--exclude-pmids", metavar="ARQUIVO", default=None,
                    help="com --gold-biored, tira os resumos com esses PMIDs (um por linha) antes do --limit")
    args = ap.parse_args(argv)
    check_preconditions(args.systems)
    excluded: frozenset[str] = frozenset()
    if args.exclude_pmids:
        if not args.gold_biored:
            ap.error("--exclude-pmids só vale com --gold-biored")
        excluded = read_pmids(args.exclude_pmids)
    if args.gold_biored:
        args.gold = str(Path(args.gold_biored) / "Test.PubTator")
        docs: list = load_biored_gold(args.gold_biored)
        gold_kind = "biored"
        docs = [d for d in docs if biored_pmid(d) not in excluded]
    else:
        docs, gold_kind = load_gold(args.gold), "samples"
    docs = docs[:args.limit] if args.limit else docs
    metadata = {
        "commit": _commit(), "gold": str(args.gold), "gold_kind": gold_kind, "limit": args.limit,
        "gold_sha256": _sha256(args.gold), "model": args.model,
        "temperature": EVAL_TEMPERATURE, "llm_seed": args.seed, "systems": args.systems,
        "checkpoint": str(default_checkpoint_path()), "checkpoint_sha256": _sha256(default_checkpoint_path()),
        "ner_model": ner_model(), "n_docs": len(docs),
        "exclude_pmids": args.exclude_pmids, "exclude_pmids_sha256": _sha256(args.exclude_pmids)
        if args.exclude_pmids else None, "n_excluded": len(excluded),
    }
    results = []
    if args.resume:
        run = Path(args.resume)
        saved = json.loads((run / "results.json").read_text(encoding="utf-8"))
        for key in RESUME_MUST_MATCH:
            before = saved["metadata"].get(key, RESUME_LEGACY.get(key))
            if before != metadata[key]:
                raise ValueError(f"não dá para retomar {run}: '{key}' mudou ({before!r} para {metadata[key]!r})")
        results = saved["results"]
        metadata = {**saved["metadata"], "systems": list(dict.fromkeys(saved["metadata"]["systems"] + args.systems))}
    else:
        stem = Path(args.runs_dir) / f"{datetime.now():%Y%m%d-%H%M%S}-e2e"
        run, k = stem, 2
        while run.exists():
            run, k = Path(f"{stem}-{k}"), k + 1
        run.mkdir(parents=True)
        # Gravado já no início: uma queda no primeiro sistema ainda deixa o que retomar.
        (run / "results.json").write_text(json.dumps({"metadata": metadata, "results": []}, ensure_ascii=False,
                                                     indent=1), encoding="utf-8")
    done = {r["system"] for r in results}
    previous_seed = os.environ.get("OMAKER_LLM_SEED")
    os.environ["OMAKER_LLM_SEED"] = str(args.seed)
    try:
        for name in args.systems:  # grava depois de cada sistema: uma falha não perde os anteriores
            if name in done:
                print(f"{name}: já avaliado em {run.name}, pulando.")
                continue
            partial_path = run / f"partial-{name.replace('+', '_')}.json"
            partial = json.loads(partial_path.read_text(encoding="utf-8")) if partial_path.exists() else {}

            def save_doc(doc_id, preds, partial=partial, partial_path=partial_path):
                partial[doc_id] = [list(p) for p in preds]   # ponto de retomada por documento
                tmp = partial_path.with_suffix(".part")
                tmp.write_text(json.dumps(partial, ensure_ascii=False), encoding="utf-8")
                tmp.replace(partial_path)

            results.append(evaluate_system(name, docs, model=args.model, temperature=EVAL_TEMPERATURE,
                                           done=partial, on_doc=save_doc))
            (run / "results.json").write_text(json.dumps({"metadata": metadata, "results": results},
                                                         ensure_ascii=False, indent=1), encoding="utf-8")
            (run / "report.md").write_text(_report(results, args.gold, args.model, metadata), encoding="utf-8")
            partial_path.unlink(missing_ok=True)
    finally:
        if previous_seed is None:
            os.environ.pop("OMAKER_LLM_SEED", None)
        else:
            os.environ["OMAKER_LLM_SEED"] = previous_seed
    print((run / "report.md").read_text(encoding="utf-8"))
    print(f"Resultados em {run}")
    return run


def _commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=project_root(), capture_output=True,
                              text=True, timeout=5).stdout.strip() or "desconhecido"
    except OSError:
        return "desconhecido"


if __name__ == "__main__":
    main()
