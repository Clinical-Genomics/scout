from pydantic import BaseModel


class Region(BaseModel):
    """A region in the genome"""

    build: str = "37"
    chromosome: str
    start: int
    end: int

    source: str | None = None
    display_name: str | None = None


class IscaRegion(Region):
    """A region in the genome with an ISCA id. ClinGen manage ISCA ids for ISCA, and provide
    haploinsufficiency and triplosensitivity information for the region."""

    isca_id: str

    source: str = "ClinGen ISCA"
    haploinsufficiency: str | None = None
    triplosensitivity: str | None = None
