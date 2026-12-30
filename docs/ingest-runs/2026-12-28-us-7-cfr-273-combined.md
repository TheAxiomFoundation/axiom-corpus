# 7 CFR part 273 with formulas, paragraph rows and start days

Run python -m scripts.repro.ecfr_273_combined from the repository root.
The predecessor is the December 27 formula scope with provisions SHA-256
1d287371a8e5eb1c06df5c9fb9f635eec1ec70274241735bce015053d9c8db60.
Append -r2026-12-28-273-8-e-h-days to its version. Replace that scope in
the release. Keep its lock, source files and baseline entry.

All 1,318 existing IDs and texts stay intact, including the four formula
blocks and the spans computed from that rendering of 273.10. Rebuild only
273.8 from its stored text and publisher blocks. The reviewed exception
of snap-273-8-e-h handles the repeated (e)(2)(iv) label and the six-by-two
table in (h)(4). This inserts 56 rows under (e) and 9 under (h), counting
the two roots. The 21 ordinals in (f), (g) and (i) move accordingly.
Only uppercase_segments grows, by 18 new paths.

The 39 entries in sources/start-days/title-7-part-273.json bind the date
and note to the exact text and appear in both provisions and inventory.
Of these, 22 apply to new paths and 17 to held paths. Twelve notes say
“At least since” because the earliest edition checked supplies a bound.
The other 27 give the start of the present words. The three dates under
273.10 belong to (d)(7), (e)(3) and (e)(4)(ii). Their offsets come from
the formula text. The package adds no dates to 273.5, 273.6 or 273.9.

The 1,383 rows have SHA-256
87f4049c8341e10df013ce94206e470757e421eedfaa65704cf16ab7d7497cd0.
Every source is inherited. The lock for the predecessor supplies the
April 29 XML. The offline comparison used the same edition in a different
serialization only to reproduce the predecessor's row hash.
