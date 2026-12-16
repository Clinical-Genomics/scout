from enum import Enum
from typing import Literal

from pydantic import BaseModel

from scout.constants import CHROMOSOMES
from scout.constants.clinvar import (
    CITATION_DBS_API,
    GERMLINE_CLASSIF_TERMS,
    ONCOGENIC_CLASSIF_TERMS,
)

### Models used for submissions via API

CitationDB = Enum("CitationDB", {db.upper(): db for db in CITATION_DBS_API})
OncogenicityClassificationDescription = Enum(
    "OncogenicityClassificationDescription",
    {term.upper().replace(" ", "_"): term for term in ONCOGENIC_CLASSIF_TERMS},
)

GermlineClassificationDescription = Enum(
    "GermlineClassificationDescription",
    {term.upper().replace(" ", "_"): term for term in GERMLINE_CLASSIF_TERMS},
)


class Citation(BaseModel):
    db: CitationDB
    id: str


class Classification(BaseModel):
    dateLastEvaluated: str
    comment: str | None = None
    citation: list[Citation] | None = None


class OncogenicityClassification(Classification):
    oncogenicityClassificationDescription: OncogenicityClassificationDescription


class GermlineClassification(Classification):
    germlineClassificationDescription: GermlineClassificationDescription


class ObservedIn(BaseModel):
    alleleOrigin: str
    affectedStatus: str
    collectionMethod: str
    numberOfIndividuals: int


class OncoObservedIn(ObservedIn):
    presenceOfSomaticVariantInNormalTissue: str
    somaticVariantAlleleFraction: float | None = None


class Gene(BaseModel):
    symbol: str


Chromosome = Enum(
    "Chromosome", {c: c for c in CHROMOSOMES}
)  # ClinVar API accepts only 'MT' chromosome


class Variant(BaseModel):
    """It's defined by either coordinates or HGVS."""

    alternateAllele: str | None = None
    assembly: Literal["GRCh37", "GRCh38"] | None = None
    chromosome: Chromosome | None = None
    gene: list[Gene] | None = None
    hgvs: str | None = None
    start: int | None = None
    stop: int | None = None
    innerStart: int | None = None
    innerStop: int | None = None
    outerStart: int | None = None
    outerStop: int | None = None


class VariantSet(BaseModel):
    variant: list[Variant]


class Condition(BaseModel):
    db: str | None = None
    id: str | None = None
    name: str | None = None


class ConditionSet(BaseModel):
    condition: list[Condition]


class SubmissionItem(BaseModel):
    # Field necessary for the API submissions:
    recordStatus: str
    submittedAssembly: Literal["GRCh37", "GRCh38"] | None = None
    variantSet: VariantSet
    conditionSet: ConditionSet

    # Fields necessary to map the variant to a variant in Scout:
    institute_id: str
    case_id: str
    case_name: str
    variant_id: str


class OncogenicitySubmissionItem(SubmissionItem):
    # Field necessary for the API submissions:
    oncogenicityClassification: OncogenicityClassification
    observedIn: list[OncoObservedIn]


class GermlineSubmissionItem(SubmissionItem):
    observedIn: list[ObservedIn]
    germlineClassification: GermlineClassification
