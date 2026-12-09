"""BC5CDR como dados extras de treino: formato PubTator do BC5CDR, positivos, exclusão de PMIDs e download."""
import hashlib
import io
import json
import zipfile

import pytest

from omaker.relations import bc5cdr
from omaker.relations.biored import parse_pubtator

TITLE = "Lithium-induced nephrotoxicity and ocular and auditory toxicity."
ABSTRACT = "Lithium caused nephrotoxicity in rats. Aspirin reduced fever."
TEXT = TITLE + " " + ABSTRACT


def _m(pmid, mention, etype, ids, nth=0, extra=None):
    start = -1
    for _ in range(nth + 1):
        start = TEXT.index(mention, start + 1)
    cols = [pmid, str(start), str(start + len(mention)), mention, etype, ids] + ([extra] if extra else [])
    return "\t".join(cols)


def _doc(pmid):
    return "\n".join([
        f"{pmid}|t|{TITLE}",
        f"{pmid}|a|{ABSTRACT}",
        _m(pmid, "Lithium", "Chemical", "D008094"),
        _m(pmid, "nephrotoxicity", "Disease", "D007674"),
        _m(pmid, "ocular and auditory toxicity", "Disease", "D014786|D006311", extra="ocular toxicity|auditory toxicity"),
        _m(pmid, "Lithium", "Chemical", "D008094", nth=1),
        _m(pmid, "nephrotoxicity", "Disease", "D007674", nth=1),
        _m(pmid, "Aspirin", "Chemical", "D001241"),
        _m(pmid, "fever", "Disease", "-1"),
        f"{pmid}\tCID\tD008094\tD007674",
    ]) + "\n\n"


def test_parse_reads_bc5cdr_composite_mentions_cid_relations_and_drops_unnormalized_ids():
    (doc,) = parse_pubtator(_doc("10"), id_separator="|")
    composite = next(m for m in doc.mentions if m.text == "ocular and auditory toxicity")
    assert composite.ids == ("D014786", "D006311")
    assert next(m for m in doc.mentions if m.text == "fever").ids == ()
    assert doc.relations == (("CID", "D008094", "D007674"),)


@pytest.fixture
def corpus(tmp_path):
    d = tmp_path / "bc5cdr"
    d.mkdir()
    for name, pmid in zip(bc5cdr.FILES.values(), ("1", "2", "3"), strict=True):
        (d / name).write_text(_doc(pmid), encoding="utf-8")
    return d


def test_training_examples_keep_only_cid_positives_and_drop_heldout_abstracts(corpus):
    examples, info = bc5cdr.training_examples(corpus, exclude_pmids={"2"})
    assert examples and {e.relation for e in examples} == {"causes"}
    assert {(e.sub_name, e.obj_name) for e in examples} == {("Lithium", "nephrotoxicity")}
    assert info["documents"] == 2 and info["excluded_documents"] == 1 and info["negatives"] is False
    assert info["counts"] == {"causes": len(examples)} and info["revision"] == bc5cdr.BC5CDR_REVISION


def test_training_examples_with_negatives_add_no_relation_pairs(corpus):
    examples, info = bc5cdr.training_examples(corpus, exclude_pmids=set(), negatives=True)
    assert {e.relation for e in examples} == {"causes", "no_relation"}
    assert ("Lithium", "ocular and auditory toxicity") in {(e.sub_name, e.obj_name) for e in examples}
    assert info["counts"]["no_relation"] > 0


def test_training_examples_say_how_to_download(tmp_path):
    with pytest.raises(FileNotFoundError, match="omaker.relations.bc5cdr --download"):
        bc5cdr.training_examples(tmp_path, exclude_pmids=set())


def _zip_bytes():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for i, name in enumerate(bc5cdr.FILES.values()):
            zf.writestr(f"CDR_Data/CDR.Corpus.v010516/{name}", _doc(str(i + 1)))
            zf.writestr(f"__MACOSX/CDR_Data/CDR.Corpus.v010516/._{name}", "lixo")
        zf.writestr("CDR_Data/README.txt", "fora")
    return buf.getvalue()


def test_download_checks_sha256_and_extracts_only_the_three_files(tmp_path):
    data = _zip_bytes()
    digest = hashlib.sha256(data).hexdigest()
    calls = []

    def fetch(url, target):
        calls.append(url)
        target.write_bytes(data)

    dest = bc5cdr.download(tmp_path / "d", sha256=digest, fetch=fetch)
    assert sorted(p.name for p in dest.iterdir()) == sorted([*bc5cdr.FILES.values(), "CDR_Data.zip"])
    bc5cdr.download(dest, sha256=digest, fetch=fetch)
    assert len(calls) == 1   # já extraído: não baixa de novo


def test_download_with_wrong_sha256_leaves_nothing(tmp_path):
    with pytest.raises(ValueError, match="sha256"):
        bc5cdr.download(tmp_path / "d", sha256="0" * 64, fetch=lambda url, target: target.write_bytes(_zip_bytes()))
    assert list((tmp_path / "d").iterdir()) == []


def test_training_with_bc5cdr_adds_examples_without_heldout_abstracts(tmp_path):
    """O treino com extra_corpora acrescenta o BC5CDR só ao treino e tira os resumos de validação e teste do BioRED."""
    from omaker.relations.biored import load_biored
    from omaker.relations.data import save_splits
    from omaker.relations.train import run_training
    from tests.test_biored import _doc as biored_doc
    from tests.test_training import FakeModel

    biored_dir = tmp_path / "data" / "biored"
    biored_dir.mkdir(parents=True)
    for part, pmid in (("Train", "100"), ("Dev", "2"), ("Test", "3")):   # PMIDs 2 e 3 também estão no BC5CDR
        (biored_dir / f"{part}.PubTator").write_text(biored_doc(pmid), encoding="utf-8")
    save_splits(load_biored(biored_dir), biored_dir / "splits")
    extra = tmp_path / "data" / "bc5cdr"
    extra.mkdir()
    for name, pmid in zip(bc5cdr.FILES.values(), ("1", "2", "3"), strict=True):
        (extra / name).write_text(_doc(pmid), encoding="utf-8")

    from omaker.relations.config import TrainConfig
    config = TrainConfig(name="teste", data_path=str(biored_dir), splits_dir=str(biored_dir / "splits"), epochs=1,
                         runs_dir=str(tmp_path / "runs"), extra_corpora=("bc5cdr",))
    run = run_training(config, model_factory=FakeModel)
    manifest = json.loads((run / "splits" / "manifest.json").read_text(encoding="utf-8"))
    info = manifest["extra_train"]["bc5cdr"]
    assert info["documents"] == 1 and info["excluded_documents"] == 2
    train = json.loads((run / "splits" / "train.json").read_text(encoding="utf-8"))
    assert sum(r["sub_name"] == "Lithium" for r in train) == info["counts"]["causes"]
    assert manifest["counts"]["train"]["causes"] == sum(r["relation"] == "causes" for r in train)
    assert "Treino extra: bc5cdr" in (run / "report.md").read_text(encoding="utf-8")


def test_unknown_extra_corpus_is_refused(tmp_path):
    from omaker.relations.train import run_training
    from tests.test_training import FakeModel, _config
    with pytest.raises(ValueError, match="corpus extra desconhecido: chemprot"):
        run_training(_config(tmp_path, extra_corpora=("chemprot",)), model_factory=FakeModel)
