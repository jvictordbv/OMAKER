"""Ligação dos nomes ao MeSH (ENT-16, ENT-17), com um dicionário pequeno no lugar do empacotado."""
import gzip

import pytest

from omaker.domain.entities import Entity
from omaker.nlp.linking import MeshLinker, abbreviations, unify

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


# ---- ENT-17: nomes do mesmo conceito viram um indivíduo só
TEXT = "Aspirin was given to patients with type 2 diabetes (T2D). Acetylsalicylic acid worsened T2D."


def _entities(*items):
    return [Entity(t, i, i + len(t), e, 0.9) for i, (t, e) in enumerate(items)]


def test_names_of_one_concept_become_one_entity_with_the_others_as_synonyms(linker):
    entities = _entities(("Aspirin", "DRUG"), ("type 2 diabetes", "DISEASE"), ("T2D", "DISEASE"),
                         ("Acetylsalicylic acid", "DRUG"))
    kept, _triples, links = unify(entities, [], TEXT, linker)
    assert [e.text for e in kept] == ["Acetylsalicylic acid", "type 2 diabetes"]   # o nome mais longo representa
    assert links == {"Acetylsalicylic acid": {"code": "D001241", "synonyms": ["Aspirin"]},
                     "type 2 diabetes": {"code": "D003924", "synonyms": ["T2D"]}}


def test_a_mesh_name_represents_the_concept_even_when_another_name_is_longer(linker):
    entities = _entities(("the hypertensions", "DISEASE"), ("hypertension", "DISEASE"))
    kept, _triples, links = unify(entities, [], "", linker)
    assert [e.text for e in kept] == ["hypertension"]
    assert links == {"hypertension": {"code": "D006973", "synonyms": ["the hypertensions"]}}


def test_triples_are_renamed_and_repeated_facts_keep_the_best_confidence(linker):
    entities = _entities(("type 2 diabetes", "DISEASE"), ("T2D", "DISEASE"), ("Aspirin", "DRUG"))
    triples = [("Aspirin", "DRUG", "treats", "T2D", "DISEASE", 0.9),
               ("aspirin", "DRUG", "treats", "type 2 diabetes", "DISEASE", 0.6),
               ("Aspirin", "DRUG", "causes", "T2D", "DISEASE", None)]
    _kept, out, _links = unify(entities, triples, TEXT, linker)
    assert out == [("Aspirin", "DRUG", "treats", "type 2 diabetes", "DISEASE", 0.9),
                   ("Aspirin", "DRUG", "causes", "type 2 diabetes", "DISEASE", None)]


def test_relation_of_a_concept_with_itself_is_dropped(linker):
    entities = _entities(("type 2 diabetes", "DISEASE"), ("T2D", "DISEASE"))
    _kept, out, _links = unify(entities, [("T2D", "DISEASE", "causes", "type 2 diabetes", "DISEASE", 0.8)], TEXT, linker)
    assert out == []


def test_names_outside_mesh_are_kept_and_only_spelling_variants_are_joined(linker):
    entities = _entities(("drug X-12", "DRUG"), ("drug X 12", "DRUG"), ("drug Y", "DRUG"))
    kept, _triples, links = unify(entities, [], "", linker)
    assert [e.text for e in kept] == ["drug X-12", "drug Y"]
    assert links == {"drug X-12": {"code": None, "synonyms": ["drug X 12"]}}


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


def test_engine_joins_the_names_of_one_concept_when_linking_is_on(extract):
    tax, triples, log = extract(linking="mesh")
    assert [(t[0], t[2], t[3]) for t in triples] == [("Acetylsalicylic acid", "causes", "type 2 diabetes")]
    assert set(tax["instances"]) == {"Acetylsalicylic acid", "type 2 diabetes"}
    assert tax["links"]["type 2 diabetes"] == {"code": "D003924", "synonyms": ["T2D"]}
    assert "> [MESH] 2 of 2 concepts linked; 2 names joined." in log
    assert "  [MESH] type 2 diabetes = MESH:D003924 (also: T2D)" in log


def test_engine_without_linking_keeps_every_name_and_never_loads_the_dictionary(extract, monkeypatch):
    from omaker.nlp import linking

    def forbidden():
        raise AssertionError("o dicionário não deveria ser lido")

    monkeypatch.setattr(linking, "mesh_linker", forbidden)
    tax, triples, _log = extract()
    assert len(triples) == 2 and len(tax["instances"]) == 4 and "links" not in tax


def test_engine_reads_linking_from_the_environment(extract, monkeypatch):
    monkeypatch.setenv("OMAKER_LINKING", "mesh")
    assert len(extract()[0]["instances"]) == 2


def test_invalid_linking_option_is_refused():
    from omaker.pipeline.engine import ExtractionOptions

    with pytest.raises(ValueError, match="off ou mesh"):
        ExtractionOptions(linking="umls")


# ---- no arquivo OWL (GER, ATU)
def _populate(onto, instances, links=None, triples=()):
    from omaker.ontology.builder import populate

    tax = {"classes": {}, "instances": instances, "disjoint": []}
    return populate(onto, tax if links is None else {**tax, "links": links}, list(triples), log=lambda m: None)


def _annotations(world, individual):
    from omaker.ontology.alignment import DB_XREF, EXACT_SYNONYM

    return sorted(world[DB_XREF][individual]), sorted(world[EXACT_SYNONYM][individual])


def test_code_and_synonyms_are_saved_in_the_owl_file(tmp_path):
    from omaker.ontology.builder import load_world_ontology, new_world_ontology, save

    _world, onto = new_world_ontology("http://t.org/x.owl")
    _populate(onto, {"type 2 diabetes": "Disease"}, {"type 2 diabetes": {"code": "D003924", "synonyms": ["T2D"]}})
    world, again = load_world_ontology(save(onto, str(tmp_path / "x.owl")))
    assert _annotations(world, again.type_2_diabetes) == (["MESH:D003924"], ["T2D"])


def test_update_reuses_the_individual_that_already_has_the_code():
    from omaker.ontology.builder import new_world_ontology

    world, onto = new_world_ontology("http://t.org/x.owl")
    _populate(onto, {"type 2 diabetes": "Disease"}, {"type 2 diabetes": {"code": "D003924", "synonyms": []}})
    added = _populate(onto, {"T2D": "Disease", "Aspirin": "Drug"}, {"T2D": {"code": "D003924", "synonyms": []}},
                      [("Aspirin", "DRUG", "causes", "T2D", "DISEASE", 0.9)])
    assert added == 1 and {i.name for i in onto.individuals()} == {"type_2_diabetes", "Aspirin"}
    assert onto.Aspirin.causes == [onto.type_2_diabetes]
    assert _annotations(world, onto.type_2_diabetes) == (["MESH:D003924"], ["T2D"])


def test_repeating_the_update_adds_nothing():
    from omaker.ontology.builder import new_world_ontology

    world, onto = new_world_ontology("http://t.org/x.owl")
    for _ in range(2):
        _populate(onto, {"type 2 diabetes": "Disease"}, {"type 2 diabetes": {"code": "D003924", "synonyms": ["T2D"]}})
    assert _annotations(world, onto.type_2_diabetes) == (["MESH:D003924"], ["T2D"])


def test_without_links_no_annotation_property_is_created():
    from omaker.ontology.alignment import DB_XREF, EXACT_SYNONYM
    from omaker.ontology.builder import new_world_ontology

    world, onto = new_world_ontology("http://t.org/x.owl")
    _populate(onto, {"type 2 diabetes": "Disease"})
    assert world[DB_XREF] is None and world[EXACT_SYNONYM] is None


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
