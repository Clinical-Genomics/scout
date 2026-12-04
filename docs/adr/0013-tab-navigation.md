# Links from hub pages open in a new tab, menus navigate in the same tab

- **Status:** Accepted
- **Date:** 2026-12-03
- **References:** #6778, #6780

## Context

Users work through lists in parallel: they open several variants from a filtered variants list,
or several cases from the cases list, and come back to the list without having to reload it or
re-apply its filters. Scout opened most of these links in a new tab, but some links on the same
pages did not, and some menu entries did, which users found inconsistent.

## Decision

Pages that users work from act as hubs. These are the variant lists, the cases list and other
institute lists (causatives, verified, gene variants, ClinVar and MatchMaker submissions, panels,
genes), the case page and the variant page. Links from a hub to another record page, such as
a variant, case, gene, gene panel, classification or variants list, open in a new tab with
`target="_blank" rel="noopener"`. Clickable table rows set `data-target="_blank"`.

Navigation stays in the same tab: the top menu, the sidebars, breadcrumbs, pagination and links
that reload the current page with other options. Reports, alignment viewers and external
resources open in a new tab. Ctrl/Cmd-click on a clickable row always opens a new tab.

## Consequences

New links on hub pages need a `target`, and new rows in clickable tables need `data-target`.
Users can always open a menu entry in a new tab themselves, but cannot easily keep a list when a
link replaces it.
