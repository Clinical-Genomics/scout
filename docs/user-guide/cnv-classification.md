# CNV classification

Copy number losses and gains can be classified with the ACMG/ClinGen technical standards for
constitutional copy number variants,
[Riggs et al. 2020](https://doi.org/10.1038/s41436-019-0686-8). The form follows the scoring
rubrics of the [ClinGen CNV Pathogenicity Calculator](https://cnvcalc.clinicalgenome.org/cnvcalc/).

## Opening the form

On a structural variant page, the classification panel has a **Classify CNV** button for
deletions, duplications and CNVs. The form opens with the copy number loss rubric for deletions,
and the copy number gain rubric for duplications. Use the buttons at the top of the form to switch
rubric, for instance for a CNV caller variant without a known direction.

The SNV classification page (Richards et al. 2015) remains available as **Classify with SNV
criteria**, for small SVs such as intragenic events.

## Scoring

Each criterion has suggested points, and many have a range: for instance, 2C-1 (partial overlap
with the 5' end of an established haploinsufficient gene, coding sequence involved) suggests 0.90
points within 0.45 to 1.00. Check the criteria that apply and adjust their points within the
range. Where the rubric gives points per case, family or study, enter the sum, up to the maximum
total. Points outside the allowed range are limited to it when saved.

Some criteria may not be combined, as in the ClinGen calculator. Checking one unchecks the others:

- 1A and 1B; 1B and all criteria of section 2; all criteria of section 2 with each other
- 3A, 3B and 3C
- 4A to 4D; 4F to 4H; 4K with 4I or 4J; 4L and 4M
- all criteria of section 5

The total score gives the classification:

| Score            | Classification         |
|------------------|------------------------|
| 0.99 or more     | Pathogenic             |
| 0.90 to 0.98     | Likely pathogenic      |
| -0.89 to 0.89    | Uncertain significance |
| -0.90 to -0.98   | Likely benign          |
| -0.99 or less    | Benign                 |

Saving the form stores the evaluation together with the SNV ACMG evaluations, and sets the
variant's ACMG classification. The evaluation is listed on the variant page with its score, and
the case report shows the score and the criteria with their points and comments. Deleting the
latest evaluation reverts the variant to the previous classification, as for SNVs.

## Hints

For variants with a single interval, the form shows:

- the number of genes in Scout's gene collection that overlap the interval, and the section 3
  criterion it suggests. Riggs et al. count protein-coding RefSeq genes, while Scout's gene
  collection may include other HGNC genes, so check the count.
- genes and ISCA regions in the interval with a ClinGen haploinsufficiency or triplosensitivity
  curation of sufficient or emerging evidence, or with dosage sensitivity unlikely, and whether
  they are completely or partially overlapped. These need the ClinGen dosage sensitivity data to
  be loaded in Scout.

The hints do not check any criteria. Breakpoint details, such as which exons of a gene are
affected, need to be assessed by the user.

## API

The scoring is available without login at `/api/v1/cnv_acmg`, for instance
`/api/v1/cnv_acmg?type=cnv_loss&criterion=2A&criterion=5B:-0.45`. `type` is `cnv_loss` or
`cnv_gain`, and each `criterion` is a criterion code optionally followed by `:` and the points
given. The response contains the classification, the total points, the points of each criterion
and any criteria that should not be combined.
