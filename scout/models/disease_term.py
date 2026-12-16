from pydantic import BaseModel, field_validator


class ClinGenGeneValidity(BaseModel):
    """A ClinGen gene-disease validity curation for one gene of a MONDO disease term."""

    hgnc_id: int
    hgnc_symbol: str
    inheritance: str | None = None  # ClinGen mode of inheritance, e.g. AD, AR, XL, SD, MT, UD
    classification: str  # example: Definitive
    online_report: str | None = None
    date: str | None = None
    gcep: str | None = None  # Gene Curation Expert Panel


class DiseaseTerm(BaseModel):
    """Values that populate this class are parsed from files downloaded from OMIM
    (https://www.omim.org/), Orphadata (https://www.orphadata.com/) and
    ClinGen gene-disease validity curations (https://search.clinicalgenome.org/kb/gene-validity).
    """

    # _id: str # same as disease_id,  will be present in the disease term saved in the database
    disease_id: str  # example: OMIM:600233
    disease_nr: int  # example: 600233
    description: str
    source: str
    genes: list[int] | None = []  # List of HGNC IDs
    inheritance: list | None = []
    hpo_terms: list[str] | None = []  # List of HPO terms associated with the disease
    clingen_gene_validity: list[ClinGenGeneValidity] | None = []  # MONDO terms from ClinGen

    @field_validator("disease_nr", mode="before")
    def set_disease_nr(cls, disease_nr: str) -> int | None:
        if disease_nr:
            return int(disease_nr)
