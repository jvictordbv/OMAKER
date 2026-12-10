import json
import os

import pytest

from omaker.evaluation.e2e import GOLD_SAMPLES, evaluate_system, lenient_match, load_gold, strict_key
from omaker.llm.client import OllamaClient
from omaker.pipeline import engine as he


@pytest.fixture
def docs():
    return load_gold(GOLD_SAMPLES)


def test_gold_samples_load(docs):
    assert [d.id for d in docs] == ["amostra-1", "amostra-2"]
    assert len(docs[0].triples) == 7 and len(docs[1].triples) == 5


def test_strict_vs_lenient():
    pred, gold = ("Metformin", "treats", "diabetes"), ("metformin", "treats", "type 2 diabetes")
    assert lenient_match(pred, gold)
    assert strict_key(*pred) != strict_key(*gold)
    assert strict_key("Liver_Cirrhosis ", "causes", "x") == strict_key("liver cirrhosis", "causes", "X")


def _fake_extract(text, model):
    if "metformin" in text.lower():
        return [("aspirin", "prevents", "myocardial infarction"),       # exata
                ("Alcohol", "causes", "liver cirrhosis"),                # exata (maiúscula)
                ("metformin", "treats", "diabetes"),                     # só tolerante
                ("ibuprofen", "treats", "headache")]                     # armadilha
    return [("warfarin", "prevents", "stroke")]


def test_evaluate_with_fake_extractor(docs):
    r = evaluate_system("ner+llm", docs, extract=_fake_extract)
    s, le = r["strict"], r["lenient"]
    assert (s["tp"], s["fp"], s["fn"]) == (3, 2, 9)
    assert s["precision"] == pytest.approx(3 / 5) and s["recall"] == pytest.approx(3 / 12)
    assert le["precision"] == pytest.approx(4 / 5) and le["recall"] == pytest.approx(4 / 12)
    assert len(r["traps_hit"]) == 1 and r["traps_hit"][0]["pred"][0] == "ibuprofen"


def test_pure_requires_checkpoint(docs, monkeypatch, tmp_path):
    monkeypatch.setenv("OMAKER_CHECKPOINT", str(tmp_path / "nao-existe.pt"))
    with pytest.raises(FileNotFoundError, match="omaker.relations.train"):
        evaluate_system("pure", docs, extract=_fake_extract)


def test_each_system_passes_its_options_to_the_engine_without_touching_the_environment(docs, monkeypatch,
                                                                                      tmp_path):
    from omaker.evaluation import e2e

    monkeypatch.setenv("OMAKER_ENTITIES", "both")
    ckpt = tmp_path / "treinado.pt"
    ckpt.write_bytes(b"x")
    monkeypatch.setenv("OMAKER_CHECKPOINT", str(ckpt))
    seen = []

    def spy(*_a, options=None, **_k):
        seen.append((options.entities, options.relations, options.seed, dict(os.environ) == before))
        return {}, []

    monkeypatch.setattr(he.HybridEngine, "extrair", staticmethod(spy))
    before = dict(os.environ)
    evaluate_system("llm", docs, seed=3)
    assert set(seen) == {("llm", "llm", 3, True)}   # relações pelo LLM mesmo havendo checkpoint
    seen.clear()
    evaluate_system("both+pure", docs)
    assert set(seen) == {("both", "pure", e2e.EVAL_SEED, True)}
    assert dict(os.environ) == before


def test_extrair_without_taxonomy_skips_llm_call(fake_ollama, stub_ner, monkeypatch, tmp_path):
    from omaker.domain.entities import Entity

    monkeypatch.setenv("OMAKER_ENTITIES", "ner")
    monkeypatch.setenv("OMAKER_CHECKPOINT", str(tmp_path / "nao-existe.pt"))
    text = "Aspirin prevents stroke."
    ner = stub_ner([Entity("Aspirin", 0, 7, "DRUG", 0.99), Entity("stroke", 17, 23, "DISEASE", 0.99)])
    fake_ollama.script[:] = [json.dumps({"results": [{"id": 0, "relation": "prevents"}]})]
    tax, triples = he.HybridEngine.extrair(text, "qwen3:8b", 0.1, lambda _: None, ner=ner,
                                           client=OllamaClient("qwen3:8b", fake_ollama.host), with_taxonomy=False)
    assert len(fake_ollama.calls) == 1
    assert [(t[0], t[2], t[3]) for t in triples] == [("Aspirin", "prevents", "stroke")]
    assert tax["instances"] == {"Aspirin": "Drug", "stroke": "Disease"}


def test_heldout_doc_reported_separately(docs):
    r = evaluate_system("ner+llm", docs, extract=_fake_extract)
    assert [d.id for d in docs if d.heldout] == ["amostra-2"]
    h = r["heldout_strict"]
    assert (h["tp"], h["fp"], h["fn"]) == (1, 0, 4)


def test_contamination_with_pure_training_texts(docs, monkeypatch, tmp_path):
    import torch

    salbutamol = next(s for s in docs[1].text.split(". ") if "Salbutamol" in s)
    ckpt = tmp_path / "treinado.pt"
    torch.save({"state_dict": {}, "train_texts": [salbutamol.rstrip(".") + "."]}, ckpt)
    monkeypatch.setenv("OMAKER_CHECKPOINT", str(ckpt))
    r = evaluate_system("pure", docs, extract=lambda t, m: [])
    assert r["contamination"] and r["contamination"][0]["doc"] == "amostra-2"
    assert "Salbutamol" in r["contamination"][0]["sentence"]


def test_no_entities_counts_as_no_prediction(monkeypatch):
    from omaker.evaluation import e2e

    def boom(*a, **k):
        raise ValueError("No biomedical entities (drug / symptom / disease) were found in the text.")

    monkeypatch.setattr(he.HybridEngine, "extrair", staticmethod(boom))
    assert e2e.default_extract("texto sem entidades", "qwen3:8b", system="pure") == []


def test_preconditions_checked_before_running_any_system(monkeypatch, tmp_path):
    from omaker.evaluation import e2e

    monkeypatch.setenv("OMAKER_CHECKPOINT", str(tmp_path / "nao-existe.pt"))
    ran = []
    monkeypatch.setattr(e2e, "evaluate_system", lambda name, *a, **k: ran.append(name) or {})
    with pytest.raises(FileNotFoundError):
        e2e.main(["--systems", "llm", "pure", "--runs-dir", str(tmp_path / "runs")])
    assert ran == []


def test_results_written_after_each_system_with_metadata(monkeypatch, tmp_path):
    from omaker.evaluation import e2e

    def fake_eval(name, docs, extract=None, model="m", temperature=0.0, **_):
        if name == "ner+llm":
            raise RuntimeError("Ollama caiu")
        return {"system": name, "strict": {"precision": 0, "recall": 0, "f1": 0, "tp": 0, "fp": 0, "fn": 0},
                "lenient": {"f1": 0}, "traps_hit": []}

    monkeypatch.setattr(e2e, "evaluate_system", fake_eval)
    with pytest.raises(RuntimeError):
        e2e.main(["--systems", "llm", "ner+llm", "--runs-dir", str(tmp_path / "runs")])
    (run,) = (tmp_path / "runs").iterdir()
    saved = json.loads((run / "results.json").read_text(encoding="utf-8"))
    assert [r["system"] for r in saved["results"]] == ["llm"]
    meta = saved["metadata"]
    assert {"commit", "gold_sha256", "model", "temperature", "llm_seed", "checkpoint", "checkpoint_sha256"} <= set(meta)


def test_llm_seed_sent_to_ollama(fake_ollama, monkeypatch):
    monkeypatch.setenv("OMAKER_LLM_SEED", "7")
    fake_ollama.script[:] = [json.dumps({"ok": True})]
    OllamaClient("qwen3:8b", fake_ollama.host).chat_json("s", "u", {"type": "object"})
    assert fake_ollama.calls[-1]["options"]["seed"] == 7


def _fake_result(name):
    return {"system": name, "strict": {"precision": 0, "recall": 0, "f1": 0, "tp": 0, "fp": 0, "fn": 0},
            "lenient": {"f1": 0}, "traps_hit": []}


def test_resume_skips_systems_already_evaluated(monkeypatch, tmp_path):
    from omaker.evaluation import e2e

    ran, fail = [], {"ner+llm"}

    def fake_eval(name, docs, extract=None, model="m", temperature=0.0, **_):
        ran.append(name)
        if name in fail:
            raise RuntimeError("Ollama caiu")
        return _fake_result(name)

    monkeypatch.setattr(e2e, "evaluate_system", fake_eval)
    args = ["--systems", "llm", "ner+llm", "--runs-dir", str(tmp_path / "runs")]
    with pytest.raises(RuntimeError):
        e2e.main(args)
    (run,) = (tmp_path / "runs").iterdir()
    fail.clear()
    ran.clear()
    assert e2e.main(args + ["--resume", str(run)]) == run
    assert ran == ["ner+llm"]   # o llm já estava gravado
    saved = json.loads((run / "results.json").read_text(encoding="utf-8"))
    assert [r["system"] for r in saved["results"]] == ["llm", "ner+llm"]


def test_resume_refuses_a_different_model(monkeypatch, tmp_path):
    from omaker.evaluation import e2e

    monkeypatch.setattr(e2e, "evaluate_system", lambda name, *a, **k: _fake_result(name))
    run = e2e.main(["--systems", "llm", "--runs-dir", str(tmp_path / "runs")])
    with pytest.raises(ValueError, match="model"):
        e2e.main(["--systems", "llm", "--model", "outro:1b", "--resume", str(run)])


def _biored_dir(tmp_path, n_docs=3):
    from tests.test_biored_gold import PUBTATOR
    blocks = [PUBTATOR.replace("1|", f"{i}|").replace("\n1\t", f"\n{i}\t") for i in range(1, n_docs + 1)]
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "Test.PubTator").write_text("".join(blocks), encoding="utf-8")
    return tmp_path


def test_evaluate_system_scores_biored_docs(tmp_path):
    from omaker.evaluation import biored_gold, e2e
    docs = biored_gold.load_biored_gold(_biored_dir(tmp_path, 1))
    r = e2e.evaluate_system("llm", docs, extract=lambda text, model: [("Cisplatin", "causes", "nephrotoxicity"),
                                                                      ("Cisplatin", "causes", "symptom"),
                                                                      ("Glucose", "causes", "diabetes")])
    assert (r["strict"]["tp"], r["strict"]["fp"], r["strict"]["fn"]) == (1, 1, 1)
    assert r["ignored"] == 1 and r["traps_hit"] == []


def test_biored_run_resumes_per_document(monkeypatch, tmp_path):
    from omaker.evaluation import e2e
    data = _biored_dir(tmp_path / "data", 3)
    seen, crash = [], {"on": True}

    def fake_extract(text, model, **_):
        seen.append(text)
        if crash["on"] and len(seen) == 2:
            raise RuntimeError("Ollama caiu")
        return [("Cisplatin", "causes", "nephrotoxicity")]

    monkeypatch.setattr(e2e, "default_extract", fake_extract)
    args = ["--systems", "llm", "--gold-biored", str(data), "--runs-dir", str(tmp_path / "runs")]
    with pytest.raises(RuntimeError):
        e2e.main(args)
    (run,) = (tmp_path / "runs").iterdir()
    assert (run / "partial-llm.json").exists()
    crash["on"], seen[:] = False, []
    e2e.main(args + ["--resume", str(run)])
    assert len(seen) == 2   # o 1o documento já estava gravado
    saved = json.loads((run / "results.json").read_text(encoding="utf-8"))
    (res,) = saved["results"]
    assert res["strict"]["tp"] == 3 and len(res["per_doc"]) == 3
    assert saved["metadata"]["gold"].endswith("Test.PubTator") and saved["metadata"]["gold_kind"] == "biored"
    assert not (run / "partial-llm.json").exists()


def test_biored_limit_uses_first_documents(monkeypatch, tmp_path):
    from omaker.evaluation import e2e
    data = _biored_dir(tmp_path / "data", 3)
    monkeypatch.setattr(e2e, "default_extract", lambda text, model, **_: [])
    run = e2e.main(["--systems", "llm", "--gold-biored", str(data), "--limit", "2",
                    "--runs-dir", str(tmp_path / "runs")])
    (res,) = json.loads((run / "results.json").read_text(encoding="utf-8"))["results"]
    assert len(res["per_doc"]) == 2


def test_llm_error_counts_as_no_prediction_and_is_recorded(tmp_path, capsys):
    """Um documento em que o LLM falha não derruba a avaliação: conta como sem previsões e fica registrado."""
    from omaker.evaluation import biored_gold, e2e
    from omaker.llm.client import LLMError
    docs = biored_gold.load_biored_gold(_biored_dir(tmp_path, 2))
    saved, calls = {}, []

    def flaky(text, model):
        calls.append(text)
        if len(calls) == 1:
            raise LLMError("The model hit the output limit")
        return [("Cisplatin", "causes", "nephrotoxicity")]

    r = e2e.evaluate_system("llm", docs, extract=flaky, on_doc=lambda doc_id, preds: saved.update({doc_id: preds}))
    assert r["llm_errors"] == 1
    first, second = r["per_doc"]
    assert "output limit" in first["error"] and first["predicted"] == [] and "error" not in second
    assert r["strict"]["tp"] == 1 and r["strict"]["fn"] == 3   # 2 pares no gabarito de cada documento
    assert first["doc"] not in saved   # não vai para o parcial: a retomada tenta de novo
    assert "output limit" in capsys.readouterr().err


def test_contamination_with_hashed_training_texts(docs, monkeypatch, tmp_path):
    """O checkpoint publicado guarda só os hashes das frases de treino, e a verificação continua."""
    import torch

    from omaker.relations.data import text_fingerprint
    salbutamol = next(s for s in docs[1].text.split(". ") if "Salbutamol" in s)
    ckpt = tmp_path / "publicado.pt"
    torch.save({"state_dict": {}, "train_text_hashes": [text_fingerprint(salbutamol.rstrip(".") + ".")]}, ckpt)
    monkeypatch.setenv("OMAKER_CHECKPOINT", str(ckpt))
    r = evaluate_system("pure", docs, extract=lambda t, m: [])
    assert r["contamination"] and r["contamination"][0]["doc"] == "amostra-2"


def test_biored_result_and_report_carry_the_document_bootstrap_ci(monkeypatch, tmp_path):
    from omaker.evaluation import e2e
    data = _biored_dir(tmp_path / "data", 3)
    answers = iter([[("Cisplatin", "causes", "nephrotoxicity")], [], [("Glucose", "causes", "diabetes")]])
    monkeypatch.setattr(e2e, "default_extract", lambda text, model, **_: next(answers))
    run = e2e.main(["--systems", "llm", "--gold-biored", str(data), "--runs-dir", str(tmp_path / "runs")])
    (res,) = json.loads((run / "results.json").read_text(encoding="utf-8"))["results"]
    lo, hi = res["strict_ci"]
    assert lo <= res["strict"]["f1"] <= hi
    report = (run / "report.md").read_text(encoding="utf-8")
    assert "| IC 95% |" in report and f"{lo:.2f} a {hi:.2f}" in report and "bootstrap de documentos" in report


def test_exclude_pmids_drops_biored_documents_before_the_limit(monkeypatch, tmp_path):
    from omaker.evaluation import e2e
    data = _biored_dir(tmp_path / "data", 3)
    excl = tmp_path / "excluir.txt"
    excl.write_text("# vistos no treino\nPMID:1\n", encoding="utf-8")
    monkeypatch.setattr(e2e, "default_extract", lambda text, model, **_: [])
    run = e2e.main(["--systems", "llm", "--gold-biored", str(data), "--exclude-pmids", str(excl), "--limit", "1",
                    "--runs-dir", str(tmp_path / "runs")])
    saved = json.loads((run / "results.json").read_text(encoding="utf-8"))
    assert [d["doc"] for d in saved["results"][0]["per_doc"]] == ["biored-2"]
    meta = saved["metadata"]
    assert meta["n_excluded"] == 1 and meta["n_docs"] == 1 and len(meta["exclude_pmids_sha256"]) == 64
    assert "sem os 1 PMIDs" in (run / "report.md").read_text(encoding="utf-8")


def test_exclude_pmids_requires_the_biored_gold(tmp_path):
    from omaker.evaluation import e2e
    excl = tmp_path / "excluir.txt"
    excl.write_text("1\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        e2e.main(["--systems", "llm", "--exclude-pmids", str(excl), "--runs-dir", str(tmp_path / "runs")])


def test_ner_model_is_recorded_and_resume_refuses_another(monkeypatch, tmp_path):
    from omaker.evaluation import e2e
    monkeypatch.setattr(e2e, "evaluate_system", lambda name, *a, **k: _fake_result(name))
    monkeypatch.setenv("OMAKER_NER_MODEL", "bc5cdr")
    run = e2e.main(["--systems", "llm", "--runs-dir", str(tmp_path / "runs")])
    saved = json.loads((run / "results.json").read_text(encoding="utf-8"))
    assert saved["metadata"]["ner_model"] == "bc5cdr"
    assert "NER: `bc5cdr`" in (run / "report.md").read_text(encoding="utf-8")
    monkeypatch.setenv("OMAKER_NER_MODEL", "d4data")
    with pytest.raises(ValueError, match="ner_model"):
        e2e.main(["--systems", "ner+llm", "--resume", str(run)])


def test_resume_of_a_run_recorded_before_ner_model_existed_assumes_d4data(monkeypatch, tmp_path):
    from omaker.evaluation import e2e
    monkeypatch.setattr(e2e, "evaluate_system", lambda name, *a, **k: _fake_result(name))
    monkeypatch.delenv("OMAKER_NER_MODEL", raising=False)
    run = e2e.main(["--systems", "llm", "--runs-dir", str(tmp_path / "runs")])
    path = run / "results.json"
    saved = json.loads(path.read_text(encoding="utf-8"))
    for key in ("ner_model", "exclude_pmids_sha256"):
        del saved["metadata"][key]
    path.write_text(json.dumps(saved), encoding="utf-8")
    with pytest.raises(ValueError, match="ner_model"):   # o padrão agora é o bc5cdr, não o d4data presumido
        e2e.main(["--systems", "ner+llm", "--resume", str(run)])
    monkeypatch.setenv("OMAKER_NER_MODEL", "d4data")
    assert e2e.main(["--systems", "ner+llm", "--resume", str(run)]) == run
