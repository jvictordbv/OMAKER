"""PMIDs: normalização, listas em arquivo e sobreposição entre conjuntos (vazamento entre corpora)."""
import pytest

from omaker.domain.pmids import check_disjoint, normalize_pmid, read_pmids
from omaker.paths import project_root


@pytest.mark.parametrize("raw", ["12345", "PMID:12345", "pmid-12345", " PMID 0012345 ", 12345, "pmid_12345"])
def test_normalize_pmid_accepts_common_spellings(raw):
    assert normalize_pmid(raw) == "12345"


@pytest.mark.parametrize("raw", ["", "PMC12345", "12a45", "abc"])
def test_normalize_pmid_rejects_what_is_not_a_pmid(raw):
    with pytest.raises(ValueError, match="PMID inválido"):
        normalize_pmid(raw)


def test_read_pmids_skips_comments_and_blank_lines(tmp_path):
    path = tmp_path / "lista.txt"
    path.write_text("# comentário\n\n111\nPMID:222\n  # outro\n111\n", encoding="utf-8")
    assert read_pmids(path) == {"111", "222"}


def test_check_disjoint_names_the_parts_that_share_pmids():
    check_disjoint({"train": {"1", "2"}, "dev": {"3"}, "test": {"4"}})
    with pytest.raises(ValueError, match="'train' e em 'test'.*2"):
        check_disjoint({"train": {"1", "2"}, "dev": {"3"}, "test": {"2"}})


def test_shipped_bc5cdr_overlap_list_has_the_21_test_abstracts():
    pmids = read_pmids(project_root() / "omaker" / "evaluation" / "gold" / "biored_test_em_bc5cdr.txt")
    assert len(pmids) == 21 and all(p.isdigit() for p in pmids)
