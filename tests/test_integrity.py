"""Checagens de integridade dos corpora PubTator (omaker.corpora.integrity)."""
from pathlib import Path

import pytest

from omaker.corpora import integrity
from omaker.corpora.integrity import Report, check_all, check_corpus, check_cross, check_pubtator
from omaker.corpora.pubtator import BIORED_FILES

TITLE = "Cisplatin causes nephrotoxicity."
ABSTRACT = "Aspirin was given."


def _doc(pmid, relations=("CID\tD1\tD2",), extra_mentions=()):
    text = TITLE + " " + ABSTRACT
    lines = [f"{pmid}|t|{TITLE}", f"{pmid}|a|{ABSTRACT}",
             f"{pmid}\t0\t9\tCisplatin\tChemical\tD1",
             f"{pmid}\t17\t31\tnephrotoxicity\tDisease\tD2",
             *extra_mentions,
             *(f"{pmid}\t{r}" for r in relations)]
    assert text[17:31] == "nephrotoxicity"
    return "\n".join(lines) + "\n\n"


def _check(content):
    report = Report()
    summary = check_pubtator(content, "x/train", "|", report)
    return report, summary


def test_clean_file_has_no_errors_or_warnings():
    report, summary = _check(_doc("1") + _doc("2"))
    assert report.errors == [] and report.warnings == []
    assert (summary.pmids, summary.documents, summary.mentions, summary.relations) == ({"1", "2"}, 2, 4, 2)


def test_repeated_document_and_repeated_relation_are_errors():
    report, _ = _check(_doc("1") + _doc("1"))
    assert any("documento 1 aparece 2 vezes" in e for e in report.errors)
    report, _ = _check(_doc("3", relations=("CID\tD1\tD2", "CID\tD2\tD1")))
    assert any("repetida 2 vezes" in e for e in report.errors)


def test_unreadable_file_and_non_numeric_pmid_are_errors():
    report, summary = _check(_doc("1").replace("\t0\t9\t", "\t0\t8\t"))
    assert report.errors and "offsets" in report.errors[0] and summary.documents == 0
    report, _ = _check(_doc("PMID1"))
    assert any("fora da forma numérica" in e for e in report.errors)


def test_self_relation_missing_id_and_repeated_mention_are_counted_warnings():
    content = _doc("1", relations=("CID\tD1\tD1",),
                   extra_mentions=("1\t33\t40\tAspirin\tChemical\t-1", "1\t0\t9\tCisplatin\tChemical\tD1"))
    report, _ = _check(content)
    assert report.errors == []
    text = "\n".join(report.warnings)
    assert "1 relação(ões) de um id com ele mesmo em 1 documento(s)" in text
    assert "1 menção(ões) sem id de conceito" in text and "1 menção(ões) repetida(s)" in text


def test_pmid_in_two_splits_and_missing_file_are_errors(tmp_path):
    (tmp_path / "Train.PubTator").write_text(_doc("1") + _doc("2"), encoding="utf-8")
    (tmp_path / "Dev.PubTator").write_text(_doc("2"), encoding="utf-8")
    report = Report()
    pmids = check_corpus(tmp_path, BIORED_FILES, ",", report, "biored")
    assert pmids == {"train": {"1", "2"}, "dev": {"2"}}
    assert any("'train' e em 'dev'" in e for e in report.errors)
    assert any("Test.PubTator não existe" in e for e in report.errors)


def test_leak_list_must_match_the_biored_test_abstracts_seen_by_bc5cdr(tmp_path):
    leak = tmp_path / "leak.txt"
    leak.write_text("# comentário\n10\n", encoding="utf-8")
    biored = {"test": {"10", "11", "12"}}
    report = Report()
    check_cross(biored, {"train": {"10"}, "dev": set(), "test": {"12"}}, report, leak)
    assert report.errors == []
    assert "biored/test com PMID também no BC5CDR: 2" in report.info
    check_cross(biored, {"train": {"10", "11"}, "dev": set(), "test": set()}, report, leak)
    assert any("desatualizada" in e and "11" in e for e in report.errors)


def test_check_all_and_main_exit_code(tmp_path, capsys):
    data = tmp_path / "data"
    assert check_all(data).errors == [f"nenhum corpus em {data}"]
    (data / "biored").mkdir(parents=True)
    for i, name in enumerate(BIORED_FILES.values()):
        (data / "biored" / name).write_text(_doc(str(i + 1)), encoding="utf-8")
    assert integrity.main(["--data", str(data)]) == 0
    assert "0 erro(s)" in capsys.readouterr().out
    (data / "biored" / "Dev.PubTator").write_text(_doc("1"), encoding="utf-8")
    assert integrity.main(["--data", str(data)]) == 1


REAL = Path(__file__).resolve().parents[1] / "data"


@pytest.mark.skipif(not (REAL / "biored" / "Test.PubTator").exists(), reason="BioRED não baixado")
def test_real_corpora_have_no_integrity_errors():
    """Com os corpora baixados, nenhum erro; no CI, o job de dados roda o mesmo com --download."""
    assert check_all(REAL).errors == []
