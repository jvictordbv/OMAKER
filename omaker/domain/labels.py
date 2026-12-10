"""Shared constants for the OMAKER relation-extraction pipeline.

Everything that must stay identical between training, inference and the OWL
export lives here, so there is a single source of truth.
"""

# Encoder (English). Change it here and nowhere else.
# The revisions are Hugging Face commits: a new upload by the model's author does not change OMAKER.
# Changing a model means changing its revision too (the "sha" of https://huggingface.co/api/models/<name>).
MODEL_NAME = "SpanBERT/spanbert-base-cased"
MODEL_REVISION = "b436fe68816aa04256692ce7e27711bf6be15513"
# Biomedical encoder (PubMedBERT, renamed BiomedBERT): vocabulary and pretraining from PubMed. Opt-in for training
# (configs/pure_biored_biomedbert.toml); a checkpoint records its encoder, so loading needs no setting.
BIOMED_MODEL_NAME = "microsoft/BiomedNLP-BiomedBERT-base-uncased-abstract-fulltext"
BIOMED_MODEL_REVISION = "e1354b7a3a09615f6aba48dfad4b7a613eef7062"
# BioLinkBERT: BERT pretrained on PubMed with citation links between abstracts (Yasunaga et al., 2022; Apache-2.0).
# Opt-in for training (configs/pure_biored_biolinkbert.toml).
BIOLINK_MODEL_NAME = "michiyasunaga/BioLinkBERT-base"
BIOLINK_MODEL_REVISION = "b71f5d70f063d1c8f1124070ce86f1ee463ca1fe"
# Pinned revision of each known encoder; another encoder name loads the latest upload (revision None).
ENCODER_REVISIONS = {MODEL_NAME: MODEL_REVISION, BIOMED_MODEL_NAME: BIOMED_MODEL_REVISION,
                     BIOLINK_MODEL_NAME: BIOLINK_MODEL_REVISION}

# Biomedical NER used to find entities in raw text.
NER_MODEL_NAME = "d4data/biomedical-ner-all"
NER_MODEL_REVISION = "015a4050c9ac99722e61c547aa9b4282bcbedc7f"
# NER trained on BC5CDR (chemicals and diseases only): the default since decision 0014 (OMAKER_NER_MODEL=bc5cdr).
BC5CDR_NER_MODEL_NAME = "judithrosell/BC5CDR_PubMedBERT_NER"
BC5CDR_NER_MODEL_REVISION = "50659916e648f1bff80db87000ff646d2b85f22c"

# Entity types. Every (S|O) x type marker is generated from this list.
ENTITY_TYPES = ("DRUG", "SYMPTOM", "DISEASE", "GENE")

# Relation labels. Order defines the class ids: changing it invalidates checkpoints.
REL2ID = {
    "treats": 0,
    "causes": 1,
    "prevents": 2,
    "no_relation": 3,
}
ID2REL = {v: k for k, v in REL2ID.items()}
NO_RELATION = "no_relation"

# Which (subject_type, object_type) pairs are worth classifying.
ALLOWED_TYPE_PAIRS = {
    ("DRUG", "SYMPTOM"),
    ("DRUG", "DISEASE"),
    ("DISEASE", "SYMPTOM"),
    ("SYMPTOM", "DISEASE"),
}

# Minimum confidence to keep a predicted triple.
DEFAULT_CONFIDENCE_THRESHOLD = 0.70

# O nome muda a cada modelo publicado: um checkpoint antigo já baixado não é confundido com o novo.
DEFAULT_CHECKPOINT = "omaker_pure_v2.pt"


def marker_tokens():
    """All typed entity markers: <S:DRUG>, </S:DRUG>, <O:DRUG>, ..."""
    tokens = []
    for role in ("S", "O"):
        for etype in ENTITY_TYPES:
            tokens.append(f"<{role}:{etype}>")
            tokens.append(f"</{role}:{etype}>")
    return tokens


# OWL layer (kept here so importing the engine does not require owlready2)
ROOT_CLASS = "BiomedicalEntity"
BASE_CLASSES = {"DRUG": "Drug", "SYMPTOM": "Symptom", "DISEASE": "Disease", "GENE": "Gene"}
# relation -> required subject base class (None = unrestricted)
RELATION_DOMAIN = {"treats": "Drug", "prevents": "Drug", "causes": None}
