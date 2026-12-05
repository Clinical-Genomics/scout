# Institutes

Scout was made as a centralized tool where multiple users from different customers could work against the same instance.
Institutes is a way to separate sensitive information from the users.
Each [case](cases.md) has to have a institute as owner.
A [user](users.md) belongs to an institute and in that way restricted to see only the cases owned by that institute.
So one instance of scout can have one or many institutes. Each institute could be the owner of multiple cases and have
multiple users attached. Each institute has to have a unique identifier, `institute_id`.

## Settings
From the Settings page, users and admins can adapt a range of settings for the institute, allowing analysis to flow with slight differences for different institutes in the same Scout instance. 

Detailed information on institute settings is available on the [institute settings documentation page](institute_settings.md).

## Causatives

The causatives page lists the variants marked causative, or partially causative, in the institute's cases. The list is
paginated, 50 variants per page, and shows the latest first. Each variant shows when and by whom it was last marked
causative, and whether it has been added to a ClinVar submission, with the status of that submission.

Filter the list with the form above it:

- **Institutes**: users with access to several institutes can list variants from more than one at a time.
- **Variant and case**: category (SNV, SV, STR, ...), clinical or research, analysis type of the case (WES, WGS,
  WGS-LR, ...), case name, and genes given as HGNC symbols or in gene panels.
- **Classification and follow-up**: ACMG classification, verification status, whether the variant is in a ClinVar
  submission, and the dates it was marked between, given as YYYY-MM-DD (YYYYMMDD and YYMMDD also work). For
  example, list causatives marked since the last ClinVar submission that are not yet in one.
- **Scores**: minimum rank score, CADD, REVEL and SpliceAI, maximum gnomAD frequency, functional and region
  annotations and inheritance models.
- **Quality**: QUAL, genotype quality (GQ) and read depth of the samples carrying the variant, VCF FILTER PASS, and
  callers that passed the variant. "Passing all thresholds" lists variants meeting every quality threshold set;
  "Failing any threshold" lists those below at least one. Variants without a value are treated as passing.

**Export CSV** downloads all variants matching the filters, not only the current page. Admins can also download them
as a managed variants infile.

## Verified

The verified page lists variants with a verification (e.g. Sanger) status set, by default true and false positives.
It has the same filters, pagination and exports as the causatives page, and shows when and by whom the verification
status was last set. The bar above the list counts true positives, false positives and other statuses among the
variants matching the filters other than verification status. With the quality filters, this shows how many false
positives remain above given quality thresholds.


