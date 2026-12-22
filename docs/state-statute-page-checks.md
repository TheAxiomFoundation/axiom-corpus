# Checking downloaded state statute pages

A response can contradict its listing even when it parses. A rejected response
leaves the listed citation in the inventory without a provision. The gap cites
the saved response in Iowa, Hawaii and South Carolina. The New York Senate
crawl cites the parent listing and can recover on a later visit. Unrecognized
layouts alone do not establish a mismatch.

The examples below use paths relative to `data/corpus/sources/<state>/statute/`.
All the saved pages used here were read offline.

## Iowa

In `us-ia`, open
`2026-07-16-pit-east-us-ia-title-x-chapter-422/iowa-code-section-pdf/chapter-422/422.1.pdf`.
On page 1 the page number and running head are at y = 47 points.
The bold 8.97 pt line at y = 97.5 reads “422.1 Classification of chapter.”
The first regular text is at y = 108.4. The smaller footer is at y = 711.8.
The first numbered heading in the top quarter identifies the section.
A plain-font heading needs corroboration from the index caption, a section
sign or a matching running head or final footer.

The section index in `iowa-code-section-index-html/chapter-422.html` supplies
the caption. Only an isolated caption on a single page with no statute text
counts as empty. A heading can wrap (422.16). A repeal notice can begin at
the same height as the heading in a separate text span (422.5A). A reference
at the start of a wrapped body line cannot change the page identity.

## Hawaii

In `us-hi`, under
`2026-07-16-pit-east-us-hi-volume-04-chapter-235/hawaii-hrs-section-html/volume-04/HRS0235/`,
the directory filename `HRS_0235-0055_0007_0005.htm` gives 235-55.75.
The bold heading in `.WordSection1 p.RegularParagraphs` starts
“§235-55.75 Refundable earned income tax credit.”
Check the heading number after repairing suffixes split by Word markup.
A single repeal heading also identifies its section. The bold heading in
`HRS_0235-0110_0004.htm` reads “§§235-110.4 and 235-110.45 REPEALED.”
Either number belongs to that notice. A range or abbreviated list cannot
be disproved by its first number alone.

## New York

In `us-ny/2026-07-13-recovery/official-documents/us-ny-code-tax`,
the Senate headline `.nys-openleg-result-title-headline` reads “SECTION 601-A”.
The `.nys-openleg-result-breadcrumb-link` links end in `/TAX/A22` and
`/TAX/A22P1`. Their `.nys-openleg-result-breadcrumb-name` labels are
“ARTICLE 22” and “PART 1”. The `.nys-openleg-result-title-location`
also gives “Tax (TAX) CHAPTER 60, ARTICLE 22, PART 1”.
Compare an unambiguous article marker on a part with the article in its URL.
A shared part can have several referring pages. An outage heading with no
legislative links or text is a gap. No Senate article or part responses
were saved here, so the container tests use synthetic pages.

In `2026-07-06-ny-tax-article22-core-us-ny-sections-tax-601-tax-606-tax-614-tax-615-tax-616/new-york-openleg-json/TAX/614.json`,
`result.lawId` is `TAX`, `result.docType` is `SECTION` and `result.locationId`
is `614`. The request location distinguishes cache entries before the
response can be read. IDs matching `[A-Z0-9]+(?:-[A-Z0-9]+)*` keep their
names, including all five released names (601, 606, 614, 615 and 616).
Every other ID becomes an underscore followed by the hexadecimal encoding
of its UTF-8 bytes. The underscore separates the two sets. Even after case
folding, uppercasing the first set or decoding the second recovers the
original ID. This left inverse proves distinct IDs have distinct filenames.
Run IDs and ordinal-qualified gap paths retain their historical spelling.

## South Carolina

In `us-sc/2026-07-24-sc-act110-us-sc-title-12-chapter-6/south-carolina-code-html/`,
`title-12.html` has an `h2.barheader` reading “South Carolina Code of Laws
Title 12 - TAXATION” and a chapter link to `/code/t12c006.php`.
In `title-12/chapter-6.html`, the breadcrumb under `#breadcrumbs` links to
`/code/title12.php`. Inside `#contentsection`, a title block precedes the
centered “CHAPTER 6” and “South Carolina Income Tax Act” blocks. Bold
section spans start with “SECTION 12-6-10.” and identify the title again.
Check these before chapter selection or section exclusions. A maintenance
notice in place of the law or a contradictory title leaves a gap.

For a chapter without sections, look at the caption immediately following
the chapter number. A standalone or bracketed repeal or reservation label
can explain an empty chapter. A copyright footer or historical reference
cannot. The saved chapters are active. Status-only examples use synthetic
pages, including the existing “Zoning and Planning [Repealed]” fixture.
