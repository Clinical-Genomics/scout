import logging
import re

import cyvcf2

from scout.constants.clnsig import CONFLICTING_CLINSIG, ONC_CLNSIG, REV_CLINSIG_MAP

LOG = logging.getLogger(__name__)


def split_groups(value: str) -> list[str]:
    """Removes leading underscores and splits a string into a list of items."""
    value = (
        value.replace("%2c_", ",")
        .replace("%2C_", ",")
        .replace("&", ",")
        .replace("|", ",")
        .replace("/", ",")
    )
    return [item.lstrip("_").replace(" ", "_") for item in value.split(",") if item]


def parse_clnsig_onc(variant: cyvcf2.Variant) -> list[dict]:
    """Collect somatic oncogenicity ClinVar classifications for a variant, if available.

    Parses the ClinVar somatic oncogenicity INFO fields:
    - ONC: Oncogenicity classifications, potentially containing multiple values
      separated into groups.
    - CLNVID: ClinVar Variation ID, used as the identifier for the annotations.
    - ONCREVSTAT: Review status of the oncogenicity classification.
    - ONCDN: Disease or phenotype names associated with the classification.

    The review status (revstat) and disease names (dn) are stored as comma-separated
    strings, with multiple values joined by commas.

    Only classifications matching the supported ONC_CLNSIG values are retained.
    Each classification is stored as a separate dictionary containing its
    ClinVar identifier, classification, review status, and associated disease names.
    """
    if not variant.INFO.get("ONC"):
        return []

    acc = int(variant.INFO.get("CLNVID", 0))
    onc_sig_groups = split_groups(value=variant.INFO.get("ONC", "").lower())
    onc_revstat = ",".join(split_groups(value=variant.INFO.get("ONCREVSTAT", "").lower()))
    onc_dn = variant.INFO.get("ONCDN", "").replace("|", ",")

    onc_clnsig_accessions = []

    for onc_sig in onc_sig_groups:
        if onc_sig.replace("_", " ").capitalize() not in ONC_CLNSIG:
            continue

        onc_clnsig_accessions.append(
            {
                "accession": acc,
                "value": onc_sig,
                "revstat": onc_revstat,
                "dn": onc_dn,
            }
        )

    return onc_clnsig_accessions


CLNSIGCONF_TERM_COUNT = re.compile(r"^(?P<term>.*?)[_ ]?\((?P<count>\d+)\)$")


def parse_clnsig_conflicts(
    variant: cyvcf2.Variant, transcripts: list[dict] | None = None
) -> list[dict[str, int]]:
    """Parse the submitted classifications behind a ClinVar "Conflicting classifications" call.

    Reads CLNSIGCONF from the INFO field, or else CLINVAR_CLNSIGCONF from the VEP CSQ field
    (parsed transcripts required). See parse_clnsigconf for the format.
    """
    conf = variant.INFO.get("CLNSIGCONF")
    if not conf and transcripts:
        conf = transcripts[0].get("clinvar_clnsigconf")
    return parse_clnsigconf(conf) if conf else []


def parse_clnsigconf(conf: str) -> list[dict[str, int]]:
    """Parse a ClinVar CLNSIGCONF value into classifications and submission counts.

    ClinVar summarises the conflict in CLNSIGCONF, e.g.
    INFO:  CLNSIGCONF=Uncertain_significance(1)|Benign(2)|Likely_benign(2)
    VEP:   CLINVAR_CLNSIGCONF=Uncertain_significance_(1)&Benign_(2)&Likely_benign_(2)

    VEP also turns commas into "&", so "Pathogenic,_low_penetrance(1)" can arrive as
    "Pathogenic&_low_penetrance_(1)": pieces without a count belong to the next counted term.

    Terms are stored with the same numeric codes as the clnsig values (REV_CLINSIG_MAP), so that
    they can be filtered on with the ClinVar significance options. Counts for terms sharing a code
    (e.g. pathogenic and pathogenic, low penetrance) are summed.

    Returns a list of dicts with keys "value" and "count", in the order given by ClinVar.
    """
    counts: dict[int, int] = {}
    pending_pieces: list[str] = []
    for piece in re.split(r"[|&]", conf.replace("%2C", ",").replace("%2c", ",")):
        match = CLNSIGCONF_TERM_COUNT.match(piece.strip())
        if not match:
            pending_pieces.append(piece)
            continue
        pieces = pending_pieces + [match.group("term")]
        pending_pieces = []
        term = ",".join(
            sub_term.strip("_ ").replace(" ", "_")
            for piece_terms in pieces
            for sub_term in piece_terms.lower().split(",")
            if sub_term.strip("_ ")
        )
        if term not in REV_CLINSIG_MAP:
            LOG.warning("ClinVar conflict term %s does not have an internal representation", term)
        value = REV_CLINSIG_MAP.get(term, 255)
        counts[value] = counts.get(value, 0) + int(match.group("count"))

    return [{"value": value, "count": count} for value, count in counts.items()]


def parse_clnsig_low_penetrance(sig_groups: list[str]) -> list[str]:
    """If 'low_penetrance' is among the clnsig terms of an array, the term gets appended to the term immediately before in the array."""
    result = []
    for sig in sig_groups:
        if sig == "low_penetrance" and result:
            result[-1] += f",{sig}"
        else:
            result.append(sig)
    return result


def parse_clnsig(
    variant: cyvcf2.Variant, transcripts: dict | None = None
) -> list[dict[str, str | int]]:
    """Get the clnsig information

    The clinvar format has changed several times and this function will try to parse all of them.
    The first format represented the clinical significance terms with numbers. This was then
    replaced by strings and the separator changed. At this stage the possibility to connect review
    stats to a certain significance term was taken away. So now we can only annotate each
    significance term with all review stats.
    Also the clinvar accession numbers are in some cases annotated with the info key CLNACC and
    sometimes with CLNVID.
    This function parses also Clinvar annotations performed by VEP (CSQ field, parsed transcripts required)

    Returns a list with clnsig accessions
    """
    transcripts = transcripts or []
    acc = variant.INFO.get("CLNACC", variant.INFO.get("CLNVID", ""))
    sig = variant.INFO.get("CLNSIG", "").lower()
    transcripts_clnsig_set = set()
    revstat = variant.INFO.get("CLNREVSTAT", "").lower()

    clnsig_accessions = []

    if not sig and transcripts:
        if transcripts[0].get("clnsig"):
            for annotation in transcripts[0].get("clnsig", []):
                for anno in annotation.split("/"):
                    value = anno.lstrip("_")
                    if value:
                        transcripts_clnsig_set.add(value)

        # VEP 97+ annotated ClinVar info:
        if transcripts[0].get("clinvar_clnvid"):
            acc = transcripts[0]["clinvar_clnvid"]
            sig = transcripts[0].get("clinvar_clnsig")
            revstat = transcripts[0].get("clinvar_revstat")

    # There are some versions where ClinVar uses integers to represent terms
    if (not acc or (isinstance(acc, int) or acc.isdigit())) and (sig or transcripts_clnsig_set):
        revstat_groups = split_groups(revstat) if revstat else []

        sig_groups = split_groups(sig) if sig else []
        if not sig_groups and transcripts_clnsig_set:
            sig_groups = list(transcripts_clnsig_set)

        sig_groups: list[str] = parse_clnsig_low_penetrance(sig_groups)
        if not sig_groups and transcripts_clnsig_set:
            sig_groups = transcripts_clnsig_set

        for sig_term in sig_groups:
            clnsig_accession = {
                "value": int(sig_term) if sig_term.isdigit() else sig_term,
            }
            if acc:
                clnsig_accession["accession"] = int(acc)
            if revstat_groups:
                clnsig_accession["revstat"] = ",".join(revstat_groups)
            clnsig_accessions.append(clnsig_accession)

    # Test to parse the older format
    if acc and sig and not clnsig_accessions:
        acc_groups = acc.split("|")
        sig_groups = sig.split("|")
        revstat_groups = revstat.split("|")
        for acc_group, sig_group, revstat_group in zip(acc_groups, sig_groups, revstat_groups):
            accessions = acc_group.split(",")
            significances = sig_group.split(",")
            revstats = revstat_group.split(",")
            for accession, significance, revstat in zip(accessions, significances, revstats):
                clnsig_accessions.append(
                    {
                        "value": int(significance),
                        "accession": accession,
                        "revstat": revstat,
                    }
                )

    return clnsig_accessions


# ClinVar terms that make a variant load regardless of rank score
LOAD_CLINSIG = {4, 5}  # likely pathogenic, pathogenic
# A conflict loads the variant when one of its submissions is one of these
LOAD_CONFLICT_CLINSIG = {0, 4, 5}  # uncertain significance, likely pathogenic, pathogenic
# VEP CSQ fields with a ClinVar significance or conflict breakdown
VEP_CLNSIG_KEYS = ["CLINVAR_CLNSIG", "CLIN_SIG", "CLINVAR_CLNSIGCONF"]


def _clnsig_code(term: str | int) -> int | None:
    """Return the numeric code (REV_CLINSIG_MAP) of a ClinVar significance term, if known."""
    if isinstance(term, str) and term.isdigit():
        term = int(term)
    return REV_CLINSIG_MAP.get(term)


def _should_load_clnsig(sig_terms: list, conflicts: list[dict]) -> bool:
    """Decide from ClinVar significance terms and conflict breakdown if a variant is loaded.

    P/LP always load. Conflicting classifications load when a submission is P, LP or VUS,
    or when there is no breakdown (CLNSIGCONF) to tell, as for older annotations.
    """
    codes = {_clnsig_code(term) for term in sig_terms}
    if codes & LOAD_CLINSIG:
        return True
    if CONFLICTING_CLINSIG in codes:
        if not conflicts:
            return True
        return any(conflict["value"] in LOAD_CONFLICT_CLINSIG for conflict in conflicts)
    return False


def _is_pathogenic_csq(csq: str, vep_header: list[str]) -> bool:
    """Check the ClinVar fields of VEP CSQ transcripts against the load rule."""
    for raw_transcript in csq.split(","):
        entry = dict(zip(vep_header, raw_transcript.split("|")))
        if not any(entry.get(key) for key in VEP_CLNSIG_KEYS):
            continue
        sig_terms = []
        for key in ["CLINVAR_CLNSIG", "CLIN_SIG"]:
            if entry.get(key):
                sig_terms.extend(parse_clnsig_low_penetrance(split_groups(entry[key].lower())))
        conflicts = parse_clnsigconf(entry.get("CLINVAR_CLNSIGCONF") or "")
        if _should_load_clnsig(sig_terms, conflicts):
            return True
    return False


def is_pathogenic(variant: cyvcf2.Variant, vep_header: list[str] | None = None) -> bool:
    """Check if a variant has a ClinVar classification that makes it load regardless of rank score.

    Loaded are ClinVar pathogenic and likely pathogenic variants, and variants with conflicting
    classifications where at least one submission is P, LP or VUS (CLNSIGCONF). Conflicts
    without a breakdown are loaded. See docs/adr/0003-always-load-variants.md.
    The old numerical ClinVar categories are included for backwards compatibility.

    ClinVar is read from the INFO field (CLNSIG, CLNSIGCONF), and from the VEP CSQ fields
    CLINVAR_CLNSIG, CLIN_SIG and CLINVAR_CLNSIGCONF. Most variants are not in ClinVar, so the CSQ
    string is only split up when it contains "pathogenic" or "conflicting" somewhere.
    Without a VEP header the CSQ fields can't be told apart, and any CSQ mentioning those
    words loads the variant, as before.

    Returns:
        bool: If variant should be loaded based on ClinVar or not
    """
    if variant.INFO.get("CLNSIG"):
        sig_terms = [annotation["value"] for annotation in parse_clnsig(variant)]
        if _should_load_clnsig(sig_terms, parse_clnsig_conflicts(variant)):
            return True

    csq = variant.INFO.get("CSQ")
    if not csq:
        return False
    csq_lower = csq.lower()
    if "pathogenic" not in csq_lower and "conflicting" not in csq_lower:
        return False
    if not vep_header:
        return True
    return _is_pathogenic_csq(csq, vep_header)
