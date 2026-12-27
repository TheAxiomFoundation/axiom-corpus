# Checking downloaded state statute pages

A response can contradict its listing even when it parses. Iowa, Hawaii, New
York and South Carolina compare each page with markers the publisher puts on
it. A page that contradicts its listing, or that the checks can tell holds no
law, leaves the listed citation in the inventory without a provision, and the
run goes on. A layout the checks don't recognize is not evidence of a wrong
page.

The gap cites the saved response in Iowa, Hawaii, South Carolina and the New
York OpenLegislation crawl. The New York Senate crawl cites the parent listing
and keeps no copy of the rejected page.

A page that became a gap is also removed from the download cache, so the next
run fetches it again. OpenLegislation answers follow the rule described
below. A run that reads from a source folder removes nothing. An Iowa or Hawaii
run that extracts nothing at all still stops with an error. The South Carolina
part says when a run there stops.

The examples below use paths relative to `data/corpus/sources/<state>/statute/`.
All the saved pages used here were read offline.

## Iowa

In `us-ia`, open
`2026-07-16-pit-east-us-ia-title-x-chapter-422/iowa-code-section-pdf/chapter-422/422.1.pdf`.
On page 1 the page number and running head are at y = 47 points.
The bold 8.97 pt line at y = 97.5 reads “422.1 Classification of chapter.”
The first regular text is at y = 108.4. The smaller footer is at y = 711.8.

**What is compared.** The heading starts on the first line in the top quarter of
page 1, after the page number and running head. If it starts with a section
number, all the numbers it lists are read, also when the list wraps onto the
next lines. The page is a gap if the listed section is neither one of them nor
inside a range: “422.1 and 422.3” and “422.3 through 422.5” leave out 422.2. A
plain-font heading needs corroboration from the index caption, a section sign,
or a running head or final footer that names one of its numbers.

The section index in `iowa-code-section-index-html/chapter-422.html` supplies
the caption. A PDF that prints nothing beyond section numbers and that caption,
once the running text and official notes are set aside, is a gap on any number
of pages. The running text can name the listed section or another one.

The words repealed, reserved, transferred, omitted, renumbered and expired can
explain the missing text. In a caption the word has to end a statement, as in
“Reserved.”, or have “by”, “to”, “as”, “effective”, “for future” or a date after
it, as in “Transferred to §422.3.” A second such word can come between, as in
“Repealed and replaced by”. “Reserved name.” and “Assessment of omitted
property.” are names and explain nothing. A note that starts with one of the
words explains the missing text too. So does bracketed text that is not a
history note.

**When the page is kept.** A running head or footer that names the listed
section settles that the file is its own. A list that goes on in another form,
such as “422.1 and 3” or “422.1 et seq.”, decides nothing. A caption line
worded differently from the index is kept as text. A heading can wrap (422.16),
and a repeal notice can begin at the same height as the heading in a separate
text span (422.5A). A reference at the start of a wrapped body line cannot
change the page identity.

**Outage pages.** An HTML page served in place of the PDF is a gap, because it
has no PDF header. So is a PDF without pages, which is how most cut-off
downloads open. A PDF whose only text is an outage or error notice, such as
“Service Unavailable”, is a gap too. The adapter lists the usual words of such
notices, and a page with any other word beside them is kept. A chapter index
that lists no chapter, not even a reserved one, is a gap for its title. A
section index that lists no section is a gap for its chapter.

## Hawaii

In `us-hi`, under
`2026-07-16-pit-east-us-hi-volume-04-chapter-235/hawaii-hrs-section-html/volume-04/HRS0235/`,
the directory filename `HRS_0235-0055_0007_0005.htm` gives 235-55.75.
The heading in `.WordSection1 p.RegularParagraphs` starts
“§235-55.75 Refundable earned income tax credit.”
All 423 saved section headings open with a section sign and use bold type.
Word splits 62 of them over several bold runs, so the check reads the whole
line as a browser shows it: “.7” and “6” in two touching runs are “.76”. A
number split by blanks is joined too, and a digit after it means a longer
number. A joint heading's list can go on in the next paragraph.

**What is compared.** A line that opens with a section sign or bold type is
marked. Below a bold heading, a line needs bold type to be another heading.
Below any heading, a line that goes on in lower case (“§235-1 applies”) is text,
and so is one with neither a section sign nor a number of the listed chapter
(“10-20 Years”). All marked section headings on the page are read:

1. The heading that names the listed section alone is the section's own,
   above or below others. If two do, the first one with law text counts, or the
   first one if neither has any. A list or range that starts with the listed
   number doesn't name it alone.
2. Without one, a joint heading or notice that covers the listed section with
   others is used.
3. If the marked headings name only other sections, the page is a gap.

A heading with nothing but history and notes below it is a notice. Centered
rows such as part names don't count as law text.

A section's text, history and notes are read from its heading to the next
marked heading, whichever section that one names. The name of a part,
chapter or article just above the next heading, or at the end of the page, is
left out. A name with text below it stays, because a compact has articles and a
form has parts. A numbered line of the publisher's notes is not a heading.

A section is repealed or renumbered only if its own heading says so, or if its
text is nothing but that notice (“REPEALED. L 1998, c 11, §2.”). A mention says
nothing about the section itself. The note “Chapter 416 referred to in text is
repealed.” under 235-4 is one. So is “[Section repealed January 1, 2030.” before
the text of 235-110.91. The 66 saved pages that hold a notice for their own
section agree with the entries marked “Repealed” in the contents of chapters 235
and 346.

The page belongs to another section, and is a gap, when that section's heading
has law text and no heading for the listed section stands above it. A bold line
with the listed number below that text is a quote. If the other section's line
has a section sign but no bold type, a bold heading for the listed section
below it still counts. An old notice above the other section's heading makes no
difference: the page for 346-51 is not the page for 346-53, although its notice
covers both numbers.

One notice can cover several sections: the heading in
`HRS_0235-0110_0004.htm` reads “§§235-110.4 and 235-110.45 REPEALED.” When a
joint heading spells out every number, the listed section must be one of them
or fall in a range. All the numbers in the heading count, also after other
words, as in “235-10 to 235-12 [OLD] and 235-14 to 235-16”. Ranges are compared
by whole section number, so the notice for 346-37.4 to 346-37.6 would also be
accepted for 346-37.3.

**An old notice above the section in force.** In
`2026-07-03-hi-hrs-us-hi-chapter-346/hawaii-hrs-section-html/volume-07/HRS0346/`,
`HRS_0346-0051.htm` prints “§§346-51 to 346-62 [OLD] REPEALED.” and, below it,
“§346-51 Public assistance and child welfare services administered by
department.” No other saved page has two marked headings. The reader gives the
section in force, with its own text and without the status “repealed”. The
notice stays in the source history, because its range covers the section. A
notice above the heading that leaves the listed section out is not kept there.

In the scopes stored before 2026-12-23, 346-51 was read from the old notice. It
has the heading “OLD REPEALED”, the status “repealed” and no body there.
`docs/ingest-runs/2026-12-23-hi-sc-section-text-successors.md` lists the
corrected scopes.

**When the page is kept.** A line that starts with the listed number is
accepted without a mark if no marked heading stands above it and none below it
names the section alone. Any other numbered line without a mark may be a
cross-reference, so it contradicts nothing. An abbreviated list, or a heading
with other digits in it, cannot exclude a section. An unmarked joint notice
that can include the listed section is used when no marked heading follows. An
accepted page is always filed under the listed number. A page with the right
heading and no text below it is not checked further.

A contents page is not a section page. In `HRS0235.html` under
`hawaii-hrs-chapter-index-html/volume-04/`, the bold row “CHAPTER 235” precedes
unmarked entries for every section, the listed one included. Unmarked lines
below such a row are never headings.

**Outage pages.** A section page without a heading is a gap, whatever its words
say. A volume directory that lists no chapter is a gap for its volume. A
chapter directory that lists no section file is a gap for its chapter, unless
the chapter index says the chapter is repealed.

## New York

In `us-ny/2026-07-13-recovery/official-documents/us-ny-code-tax`,
the Senate headline `.nys-openleg-result-title-headline` reads “SECTION 601-A”.
The `.nys-openleg-result-breadcrumb-link` links end in `/TAX/A22` and
`/TAX/A22P1`. Their `.nys-openleg-result-breadcrumb-name` labels are
“ARTICLE 22” and “PART 1”. The `.nys-openleg-result-title-location`
also gives “Tax (TAX) CHAPTER 60, ARTICLE 22, PART 1”.

**What is compared on Senate pages.** Each page is compared with its address
before its links are followed or an earlier copy is replaced.

- A form posts back to the page's own address, such as
  `/legislation/laws/TAX/601-A`. If the page has exactly one such address, it
  must be the requested one.
- The title location prints the law code, as in “Tax (TAX)”. The law's own page
  is compared too.
- `A22` is headed “ARTICLE 22” and `A22P1` “PART 1”.
- A section's address is headed by its own number, as `601-A` is by “SECTION
  601-A”. Letters can come before the number in the address, so “SECTION 1” fits
  `A1S1`. A list or a range of sections has to include the number. A chapter,
  title, article or part headline doesn't fit a section's address.
- A part's labels, title location and breadcrumb links name the article above
  it, letters included (“ARTICLE 22-A”).
- A page that lists itself or a page above it as a child is the wrong page.

**When a Senate page is kept.** Each comparison needs one plain value on the
page. Without it the page is kept. Roman numerals are not compared, and neither
is a headline with more than section numbers in it, such as “SECTION 602
[REPEALED]”. Ranges are compared by whole numbers, so “SECTIONS 601 TO 605” also
fits `605-A`. A range is not compared with an address that starts with letters.
A section page with a headline and no law text is not checked for its missing
text. A shared part can have several referring pages. Its first usable answer is
saved, and later answers don't replace it.

**Outage pages.** An outage notice on a Senate page counts only when the page
has no item links and no law text. A short notice in the place of the law text,
without a section sign, is not law text, even under the right headline.

All 11 saved Senate section pages carry their own form address and law code, and
each is headed by its own section number. No Senate article or part responses
were saved here, so the container tests use synthetic pages.

In `2026-07-06-ny-tax-article22-core-us-ny-sections-tax-601-tax-606-tax-614-tax-615-tax-616/new-york-openleg-json/TAX/614.json`,
`result.lawId` is `TAX`, `result.docType` is `SECTION` and `result.locationId`
is `614`. Each answer is judged by itself. It is refused if it can't be read, has
no document, belongs to another law, is not a section or has no text. The run's
errors name each refused answer and the reason.

An answer with another `result.locationId` is refused for the requested section
too. Its text is still filed under the section it names, unless that section was
requested and has an answer of its own. So a run that asks only for 615 and is
given 616 goes on, with text for 616 and a gap for 615. A section with a refused
answer is a gap unless another answer names it.

A run for chosen sections stops with an error if no answer has a usable section,
or if one of the sections can't be fetched at all.

The request location distinguishes cache entries before the response can be
read. IDs matching `[A-Z0-9]+(?:-[A-Z0-9]+)*` keep their names, including all
five released names (601, 606, 614, 615 and 616). Every other ID becomes an
underscore followed by the hexadecimal encoding of its UTF-8 bytes. The
underscore separates the two sets. Even after case folding, uppercasing the
first set or decoding the second recovers the original ID. This left inverse
proves distinct IDs have distinct filenames.

A run ID uses the same names, so runs for `614-1` and `614.1` have different
files. Gap paths carry an ordinal and retain their historical spelling. A
response saved under its historical name is still read when its
`result.locationId` is the requested ID in any letter case. An answer for
`131-A` serves a request for `131-a`, but one for `614-1` doesn't serve `614.1`.

A refused answer leaves the download cache only if an API key is set, because
without one nothing could replace it. The cache can hold a section's accepted
answer in a file named for another section, for example 614.1's answer in the
historical `614-1.json`. If that file is refused for 614-1, the answer is first
saved under 614.1's own name. A file already there that the run did not read
stays as it is. In a crawl of whole laws, an unusable law file leaves the cache
under the same rule.

## South Carolina

In `us-sc/2026-07-24-sc-act110-us-sc-title-12-chapter-6/south-carolina-code-html/`,
`title-12.html` has an `h2.barheader` reading “South Carolina Code of Laws
Title 12 - TAXATION” and a chapter link to `/code/t12c006.php`.
In `title-12/chapter-6.html`, the breadcrumb under `#breadcrumbs` links to
`/code/title12.php`. Inside `#contentsection`, a title block precedes the
centered “CHAPTER 6” and “South Carolina Income Tax Act” blocks. Bold
section spans start with “SECTION 12-6-10.” and identify the title again.

**What is compared.** The page heading and breadcrumb must not name another
title. Neither may the chapter links of a title page or the section headings
of a chapter page, when they all agree. A “CHAPTER n” caption names the page's
chapter. A joint caption, such as “CHAPTERS 7 AND 8” or “CHAPTERS 7 TO 9”, names
all of its chapters. Without a caption, the section headings name the chapter
when they all agree. A page that names only another chapter is a gap. These
checks run before chapter selection and section exclusions.

**What is a caption.** The word chapter, article, part, subchapter, subarticle or
subpart starts a printed line and a number follows it: “6”, “2A”, “XIV”, “B” or
“ONE”. Capitals don't matter. The name can follow on the same line, as in
“PART A - General”. A line that goes on with a lower-case word, or has a comma
after the number and ends with a full stop, is a sentence. A row of a table is
not a caption.

A chapter without sections needs a reason on the page. The publisher's label
gives one: “[Repealed]” at the end of the caption or on a line of its own after
it. Repealed, reserved, transferred and renumbered are read, in square or round
brackets, and an act or a date can follow the word. The label can also end the
chapter's line in the title listing. A chapter's name ends at the next caption
of any kind, so “[Reserved]” below “PART 1” or “Article I.” is that division's
label and gives the chapter no status.

Text below the chapter's name is a reason too. It can be an editor's note, a
heading for a range of sections or “This chapter was repealed by 1995 Act No.
76.” So is a label on every article, or on every part if the chapter has no
articles. Captions, a section number with nothing below it, a service notice, a
copyright line and the site's own text around the law are not. Neither is the
text of another chapter further down the page. A chapter with nothing else is a
gap.

One list of wordings says what a service notice is, such as “Service
Unavailable”, “Scheduled maintenance” or “Please try again later.” It matters
only on a page with nothing else.

**Where a section ends.** A section runs from its heading to the next section
heading, joint section heading, chapter, article or part caption, or the site's
footer. Its text, history and status are read from there alone. The history line
comes last in a section, so a caption with that line still to come belongs to
the section. An interstate compact prints its own articles that way. For the same
reason, a line such as “Sections 12-7-10 and 12-7-20.” above the history line is
text. In capitals it is a joint heading anywhere. A note for a
range of sections is no section's text and is not stored when the chapter has
sections. After the history line, a line in a note that looks like a caption
also ends the section.

A section number with no caption and no text, or with only a notice below it, is
a gap for that section. The chapter page then leaves the download cache, since
it may have been cut off.

**When the page is kept.** A lettered chapter (“CHAPTER 2A”) and an “ARTICLE n”
caption can't be compared with the digits in the link, so neither counts as
another chapter. A label with a date or an act sets no status while the page has
a section still in force. “Reserved Funds” is a name, not a label. A second line
below the chapter's caption counts as text, so a chapter whose name takes two
lines is kept even if nothing follows. A section with a caption and no text is
not checked further.

**Outage pages.** A chapter page with no sections and no chapter or article
line is a gap, whatever its words say. A notice beside listed chapters or
sections is ignored, since it can be about another service of the site.

A title page that lists no chapter leaves the download cache in every run. It
is a gap when the run selects its title or covers every chapter, or when the
page carries an outage notice. In a run over all titles for one chapter number,
a page without a notice is named in the run's errors instead, because nothing
shows that its title has that chapter.

A South Carolina run that extracts nothing stops with an error, with two
exceptions. It goes on if a title page was an outage page or named another
title, and if the run selects one title whose page lists no chapter.

A session-law overlay for a section of a rejected page is named in the run's
errors. An overlay for a section missing from a usable page still stops the
run.

The saved chapters are active. Status-only examples use synthetic pages,
including the existing “Zoning and Planning [Repealed]” fixture. All 157
sections of the saved chapter 6 page end with a history line, and none has an
article or part caption inside it.

In the scopes stored before 2026-12-23, the text of 12-6-5600, the last section
of that page, ends with the site's footer. So does 59-2-160.
`docs/ingest-runs/2026-12-23-hi-sc-section-text-successors.md` lists the
corrected scopes.
