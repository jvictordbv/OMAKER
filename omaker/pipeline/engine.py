"""Hybrid OMAKER engine.

  text --> NER (entities) --> candidate pairs --> PURE (relations, with confidence)
                          \\-> Qwen3 via Ollama (taxonomy: subclasses, instance typing, disjointness)
                          --> owlready2 --> HermiT --> .owl

Qwen never invents entities or relations: it only organizes the entities the NER found.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from omaker.config import ENTITY_SOURCES, LINKING_MODES, entity_source
from omaker.config import linking as linking_mode
from omaker.domain.entities import Entity
from omaker.domain.labels import BASE_CLASSES, DEFAULT_CONFIDENCE_THRESHOLD, NO_RELATION, RELATION_DOMAIN
from omaker.llm.client import DEFAULT_MODEL, LLMClient, LLMError, OllamaClient
from omaker.llm.entities import extract_entities_llm, merge_entities
from omaker.llm.relations import classify_pairs
from omaker.llm.taxonomy import ask_taxonomy, validate_taxonomy
from omaker.ontology.builder import ReasonerStatus
from omaker.ontology.iri import DEFAULT_URI_BASE, normalize_base, ontology_iri
from omaker.paths import default_checkpoint_path

RELATION_MODES = ("auto", "pure", "llm")


@dataclass(frozen=True)
class ExtractionOptions:
    """How one extraction runs. Passed explicitly, so callers (the evaluation, the GUI) never touch os.environ.

    entities: ner, llm or both; None reads OMAKER_ENTITIES.
    relations: auto (PURE if the checkpoint exists or downloads, otherwise the LLM), pure (the checkpoint is
      required) or llm (never loads nor downloads the PURE checkpoint).
    checkpoint: PURE checkpoint; None uses default_checkpoint_path().
    seed: seed sent to Ollama; None reads OMAKER_LLM_SEED.
    linking: off or mesh (joins the names of one concept and keeps its MeSH code); None reads OMAKER_LINKING.
    """
    entities: str | None = None
    relations: str = "auto"
    checkpoint: Path | None = None
    seed: int | None = None
    linking: str | None = None

    def __post_init__(self):
        if self.entities is not None and self.entities not in ENTITY_SOURCES:
            raise ValueError(f"entities='{self.entities}' inválido; use ner, llm ou both.")
        if self.relations not in RELATION_MODES:
            raise ValueError(f"relations='{self.relations}' inválido; use auto, pure ou llm.")
        if self.linking is not None and self.linking not in LINKING_MODES:
            raise ValueError(f"linking='{self.linking}' inválido; use off ou mesh.")


@dataclass(frozen=True)
class OntologyResult:
    path: str
    reasoner: ReasonerStatus
    relations_added: int


# ----------------------------------------------------------------------------- helpers
def unique_entities(entities):
    """One entry per lower-cased surface form; on conflicting types keep the best score."""
    best = {}
    for e in entities:
        key = e.text.lower()
        if key not in best or e.score > best[key].score:
            best[key] = e
    return list(best.values())


def filter_by_domain(triples, log):
    """Drops triples that violate relation domains (e.g. a symptom 'treating' something)."""
    kept = []
    for t in triples:
        sub, sub_type, rel = t[0], t[1], t[2]
        need = RELATION_DOMAIN.get(rel)
        if need and BASE_CLASSES.get(sub_type.upper()) != need:
            log(f"  [SKIP] {sub} --[{rel}]--> {t[3]}: subject is a {sub_type}, '{rel}' requires a {need}.")
            continue
        kept.append(t)
    return kept


# ----------------------------------------------------------------------------- engine
class HybridEngine:
    @staticmethod
    def _client(modelo_llm, temp_llm, log, seed=None):
        model = modelo_llm or DEFAULT_MODEL
        client = OllamaClient(model=model, seed=seed)
        client.check()
        return client

    @staticmethod
    def _relations_pure(pairs, log, checkpoint):
        from omaker.relations.model import RelationExtractorPURE

        log(f"> [PURE] Loading '{checkpoint}'...")
        model = RelationExtractorPURE.load(str(checkpoint))
        threshold = getattr(model, "threshold", None)
        if threshold is None:
            threshold = DEFAULT_CONFIDENCE_THRESHOLD
        else:
            log(f"> [PURE] Calibrated: temperature {getattr(model, 'temperature', 1.0):.2f}, "
                f"confidence threshold {threshold:.2f}.")
        return model.predict(pairs), threshold

    @staticmethod
    def _unify(entities, triples, text, log):
        from omaker.nlp import linking

        kept, triples, links = linking.unify(entities, triples, text, linking.mesh_linker())
        linked = sum(link["code"] is not None for link in links.values())
        log(f"> [MESH] {linked} of {len(kept)} concepts linked; {len(entities) - len(kept)} names joined.")
        for name, link in links.items():
            code = f" = MESH:{link['code']}" if link["code"] else ""
            also = f" (also: {', '.join(link['synonyms'])})" if link["synonyms"] else ""
            log(f"  [MESH] {name}{code}{also}")
        return kept, triples, links

    @staticmethod
    def extrair(texto, modelo_llm, temp_llm, log, ner=None, client: LLMClient | None = None, with_taxonomy=True,
                options: ExtractionOptions | None = None):
        """text -> (taxonomy, triples). Separate from OWL building so it can be tested/reused."""
        from omaker.nlp.ner import BiomedicalNER
        from omaker.nlp.pairs import generate_pairs

        options = options or ExtractionOptions()
        # Where entities come from: "ner" (model only), "llm" (Qwen only) or "both" (merged).
        source = options.entities or entity_source()
        link_to_mesh = (options.linking or linking_mode()) == "mesh"   # a typo fails here, before the models load
        # O Ollama só é conferido se alguma etapa for usar o LLM. Quando já se sabe que vai (entidades pelo LLM ou
        # taxonomia), confere logo, antes do NER; senão, só se as relações caírem no LLM (sem checkpoint do PURE).
        clients: list[LLMClient | None] = [client]

        def llm() -> LLMClient:
            current = clients[0]
            if current is None:
                current = clients[0] = HybridEngine._client(modelo_llm, temp_llm, log, options.seed)
            return current

        if source in ("llm", "both") or with_taxonomy:
            llm()

        entities: list[Entity] = []
        if source in ("ner", "both"):
            log("> [NER] Detecting biomedical entities...")
            ner_model = ner or BiomedicalNER()
            entities = ner_model.extract(texto)
            log(f"> [NER] model found {len(entities)} mentions.")
            for word, label, score in getattr(ner_model, "last_rejected", [])[:10]:
                log(f"  [NER] ignored: '{word}' labelled {label} ({score:.2f})")
        if source in ("llm", "both"):
            log(f"> [LLM-NER] Asking {llm().model} for entities (each one is verified in the text)...")
            try:
                llm_entities = extract_entities_llm(llm(), texto, temperature=min(temp_llm, 0.1))
            except LLMError as err:
                if source == "llm":
                    raise
                log(f"> [LLM-NER] skipped ({err}). Using the NER entities only.")
                llm_entities = []
            log(f"> [LLM-NER] {len(llm_entities)} verified mentions.")
            entities = merge_entities(entities, llm_entities)
        uniq = unique_entities(entities)
        if not uniq:
            raise ValueError("No biomedical entities (drug / symptom / disease) were found in the text.")
        log(f"> [NER] {len(uniq)} unique entities: " + ", ".join(f"{e.text} ({e.type})" for e in uniq))

        pairs = generate_pairs(texto, entities)
        log(f"> [PAIRS] {len(pairs)} candidate pairs.")

        triples = []
        if pairs:
            checkpoint = Path(options.checkpoint or default_checkpoint_path())
            if options.relations != "llm" and not checkpoint.exists():
                from omaker.relations import download

                download.ensure_pure_checkpoint(checkpoint, log)
            if options.relations == "pure" and not checkpoint.exists():
                raise FileNotFoundError(f"relations='pure' precisa do checkpoint do PURE em {checkpoint}.")
            if options.relations != "llm" and checkpoint.exists():
                preds, threshold = HybridEngine._relations_pure(pairs, log, checkpoint)
            else:
                preds, threshold = classify_pairs(llm(), pairs, temp_llm, log), 0.0
            best: dict[tuple[str, str, str], tuple] = {}
            for p, (rel, conf) in zip(pairs, preds, strict=False):
                if rel == NO_RELATION or (conf is not None and conf < threshold):
                    continue
                key = (p["sub_name"].lower(), rel, p["obj_name"].lower())
                if key not in best or (conf or 0) > (best[key][5] or 0):
                    best[key] = (p["sub_name"], p["sub_type"], rel, p["obj_name"], p["obj_type"], conf)
            triples = filter_by_domain(list(best.values()), log)
        log(f"> [RELATIONS] {len(triples)} triples kept.")

        links: dict[str, dict] = {}
        if link_to_mesh:
            uniq, triples, links = HybridEngine._unify(uniq, triples, texto, log)

        # with_taxonomy=False (avaliação de triplas): cada entidade fica na sua classe-base, sem chamar o LLM.
        taxonomy = ask_taxonomy(llm(), uniq, texto, temp_llm, log) if with_taxonomy else validate_taxonomy({}, uniq)
        if links:
            taxonomy["links"] = links
        return taxonomy, triples

    # ---- public API used by the GUI -----------------------------------------------------
    @staticmethod
    def construir(taxonomy, triples, nome_arquivo, pasta_destino, uri_base, log_callback, protege_exe=""):
        """taxonomy + triples -> .owl file, plus what the reasoner said about it."""
        from omaker.ontology import builder as owl_builder
        from omaker.ontology.java import find_java

        if normalize_base(uri_base)[1]:
            log_callback(f"> [IRI] URI base vazia ou inválida; usando {DEFAULT_URI_BASE}")
        world, onto = owl_builder.new_world_ontology(ontology_iri(uri_base, nome_arquivo))
        added = owl_builder.populate(onto, taxonomy, triples, log_callback)
        status = owl_builder.run_reasoner(world, log_callback, find_java(protege_exe) or "")

        os.makedirs(pasta_destino or ".", exist_ok=True)
        caminho = owl_builder.save(onto, os.path.join(pasta_destino or ".", f"{nome_arquivo}.owl"))
        log_callback(f"\n> [SUCCESS] OWL knowledge graph saved to:\n{caminho}")
        return OntologyResult(caminho, status, added)

    @staticmethod
    def gerar_ontologia(texto, nome_arquivo, modelo_llm, temp_llm, pasta_destino, uri_base, log_callback,
                        protege_exe=""):
        taxonomy, triples = HybridEngine.extrair(texto, modelo_llm, temp_llm, log_callback)
        return HybridEngine.construir(taxonomy, triples, nome_arquivo, pasta_destino, uri_base, log_callback,
                                      protege_exe=protege_exe)

    @staticmethod
    def atualizar_ontologia(caminho_owl, texto, log_callback, modelo_llm=DEFAULT_MODEL, temp_llm=0.1,
                            protege_exe=""):
        from omaker.ontology import builder as owl_builder
        from omaker.ontology.java import find_java

        taxonomy, triples = HybridEngine.extrair(texto, modelo_llm, temp_llm, log_callback)
        world, onto = owl_builder.load_world_ontology(caminho_owl)
        added = owl_builder.populate(onto, taxonomy, triples, log_callback)
        status = owl_builder.run_reasoner(world, log_callback, find_java(protege_exe) or "")
        backup = owl_builder.backup_copy(caminho_owl)   # o .owl é sobrescrito: guarda o original ao lado
        if backup:
            log_callback(f"> [BACKUP] Original ontology kept at {backup}")
        owl_builder.save(onto, caminho_owl)
        log_callback("\n> [SUCCESS] Merge finished.")
        return OntologyResult(caminho_owl, status, added)
