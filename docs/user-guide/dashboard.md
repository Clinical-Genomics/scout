# Dashboard

There is a dashboard available in the top left menu. The purpose of this one is to collect statistics of
cases/institutes/variants in scout.
The default is to show information for the whole instance. A user can also see specific information for the
institute/institutes that they can access.
We will here describe in more detail what the numbers mean.

  ![Case report](../img/dashboard.png)


## Time period

The **Time period** select limits the statistics to cases loaded into Scout during the last month, 3, 6 or
12 months, 2 or 5 years, or all time (default).

## Case flow

The case flow chart follows cases over the selected time period, per month or per year. It has three views.

### Cases

How many cases were:

- **Loaded**: counted by the date the case was first loaded into Scout. Reruns of a case don't count again.
- **First assigned**: counted by the date the case was first assigned to a user.
- **Solved**: cases that are solved now, counted by the date of their latest status change or causative
  variant marking.
- **Archived**: cases that are archived now, counted by the date of their latest status change or archiving.

Switch on **Cumulative** to follow the running totals over the period instead.

Solved and archived cases are counted by their current status, so a case that was solved and then archived
counts once, as archived. Scout doesn't record which status a status change set, so a solved case that later
had a new causative marked counts in the month of that last marking. Solved or archived cases without any
recorded status change (for instance cases loaded with that status) are listed below the totals for the
"All time" period. Solved and archived cases include all matching cases, also those loaded before the time
period, while the other statistics on the page only include cases loaded during the period.

### Outcome

What has happened to the cases loaded in each period: the share that is solved, archived, still open but
assigned to a user at some point, or still open and never assigned. Choose for instance the last 3 months to
follow recently loaded cases. Recent periods naturally have more open cases, since their cases have had less
time to be solved or archived.

### Time open

The median number of days from loading a case until it was first assigned to a user, and until it was solved or
archived. Each case counts in the period when it was assigned, or solved or archived, so the numbers for recent
periods are not biased towards cases that happened to be quick. The tooltip and table also show the middle half
of the cases (25th to 75th percentile) and the number of cases.

Use **Show as table** to see the numbers of any view.

## Basic statistics

### Wgs samples

The number of samples in all cases that have the analysis tag WGS (Whole Genome Sequencing).
Note that there will probably be more samples than cases.

### Wes samples

The number of samples in all cases that have the analysis tag WES (Whole Exome Sequencing).

### All cases

Total number of cases in database

### Tagged cases

The rest of the boxes shows how many cases there are with the different statuses and fraction of all.
E.g. if all cases = 100 and 10 are archived the fraction will be 10%

## Pedigree information

Displays how many cases that there are of different family sizes. Everything with more than 3 individuals is grouped
 into the 'Many' category.

## Cases with...

Some more detailed information about cases.

### Phenotype terms

Number of cases that have at least one phenotype term

Similar for the following.

## Variants

### Validation ordered

Number of variants with validation ordered. This number could be higher that **Cases with validation ordered** since one case
could have multiple variants where validation is ordered.

### Validated True Positive

Number of variants that are validated **True positive**. Fraction is **#True positive**/(**#True positive** + **#False positive**)

### Validated False Positive

Similar to the above


