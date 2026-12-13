"""Ligação dos nomes ao MeSH (ENT-16, ENT-17, ONT-18, ATU-11), com um dicionário pequeno no lugar do empacotado."""
import gzip

import pytest

from omaker.domain.entities import Entity
from omaker.nlp.linking import MeshLinker, abbreviations, concepts

ROWS = [
    ("D003924", "I", "H", "Diabetes Mellitus, Type 2"), ("D003924", "I", "P", "Type 2 Diabetes Mellitus"),
    ("D003924", "I", "N", "Type 2 Diabetes"), ("D006973", "I", "H", "Hypertension"),
    ("D006973", "I", "P", "High Blood Pressure"), ("D009202", "I", "H", "Cardiomyopathies"),
    ("D001241", "R", "H", "Aspirin"), ("D001241", "R", "P", "Acetylsalicylic Acid"),
    ("D012964", "R", "H", "Sodium"), ("D006973", "I", "N", "raised arterial pressure"),
    ("D000319", "R", "H", "Adrenergic beta-Antagonists"), ("C000001", "I", "H", "Hypertension"),
]


@pytest.fixture
def linker(tmp_path):
    path = tmp_path / "mesh.tsv.gz"
    with gzip.open(path, "wt", encoding="utf-8") as f:
        f.write("# dicionário de teste\n" + "".join("\t".join(r) + "\n" for r in ROWS))
    return MeshLinker.load(path)


# ---- ENT-16: um nome vira um código
@pytest.mark.parametrize("name, etype, code", [
    ("type 2 diabetes", "DISEASE", "D003924"),           # maiúsculas
    ("Type-2 diabetes", "DISEASE", "D003924"),           # pontuação
    ("the hypertension", "DISEASE", "D006973"),          # artigo na frente
    ("cardiomyopathy", "DISEASE", None),                 # só o plural está no dicionário: não adivinha
    ("diabetes mellitus type 2", "DISEASE", "D003924"),  # ordem das palavras
    ("high blood pressures", "SYMPTOM", "D006973"),      # plural no texto; sintoma usa o ramo de doenças
    ("β-adrenergic antagonist", "DRUG", None),
    ("adrenergic β-antagonists", "DRUG", "D000319"),     # letra grega
    ("aspirin", "DISEASE", None),                        # o tipo precisa bater
    ("aspirin", "GENE", None),
    ("unknown thing", "DISEASE", None),
    ("()", "DRUG", None),
])
def test_name_is_linked_to_its_mesh_code(linker, name, etype, code):
    assert linker.link(name, etype) == code


def test_a_descriptor_wins_over_a_supplementary_concept_with_the_same_name(linker):
    assert linker.link("Hypertension", "DISEASE") == "D006973"


@pytest.mark.parametrize("text, short, long", [
    ("Patients with type 2 diabetes (T2D) were seen.", "T2D", "type 2 diabetes"),
    ("They took acetylsalicylic acid (ASA) daily.", "ASA", "acetylsalicylic acid"),
])
def test_abbreviation_is_read_from_its_definition_in_the_text(text, short, long):
    assert abbreviations(text)[short] == long


@pytest.mark.parametrize("text", ["Aspirin (100 mg) was given.", "The group (n = 20) improved.", "No parentheses."])
def test_other_parentheses_are_not_abbreviations(text):
    assert abbreviations(text) == {}


def test_abbreviation_is_linked_through_its_long_form(linker):
    short = abbreviations("Patients with type 2 diabetes (T2D) were seen.")
    assert linker.link("T2D", "DISEASE", short) == "D003924"
    assert linker.link("T2D", "DISEASE") is None


# ---- ENT-17: nomes do mesmo conceito, sem perder nenhum
TEXT = "Aspirin was given to patients with type 2 diabetes (T2D). Acetylsalicylic acid worsened T2D."


def _entities(*items):
    return [Entity(t, i, i + len(t), e, 0.9) for i, (t, e) in enumerate(items)]


def test_names_of_one_concept_are_grouped_and_none_is_lost(linker):
    entities = _entities(("Aspirin", "DRUG"), ("type 2 diabetes", "DISEASE"), ("T2D", "DISEASE"),
                         ("Acetylsalicylic acid", "DRUG"))
    assert concepts(entities, TEXT, linker) == [
        {"code": "D001241", "names": ["Aspirin", "Acetylsalicylic acid"]},
        {"code": "D003924", "names": ["type 2 diabetes", "T2D"]}]


def test_a_symptom_and_a_disease_with_the_same_code_are_one_concept(linker):
    entities = _entities(("high blood pressure", "SYMPTOM"), ("hypertension", "DISEASE"))
    assert concepts(entities, "", linker) == [{"code": "D006973", "names": ["high blood pressure", "hypertension"]}]


def test_names_outside_mesh_are_grouped_only_by_spelling(linker):
    entities = _entities(("drug X-12", "DRUG"), ("drug X 12", "DRUG"), ("drug Y", "DRUG"))
    assert concepts(entities, "", linker) == [{"code": None, "names": ["drug X-12", "drug X 12"]}]


# ---- dicionário empacotado
@pytest.mark.parametrize("a, b, etype", [
    ("heart attack", "myocardial infarction", "DISEASE"), ("high blood pressure", "hypertension", "DISEASE"),
    ("acetaminophen", "paracetamol", "DRUG"), ("acetylsalicylic acid", "aspirin", "DRUG"),
])
def test_bundled_dictionary_joins_known_synonyms(a, b, etype):
    from omaker.nlp.linking import mesh_linker

    linker = mesh_linker()
    assert linker.link(a, etype) == linker.link(b, etype) is not None


def test_bundled_dictionary_states_its_source_and_version():
    from omaker.paths import package_resource

    with gzip.open(package_resource("mesh.tsv.gz"), "rt", encoding="utf-8") as f:
        first = f.readline()
    assert first.startswith("#") and "MeSH 2026" in first and "National Library of Medicine" in first


# ---- no motor (ENT-17, CFG-14)
SENTENCES = "Aspirin worsened type 2 diabetes (T2D). Acetylsalicylic acid caused T2D."


@pytest.fixture
def extract(stub_ner, monkeypatch, linker, tmp_path):
    """extract(**opções) -> (taxonomia, triplas, log), com o dicionário pequeno e um PURE falso."""
    from types import SimpleNamespace

    from omaker.nlp import linking
    from omaker.pipeline import engine as he
    from omaker.relations import model as pure_model

    ckpt = tmp_path / "model.pt"
    ckpt.write_bytes(b"x")
    fake = SimpleNamespace(threshold=0.5, predict=lambda pairs: [("causes", 0.9)] * len(pairs))
    monkeypatch.setattr(pure_model.RelationExtractorPURE, "load", classmethod(lambda cls, path, device=None: fake))
    monkeypatch.setattr(linking, "mesh_linker", lambda: linker)
    found = []
    for word, etype in (("Aspirin", "DRUG"), ("type 2 diabetes", "DISEASE"), ("Acetylsalicylic acid", "DRUG")):
        i = SENTENCES.index(word)
        found.append(Entity(word, i, i + len(word), etype, 0.9))
    i = SENTENCES.rindex("T2D")
    found.append(Entity("T2D", i, i + 3, "DISEASE", 0.9))

    def run(**options):
        log = []
        tax, triples = he.HybridEngine.extrair(
            SENTENCES, "qwen3:8b", 0.0, log.append, ner=stub_ner(found), with_taxonomy=False,
            options=he.ExtractionOptions(entities="ner", relations="pure", checkpoint=ckpt, **options))
        return tax, triples, log

    return run


def test_engine_links_by_default_and_changes_no_name_nor_relation(extract):
    tax, triples, log = extract()
    off_tax, off_triples, _log = extract(linking="off")
    assert triples == off_triples and len(triples) == 2
    assert tax["instances"] == off_tax["instances"] and len(tax["instances"]) == 4
    assert {"code": "D003924", "names": ["type 2 diabetes", "T2D"]} in tax["concepts"]
    assert "> [MESH] 4 of 4 names have a MeSH code." in log
    assert "  [MESH] type 2 diabetes = T2D (MESH:D003924)" in log


def test_engine_without_linking_never_loads_the_dictionary(extract, monkeypatch):
    from omaker.nlp import linking

    def forbidden():
        raise AssertionError("o dicionário não deveria ser lido")

    monkeypatch.setattr(linking, "mesh_linker", forbidden)
    assert "concepts" not in extract(linking="off")[0]


def test_engine_reads_linking_from_the_environment(extract, monkeypatch):
    monkeypatch.setenv("OMAKER_LINKING", "off")
    assert "concepts" not in extract()[0]


def test_invalid_linking_option_is_refused():
    from omaker.pipeline.engine import ExtractionOptions

    with pytest.raises(ValueError, match="off ou mesh"):
        ExtractionOptions(linking="umls")


@pytest.mark.parametrize("method", ["gerar_ontologia", "atualizar_ontologia"])
def test_public_methods_pass_the_choice_to_the_extraction(method, monkeypatch):
    from omaker.pipeline.engine import HybridEngine

    class Stop(Exception):
        pass

    def fake(*_args, options=None, **_kwargs):
        raise Stop(options.linking)

    monkeypatch.setattr(HybridEngine, "extrair", staticmethod(fake))
    args = {"gerar_ontologia": ("txt", "a", "m", 0.1, "", "", print), "atualizar_ontologia": ("a.owl", "txt", print)}
    with pytest.raises(Stop, match="off"):
        getattr(HybridEngine, method)(*args[method], linking="off")


# ---- no arquivo OWL (ONT-18, ATU-11)
T2D = {"code": "D003924", "names": ["type 2 diabetes", "T2D"]}


def _populate(onto, instances, concepts=None, triples=(), **taxonomy):
    from omaker.ontology.builder import populate

    tax = {"classes": {}, "instances": instances, "disjoint": [], **taxonomy}
    return populate(onto, tax if concepts is None else {**tax, "concepts": concepts}, list(triples), log=lambda m: None)


def _codes(world, individual):
    from omaker.ontology.alignment import DB_XREF

    return list(world[DB_XREF][individual])


def _same(individual):
    """Nomes marcados como iguais a este, nos dois sentidos e por meio de outros."""
    found, pending = set(), [individual]
    while pending:
        one = pending.pop()
        for other in individual.namespace.ontology.individuals():
            if other not in found and other is not one and (other in one.equivalent_to or one in other.equivalent_to):
                found.add(other)
                pending.append(other)
    return {i.name for i in found - {individual}}


@pytest.fixture
def onto():
    from omaker.ontology.builder import new_world_ontology

    return new_world_ontology("http://t.org/x.owl")[1]


def test_every_name_stays_and_the_same_concept_is_marked_in_the_file(onto, tmp_path):
    from omaker.ontology.builder import load_world_ontology, save

    _populate(onto, {"type 2 diabetes": "Disease", "T2D": "Disease"}, [T2D])
    path = save(onto, str(tmp_path / "x.owl"))
    assert "owl:sameAs" in (tmp_path / "x.owl").read_text(encoding="utf-8")
    world, again = load_world_ontology(path)
    assert {i.name for i in again.individuals()} == {"type_2_diabetes", "T2D"}
    assert _codes(world, again.T2D) == _codes(world, again.type_2_diabetes) == ["MESH:D003924"]
    assert _same(again.T2D) == {"type_2_diabetes"} and _same(again.type_2_diabetes) == {"T2D"}


def test_symptom_and_disease_share_the_code_but_are_not_marked_as_the_same(onto):
    """Sintoma e doença são classes disjuntas: owl:sameAs entre os dois deixaria a ontologia inconsistente."""
    _populate(onto, {"high blood pressure": "Symptom", "hypertension": "Disease", "Hypertensive": "Disease"},
              [{"code": "D006973", "names": ["high blood pressure", "hypertension", "Hypertensive"]}])
    assert _same(onto.high_blood_pressure) == set() and _same(onto.hypertension) == {"Hypertensive"}
    assert _codes(onto.world, onto.high_blood_pressure) == _codes(onto.world, onto.hypertension) == ["MESH:D006973"]


def test_disjoint_subclasses_are_not_marked_as_the_same(onto):
    _populate(onto, {"type 2 diabetes": "Chronic", "T2D": "Acute"}, [T2D],
              classes={"Chronic": "Disease", "Acute": "Disease"}, disjoint=[["Chronic", "Acute"]])
    assert _same(onto.T2D) == set()


def test_update_connects_the_new_name_to_the_individual_that_has_the_code(onto):
    _populate(onto, {"type 2 diabetes": "Disease"}, [{"code": "D003924", "names": ["type 2 diabetes"]}])
    _populate(onto, {"T2D": "Disease", "Aspirin": "Drug"}, [{"code": "D003924", "names": ["T2D"]}],
              [("Aspirin", "DRUG", "causes", "T2D", "DISEASE", 0.9)])
    assert {i.name for i in onto.individuals()} == {"type_2_diabetes", "T2D", "Aspirin"}
    assert _same(onto.T2D) == {"type_2_diabetes"} and onto.Aspirin.causes == [onto.T2D]


def test_repeating_the_update_adds_nothing(onto):
    for _ in range(3):
        _populate(onto, {"type 2 diabetes": "Disease", "T2D": "Disease"}, [T2D])
    assert _codes(onto.world, onto.T2D) == ["MESH:D003924"]
    assert len(onto.type_2_diabetes.equivalent_to) + len(onto.T2D.equivalent_to) == 1


def test_without_linking_nothing_is_marked(onto):
    from omaker.ontology.alignment import DB_XREF

    _populate(onto, {"type 2 diabetes": "Disease", "T2D": "Disease"})
    assert onto.world[DB_XREF] is None and _same(onto.T2D) == set()


# ---- geração do dicionário (ENT-16)
def _descriptor(code, heading, tree, *terms):
    xml = "".join(f"<Term><String>{t}</String></Term>" for t in (heading, *terms))
    return (f"<DescriptorRecord><DescriptorUI>{code}</DescriptorUI><DescriptorName><String>{heading}</String>"
            f"</DescriptorName><TreeNumberList><TreeNumber>{tree}</TreeNumber></TreeNumberList><ConceptList>"
            f'<Concept PreferredConceptYN="Y"><TermList>{xml}</TermList></Concept></ConceptList></DescriptorRecord>')


def _supplement(code, heading, kind):
    return (f'<SupplementalRecord SCRClass="{kind}"><SupplementalRecordUI>{code}</SupplementalRecordUI>'
            f"<SupplementalRecordName><String>{heading}</String></SupplementalRecordName><ConceptList>"
            f'<Concept PreferredConceptYN="Y"><TermList><Term><String>{heading}</String></Term></TermList></Concept>'
            "</ConceptList></SupplementalRecord>")


def test_dictionary_keeps_only_chemicals_diseases_and_rare_diseases(tmp_path):
    from omaker.nlp.mesh_build import mesh_rows

    descriptors, supplements = tmp_path / "desc.gz", tmp_path / "supp.gz"
    with gzip.open(descriptors, "wt", encoding="utf-8") as f:
        f.write("<DescriptorRecordSet>" + _descriptor("D001241", "Aspirin", "D02.1", "Acetylsalicylic Acid")
                + _descriptor("D003863", "Depression", "F01.145.126") + _descriptor("D006801", "Humans", "B01.050")
                + "</DescriptorRecordSet>")
    with gzip.open(supplements, "wt", encoding="utf-8") as f:
        f.write("<SupplementalRecordSet>" + _supplement("C000001", "rare syndrome", 3)
                + _supplement("C000002", "compound 7", 1) + "</SupplementalRecordSet>")
    assert list(mesh_rows(descriptors, supplements)) == [
        ("D001241", "R", "H", "Aspirin"), ("D001241", "R", "P", "Acetylsalicylic Acid"),
        ("D003863", "I", "H", "Depression"), ("C000001", "I", "H", "rare syndrome")]


def test_building_twice_gives_the_same_bytes(tmp_path, monkeypatch):
    from omaker.nlp import mesh_build

    rows = [("D006973", "I", "P", "High Blood Pressure"), ("D006973", "I", "H", "Hypertension")]
    monkeypatch.setattr(mesh_build, "mesh_rows", lambda *a: iter([*rows, rows[0]]))
    outs = [tmp_path / "a.gz", tmp_path / "b.gz"]
    for out in outs:
        mesh_build.main([str(tmp_path), "--out", str(out)])
    assert outs[0].read_bytes() == outs[1].read_bytes()
    with gzip.open(outs[0], "rt", encoding="utf-8") as f:
        assert [tuple(line.rstrip("\n").split("\t")) for line in f][1:] == sorted(rows, key=lambda r: (r[2], r[3]))
