"""Avaliador de ontologias: compara a ontologia gerada com uma de referência (AVA-28) e checa a estrutura (AVA-29)."""
import json

import pytest

from omaker.evaluation.ontology_quality import compare, main, structure, summarize
from omaker.ontology.builder import load_world_ontology, new_world_ontology, populate, save

REFERENCE = (
    {"classes": {"ViralDisease": "Disease", "Serotype": "Disease"},
     "instances": {"dengue": "ViralDisease", "fever": "Symptom", "paracetamol": "Drug", "DENV1": "Serotype"}},
    [("dengue", "DISEASE", "causes", "fever", "SYMPTOM", 0.9),
     ("paracetamol", "DRUG", "treats", "fever", "SYMPTOM", 0.9)],
)


def build(tmp_path, name, taxonomy, triples):
    _world, onto = new_world_ontology(f"http://t.org/{name}.owl")
    populate(onto, taxonomy, triples, log=lambda _m: None)
    return save(onto, str(tmp_path / f"{name}.owl"))


def summary(path):
    return summarize(load_world_ontology(str(path))[1])


def test_identical_ontologies_score_one_in_every_dimension(tmp_path):
    a = summary(build(tmp_path, "a", *REFERENCE))
    b = summary(build(tmp_path, "b", *REFERENCE))
    result = compare(a, b)
    assert {name: prf.f1 for name, prf in result.scores.items()} == {
        "individuos": 1.0, "tipos": 1.0, "classes": 1.0, "hierarquia": 1.0, "relacoes": 1.0}
    assert result.modeled_differently == []


def test_errors_are_attributed_to_the_dimension_where_they_happen(tmp_path):
    # Mesmas entidades; a relação causes sai invertida e "fever" vira doença.
    taxonomy = {"classes": REFERENCE[0]["classes"], "instances": {**REFERENCE[0]["instances"], "fever": "Disease"}}
    triples = [("fever", "DISEASE", "causes", "dengue", "DISEASE", 0.9), REFERENCE[1][1]]
    result = compare(summary(build(tmp_path, "g", taxonomy, triples)), summary(build(tmp_path, "r", *REFERENCE)))
    assert result.scores["individuos"].f1 == 1.0 and result.scores["hierarquia"].f1 == 1.0
    assert (result.scores["tipos"].tp, result.scores["tipos"].fp, result.scores["tipos"].fn) == (3, 1, 1)
    assert (result.scores["relacoes"].tp, result.scores["relacoes"].fp, result.scores["relacoes"].fn) == (1, 1, 1)
    assert result.missing["relacoes"] == [("dengue", "causes", "fever")]
    assert result.extra["relacoes"] == [("fever", "causes", "dengue")]


def test_base_classes_do_not_inflate_the_class_score(tmp_path):
    # Toda ontologia do OMAKER tem Drug, Disease...: acertá-las não é mérito da geração.
    generated = summary(build(tmp_path, "g", {"classes": {}, "instances": {"dengue": "Disease"}}, []))
    result = compare(generated, summary(build(tmp_path, "r", *REFERENCE)))
    assert result.scores["classes"].tp == 0 and result.scores["classes"].fn == 2
    assert result.scores["hierarquia"].tp == 0


def test_concept_modeled_as_class_in_one_and_individual_in_the_other_is_listed(tmp_path):
    taxonomy = {"classes": {**REFERENCE[0]["classes"], "DENV1": "Serotype"},
                "instances": {k: v for k, v in REFERENCE[0]["instances"].items() if k != "DENV1"}}
    result = compare(summary(build(tmp_path, "g", taxonomy, REFERENCE[1])), summary(build(tmp_path, "r", *REFERENCE)))
    assert result.modeled_differently == ["denv1"]


def test_structure_reports_loops_mutual_pairs_contradictions_and_isolated(tmp_path):
    taxonomy = {"classes": {}, "instances": {"dengue": "Disease", "ascites": "Symptom", "pleural": "Disease",
                                             "aspirin": "Drug", "Aedes": "Disease"}}
    triples = [("dengue", "DISEASE", "causes", "dengue", "DISEASE", 0.9),
               ("ascites", "SYMPTOM", "causes", "pleural", "DISEASE", 0.9),
               ("pleural", "DISEASE", "causes", "ascites", "SYMPTOM", 0.9),
               ("aspirin", "DRUG", "treats", "dengue", "DISEASE", 0.9),
               ("aspirin", "DRUG", "causes", "dengue", "DISEASE", 0.9)]
    report = structure(summary(build(tmp_path, "g", taxonomy, triples)))
    assert report.self_loops == [("dengue", "causes", "dengue")]
    assert report.mutual_pairs == [("ascites", "causes", "pleural")]
    assert report.contradictions == [("aspirin", "dengue")]
    assert report.isolated == ["aedes"]


def test_cli_writes_json_and_works_without_a_reference(tmp_path, capsys):
    generated, reference = build(tmp_path, "g", *REFERENCE), build(tmp_path, "r", *REFERENCE)
    out = tmp_path / "q.json"
    assert main([generated, "--reference", reference, "--json", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["comparacao"]["relacoes"]["f1"] == 1.0
    assert "relacoes" in capsys.readouterr().out
    assert main([generated]) == 0
    assert "sem ontologia de referência" in capsys.readouterr().out


def test_cli_rejects_a_missing_file(tmp_path):
    with pytest.raises(SystemExit):
        main([str(tmp_path / "nao-existe.owl")])


def test_dimension_absent_from_the_reference_is_not_measured(tmp_path, capsys):
    # Referência só com indivíduos e relações: as classes da gerada não são erro, só não há com o que comparar.
    generated = build(tmp_path, "g", *REFERENCE)
    reference = build(tmp_path, "r", {"classes": {}, "instances": {"dengue": "Disease", "fever": "Symptom"}},
                      [REFERENCE[1][0]])
    result = compare(summary(generated), summary(reference))
    assert set(result.scores) == {"individuos", "tipos", "relacoes"}
    main([generated, "--reference", reference])
    assert "não medido (a referência não tem): classes, hierarquia" in capsys.readouterr().out
