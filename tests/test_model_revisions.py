"""Os modelos do Hugging Face são carregados numa revisão (commit) fixa, sem internet nos testes."""
import re

import pytest
import transformers

from omaker.domain.labels import (
    BC5CDR_NER_MODEL_NAME,
    BC5CDR_NER_MODEL_REVISION,
    BIOMED_MODEL_NAME,
    BIOMED_MODEL_REVISION,
    MODEL_NAME,
    MODEL_REVISION,
    NER_MODEL_NAME,
    NER_MODEL_REVISION,
)
from omaker.nlp import synonyms


@pytest.mark.parametrize("revision", [MODEL_REVISION, NER_MODEL_REVISION, BC5CDR_NER_MODEL_REVISION,
                                      synonyms.SYNONYM_MODEL_REVISION, BIOMED_MODEL_REVISION])
def test_revisions_are_full_commit_hashes(revision):
    assert re.fullmatch(r"[0-9a-f]{40}", revision)


def test_ner_pipeline_gets_pinned_revision(monkeypatch):
    from omaker.nlp.ner import BiomedicalNER

    seen = {}
    # by name: importing sentence_transformers replaces sys.modules["transformers"] with a new lazy module
    monkeypatch.setattr("transformers.pipeline", lambda *a, **k: seen.update(k) or object())
    monkeypatch.setenv("OMAKER_NER_MODEL", "d4data")
    BiomedicalNER(device=-1)
    assert seen["model"] == NER_MODEL_NAME and seen["revision"] == NER_MODEL_REVISION


def test_bc5cdr_ner_pipeline_gets_its_pinned_revision(monkeypatch):
    from omaker.nlp.ner import BiomedicalNER

    seen = {}
    monkeypatch.setattr("transformers.pipeline", lambda *a, **k: seen.update(k) or object())
    monkeypatch.setenv("OMAKER_NER_MODEL", "bc5cdr")
    BiomedicalNER(device=-1)
    assert seen["model"] == BC5CDR_NER_MODEL_NAME == "judithrosell/BC5CDR_PubMedBERT_NER"
    assert seen["revision"] == BC5CDR_NER_MODEL_REVISION


def test_sentence_bert_gets_pinned_revision(monkeypatch):
    seen = {}
    monkeypatch.setattr(synonyms, "SentenceTransformer", lambda name, **k: seen.update(name=name, **k))
    synonyms.SynonymDetector()
    assert seen == {"name": synonyms.SYNONYM_MODEL_NAME, "revision": synonyms.SYNONYM_MODEL_REVISION}


def test_pure_pins_spanbert_revision_in_training_and_load(tiny_fp16_model, tmp_path, monkeypatch):
    """O nome do SpanBERT é servido pelo BERT mínimo; registra a revisão pedida em cada construtor."""
    from omaker.relations.model import RelationExtractorPURE

    calls = []

    def recording(cls):
        original = cls.from_pretrained

        def fake(name, *a, **k):
            calls.append((cls.__name__, name, k.pop("revision", None)))
            return original(tiny_fp16_model, *a, **k)
        return fake

    for cls in (transformers.AutoTokenizer, transformers.AutoModel, transformers.AutoConfig):
        monkeypatch.setattr(cls, "from_pretrained", recording(cls))

    model = RelationExtractorPURE()
    spanbert = [c for c in calls if c[1] == MODEL_NAME]
    assert {c[0] for c in spanbert} >= {"AutoTokenizer", "AutoModel"}
    assert all(c[2] == MODEL_REVISION for c in spanbert)

    ckpt = tmp_path / "pure.pt"
    model.save(str(ckpt))
    calls.clear()
    RelationExtractorPURE.load(str(ckpt), device="cpu")
    spanbert = [c for c in calls if c[1] == MODEL_NAME]
    assert {c[0] for c in spanbert} == {"AutoTokenizer", "AutoConfig"}
    assert all(c[2] == MODEL_REVISION for c in spanbert)
    assert not any(c[0] == "AutoModel" for c in calls)


def test_pure_pins_the_biomedical_encoder_revision(tiny_fp16_model, tmp_path, monkeypatch):
    """Com o BiomedBERT como encoder, treino e carga pedem a revisão fixa dele; o checkpoint guarda o nome."""
    from omaker.relations.model import RelationExtractorPURE

    calls = []

    def recording(cls):
        original = cls.from_pretrained

        def fake(name, *a, **k):
            calls.append((cls.__name__, name, k.pop("revision", None)))
            return original(tiny_fp16_model, *a, **k)
        return fake

    for cls in (transformers.AutoTokenizer, transformers.AutoModel, transformers.AutoConfig):
        monkeypatch.setattr(cls, "from_pretrained", recording(cls))

    model = RelationExtractorPURE(model_name=BIOMED_MODEL_NAME)
    biomed = [c for c in calls if c[1] == BIOMED_MODEL_NAME]
    assert {c[0] for c in biomed} >= {"AutoTokenizer", "AutoModel"}
    assert all(c[2] == BIOMED_MODEL_REVISION for c in biomed)
    ckpt = tmp_path / "pure.pt"
    model.save(str(ckpt))
    calls.clear()
    loaded = RelationExtractorPURE.load(str(ckpt), device="cpu")
    assert loaded.model_name == BIOMED_MODEL_NAME
    biomed = [c for c in calls if c[1] == BIOMED_MODEL_NAME]
    assert {c[0] for c in biomed} == {"AutoTokenizer", "AutoConfig"}
    assert all(c[2] == BIOMED_MODEL_REVISION for c in biomed)
