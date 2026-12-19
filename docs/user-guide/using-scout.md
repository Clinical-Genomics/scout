# Pinning a variant
If you find a variant that seems interesting enough that you believe someone should follow it up, you could consider "pinning it" to the case. This means that it will show up for all users to see in the case view along other pinned variants.

A variant can be pinned by anyone and likewise unpinned by anyone (not just the person who originally pinned it). The activity log will store records of who did what for future reference, however.

# Mark Causative
A variant is marked causative when it is confirmed to be disease causing in a case. The variant will show up on the [case](cases.md) page as causative variant. A case can have multiple causative variants.
When a variant is marked causative, Scout will remember the variant so when when entering a new case Scout will indicate if a variant that was previously marked causative within the same institute exists in the particular case.

# Dismissing a variant
Conversely, often it is possible to judge a variant highly unlikely to cause the patients phenotype, for one of many reasons. Perhaps it is too common locally, is of LoF type in a gene where only GoF mutation has been described in disease, lacks genotype-phenotype correlation in the case of broad panels or has no obvious conceptual impact on the protein generated. The user can choose one or more reasons to dismiss the variant. Dismissed variants are grayed out on variants display, and shown as dismissed in the case report.

# Mark a variant as mosaic
Variants can be marked as mosaic. There are some different alternatives on the variant page depending on the situation.

# Sending Sanger email
It's possible to send an email to a user defined email address with information regarding a variant for Sanger validation. You can access this functionality through the variant detail view in the upper right hand corner.

The verification status of an ordered variant is set from the case page, in the list of pinned variants. A user from the lab that takes on the order can set it to **Under verification**, so that the person who ordered it can see that the verification is in progress. Once the verification is done, set it to **True positive** or **False positive**.

# Local Frequency Database
This is not really a local *frequency* database but rather an indication if we have seen a variant before and in what form. It should work as a guide to exclude variants that exists due to artifacts in the sequencing process or if it as been observed in any of the earlier cases.
Variants are added to the database in the following way:

- For each case we pick one affected individual
- Variants are filtered out based on if they are common or have a very low call quality
- The remaining variants are stored in loqusdb

Each time the user looks at a variant scout will ask locusdb how many times it has been seen across *all* cases from all institutes (obs.), how many times it has been seen in a homozygous state (homo.) and how many cases these numbers are based on (tot.).

# Keyboard shortcuts

Press `?` on any page to list the keyboard shortcuts available there, or choose **Keyboard shortcuts** in the main menu (☰).
Shortcuts are inactive while you type in a text field.
Most keys sit under a resting left hand, leaving the right hand on the mouse. The number keys open the viewers in the order the case sidebar lists them.

| Page | Key | Action |
|------|-----|--------|
| All pages | `?` | Show the keyboard shortcuts |
| Cases | `/` or `s` | Search cases |
| Case | `s` | Open the clinical SNVs and indels (somatic SNVs for cancer cases) |
| Case | `v` | Open the clinical structural variants (somatic SVs for cancer cases) |
| Case | `r` | Open the clinical STR variants |
| Case | `d` | Open SMN and dark regions |
| Case | `e` | Edit the synopsis |
| Case | `t` | Search phenotype (HPO) terms to add |
| Case | `g` | Search for a gene to add to the dynamic panel |
| Case | `q` | Show the chromograph images of the affected individual |
| Case | `1` | Open the case in IGV |
| Case | `2` | Open the mitochondrial DNA in IGV |
| Case | `3` | Open the RNA splice junctions in IGV |
| Case | `4` | Open the full case in Gens |
| Case, variant | `c` | Write a comment |
| Variant | `a` | Classify the variant with ACMG criteria (CNV criteria for copy number variants) |
| Variant | `s` | Classify the variant with ClinGen-CGC-VICC (somatic oncogenicity) criteria (cancer cases) |
| Variant | `1` | Open the variant in IGV |

The variants lists have their own [shortcuts](variants.md#keyboard-shortcuts-on-the-variants-pages).
