from typing import Dict

import cyvcf2

# SNV
SWEGEN_KEYS = ["swegen", "swegenAF", "SWEGENAF"]
THOUSAND_GENOMES_KEYS = ["1000GAF"]
THOUSAND_GENOMES_MAX_KEYS = ["1000G_MAX_AF"]

EXAC_KEYS = ["EXACAF"]
EXAC_MAX_KEYS = ["ExAC_MAX_AF", "EXAC_MAX_AF", "EXACMAX_AF", "EXACMAXAF"]

# gnomAD has both SNV and SV
GNOMAD_INFO_KEYS = ["GNOMADAF", "GNOMAD_AF", "gnomADg_AF", "gnomad_svAF", "gnomad_af"]
GNOMAD_INFO_MAX_KEYS = [
    "gnomADg_AF_POPMAX",
    "GNOMADAF_popmax",
    "GNOMADAF_POPMAX",
    "GNOMADAF_MAX",
    "gnomad_popmax_af",
    "GNOMADAF_grpmax",
    "MAX_AF",
]
GNOMAD_OBS = ["GNOMADAC"]
GNOMAD_WES_MAX = ["GNOMAD_WES_AF_grpmax"]
GNOMAD_NHOMALT = ["GNOMAD_nhomalt"]
GNOMAD_NHOMALT_XX = ["GNOMAD_nhomalt_XX"]
GNOMAD_NHOMALT_XY = ["GNOMAD_nhomalt_XY"]
GNOMAD_WES = ["GNOMAD_WES_AF"]
GNOMAD_WES_OBS = ["GNOMAD_WES_AC"]
GNOMAD_WES_NHOMALT = ["GNOMAD_WES_nhomalt"]
GNOMAD_WES_NHOMALT_XX = ["GNOMAD_WES_nhomalt_XX"]
GNOMAD_WES_NHOMALT_XY = ["GNOMAD_WES_nhomalt_XY"]
GNOMAD_MT_HOM_AF = ["GNOMAD_MTAF_hom", "GNOMAD_MT_AF_HOM"]
GNOMAD_MT_HET_AF = ["GNOMAD_MTAF_het", "GNOMAD_MT_AF_HET"]
GNOMAD_MT_HOM_AC = ["GNOMAD_MTAC_hom"]
GNOMAD_MT_HET_AC = ["GNOMAD_MTAC_het"]
GNOMAD_MT_AN = ["GNOMAD_MTAN"]

# SV
CLINGEN_BENIGN_KEYS = [
    "clingen_cgh_benignAF",
    "clingen_cgh_benign",
    "clingen_cgh_benignOCC",
]

CLINGEN_PATHOGENIC_KEYS = [
    "clingen_cgh_pathogenicAF",
    "clingen_cgh_pathogenic",
    "clingen_cgh_pathogenicOCC",
]

CLINGEN_NGI_KEYS = ["clingen_ngi", "clingen_ngiAF", "clingen_ngiOCC"]

DECIPHER_KEYS = ["decipherAF", "decipher"]
CG_KEYS = ["clinical_genomics_mipAF", "clinical_genomics_mipOCC"]

# MEI
SWEGEN_ALU_KEYS = ["swegen_alu_FRQ", "swegen_alu_OCC"]
SWEGEN_HERV_KEYS = ["swegen_herv_FRQ", "swegen_herv_OCC"]
SWEGEN_L1_KEYS = ["swegen_l1_FRQ", "swegen_l1_OCC"]
SWEGEN_SVA_KEYS = ["swegen_sva_FRQ", "swegen_sva_OCC"]


def parse_frequencies(variant, transcripts):
    """Add the frequencies to a variant

    Frequencies are parsed either directly from keys in info fields or from the
    transcripts is they are annotated there.

    Args:
        variant(cyvcf2.Variant): A parsed vcf variant
        transcripts(iterable(dict)): Parsed transcripts

    Returns:
        frequencies(dict): A dictionary with the relevant frequencies
    """
    frequencies = {}

    update_frequency_from_vcf(frequencies, variant, EXAC_KEYS, "exac")
    update_frequency_from_vcf(frequencies, variant, EXAC_MAX_KEYS, "exac_max")
    update_frequency_from_vcf(frequencies, variant, GNOMAD_INFO_KEYS, "gnomad")
    update_frequency_from_vcf(frequencies, variant, GNOMAD_OBS, "gnomad_obs")
    update_frequency_from_vcf(frequencies, variant, GNOMAD_NHOMALT, "gnomad_nhomalt")
    update_frequency_from_vcf(frequencies, variant, GNOMAD_NHOMALT_XX, "gnomad_nhomalt_xx")
    update_frequency_from_vcf(frequencies, variant, GNOMAD_NHOMALT_XY, "gnomad_nhomalt_xy")
    update_frequency_from_vcf(frequencies, variant, GNOMAD_WES, "gnomad_wes_af")
    update_frequency_from_vcf(frequencies, variant, GNOMAD_WES_OBS, "gnomad_wes_obs")
    update_frequency_from_vcf(frequencies, variant, GNOMAD_WES_MAX, "gnomad_wes_max")
    update_frequency_from_vcf(frequencies, variant, GNOMAD_WES_NHOMALT, "gnomad_wes_nhomalt")
    update_frequency_from_vcf(frequencies, variant, GNOMAD_WES_NHOMALT_XX, "gnomad_wes_nhomalt_xx")
    update_frequency_from_vcf(frequencies, variant, GNOMAD_WES_NHOMALT_XY, "gnomad_wes_nhomalt_xy")

    update_frequency_from_vcf(frequencies, variant, SWEGEN_KEYS, "swegen")
    update_frequency_from_vcf(frequencies, variant, GNOMAD_INFO_MAX_KEYS, "gnomad_max")
    update_frequency_from_vcf(frequencies, variant, THOUSAND_GENOMES_KEYS, "thousand_g")
    update_frequency_from_vcf(frequencies, variant, THOUSAND_GENOMES_MAX_KEYS, "thousand_g_max")

    # For mitochondrial variants, keep both "hom" and "het" freqs
    update_mitochondrial_frequency_from_vcf(
        frequencies,
        variant,
        GNOMAD_MT_HOM_AF,
        "gnomad_mt_homoplasmic",
    )
    update_mitochondrial_frequency_from_vcf(
        frequencies,
        variant,
        GNOMAD_MT_HET_AF,
        "gnomad_mt_heteroplasmic",
    )
    update_mitochondrial_frequency_from_vcf(
        frequencies,
        variant,
        GNOMAD_MT_HOM_AC,
        "gnomad_mt_homoplasmic_ac",
    )
    update_mitochondrial_frequency_from_vcf(
        frequencies,
        variant,
        GNOMAD_MT_HET_AC,
        "gnomad_mt_heteroplasmic_ac",
    )
    update_mitochondrial_frequency_from_vcf(
        frequencies, variant, GNOMAD_MT_AN, "gnomad_mt_an"
    )

    # These are SV-specific frequencies
    update_frequency_from_vcf(frequencies, variant, ["left_1000GAF"], "thousand_g_left")
    update_frequency_from_vcf(frequencies, variant, ["right_1000GAF"], "thousand_g_right")
    update_frequency_from_vcf(frequencies, variant, ["colorsdb_af"], "colorsdb_af")

    # Search transcripts CSQ, add only if not found in VCF INFO
    update_frequency_from_transcript(frequencies, transcripts)

    return frequencies


def parse_frequency(variant, info_key):
    """Parse any frequency from the info dict

    Args:
        variant(cyvcf2.Variant)
        info_key(str)

    Returns:
        frequency(float): or None if frequency does not exist (or is ".", "0", or "-1")
    """
    raw_annotation = variant.INFO.get(info_key)
    raw_annotation = None if raw_annotation in [".", "-1", -1, 0, "0"] else raw_annotation
    frequency = float(raw_annotation) if raw_annotation else None
    return frequency


def parse_sv_frequencies(variant: cyvcf2.Variant) -> Dict:
    """Parsing of some custom sv frequencies

    These are very specific at the moment, this will hopefully get better over time when the
    field of structural variants are more developed.

    The more general SV frequencies like 1000G and gnomADsv are parsed in parse_frequencies.

    Args:
        variant(cyvcf2.Variant)

    Returns:
        sv_frequencies(dict)
    """
    sv_frequencies = {}

    update_sv_frequency_from_vcf(sv_frequencies, variant, CLINGEN_BENIGN_KEYS, "clingen_cgh_benign")
    update_sv_frequency_from_vcf(
        sv_frequencies, variant, CLINGEN_PATHOGENIC_KEYS, "clingen_cgh_pathogenic"
    )
    update_sv_frequency_from_vcf(sv_frequencies, variant, CLINGEN_NGI_KEYS, "clingen_ngi")
    update_sv_frequency_from_vcf(sv_frequencies, variant, SWEGEN_KEYS, "swegen")
    update_sv_frequency_from_vcf(sv_frequencies, variant, DECIPHER_KEYS, "decipher")
    update_sv_frequency_from_vcf(sv_frequencies, variant, CG_KEYS, "clingen_mip")
    update_sv_frequency_from_vcf(sv_frequencies, variant, ["colorsdb_af"], "colorsdb_af")

    return sv_frequencies


def parse_mei_frequencies(variant: cyvcf2.Variant) -> Dict:
    """Parsing of some custom mei frequencies."""

    mei_frequencies = {}

    update_sv_frequency_from_vcf(mei_frequencies, variant, SWEGEN_ALU_KEYS, "swegen_alu")
    update_sv_frequency_from_vcf(mei_frequencies, variant, SWEGEN_HERV_KEYS, "swegen_herv")
    update_sv_frequency_from_vcf(mei_frequencies, variant, SWEGEN_L1_KEYS, "swegen_l1")
    update_sv_frequency_from_vcf(mei_frequencies, variant, SWEGEN_SVA_KEYS, "swegen_sva")

    if any(mei_frequencies.values()):
        max_mei_frequency = max(mei_frequencies.values())
        mei_frequencies["swegen_mei_max"] = max_mei_frequency

    return mei_frequencies


def parse_sv_frequency(variant, info_key):
    """Parse a SV frequency.

    These have to be treated separately since some of them are not actually frequencies(float) but
    occurences(int)
    """
    raw_value = variant.INFO.get(info_key, 0)
    if raw_value in [".", "-1", -1, 0, "0"]:
        return None

    if any(float_str in info_key.upper() for float_str in ["AF", "FRQ"]):
        value = float(raw_value)
    else:
        value = int(raw_value)
    if value > 0:
        return value
    return None


def update_frequency_from_vcf(frequency, variant, key_list, new_key):
    """Update frequency dict if key is found

    Args:
       frequency(dict)
       variant(cyvcf2.Variant)
       key_list(str list)
       new_key: (str, key for frequency)
    Returns:
       frequency(dict): Updated if key of key_list is found in variant
    """

    for the_key in key_list:
        result = parse_frequency(variant, the_key)
        if result is not None:
            frequency[new_key] = result
            break


def update_mitochondrial_frequency_from_vcf(frequency, variant, key_list, new_key):
    """Parse mitochondrial gnomAD values while preserving valid zero values."""
    for the_key in key_list:
        raw_value = variant.INFO.get(the_key)
        if raw_value in [None, "", ".", "-1", -1]:
            continue

        frequency[new_key] = float(raw_value)
        break


def update_sv_frequency_from_vcf(frequency, variant, key_list, new_key):
    """Update frequency dict if key is found. Treat frequencies as float and
    occurances as int.

    Args:
       frequency(dict)
       variant(cyvcf2.Variant)
       key_list(str list)
       new_key: (str, key for frequency)
    Returns:
       frequency(dict): Updated if key of key_list is found in variant
    """

    for the_key in key_list:
        result = parse_sv_frequency(variant, the_key)
        if result is not None:
            frequency[new_key] = result
            break


def update_frequency_from_transcript(frequencies: dict, transcripts: list):
    """Update frequencies dict from transcript information.
    Only update frequencies that are not already set in the frequencies dict. The first available frequency found in the transcripts will be used.

    Args:
        frequencies(dict) - Updated with transcript frequencies if available
        transcripts(list of dict)
    """

    for transcript in transcripts:
        transcript_frequencies = {
            "exac": transcript.get("exac_maf"),
            "exac_max": transcript.get("exac_max"),
            "thousand_g": transcript.get("thousand_g_maf"),
            "thousand_g_max": transcript.get("thousandg_max"),
            "gnomad": transcript.get("gnomad_maf"),
            "gnomad_wes": transcript.get("gnomad_wes_af"),
            "gnomad_max": transcript.get("gnomad_max"),
            "gnomad_wes_max": transcript.get("gnomad_wes_max"),
            "gnomad_obs": transcript.get("gnomad_ac"),
            "gnomad_wes_obs": transcript.get("gnomad_wes_ac"),
            "gnomad_nhomalt": transcript.get("gnomad_nhomalt"),
            "gnomad_wes_nhomalt": transcript.get("gnomad_wes_nhomalt"),
            "gnomad_nhomalt_xx": transcript.get("gnomad_nhomalt_xx"),
            "gnomad_wes_nhomalt_xx": transcript.get("gnomad_wes_nhomalt_xx"),
            "gnomad_nhomalt_xy": transcript.get("gnomad_nhomalt_xy"),
            "gnomad_wes_nhomalt_xy": transcript.get("gnomad_wes_nhomalt_xy"),
            "gnomad_mt_homoplasmic": transcript.get("gnomad_mt_homoplasmic"),
            "gnomad_mt_heteroplasmic": transcript.get("gnomad_mt_heteroplasmic"),
        }

        for freq_type, freq_value in transcript_frequencies.items():
            if freq_value is not None and not frequencies.get(freq_type):
                frequencies[freq_type] = freq_value
