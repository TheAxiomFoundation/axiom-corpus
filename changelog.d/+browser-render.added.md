Add `request.browser_render` for official documents that only a JavaScript
application shows. The fetcher renders the page in headless Chrome through
Playwright, inlines each child frame's body in place of its iframe, and keeps
that rendered DOM as the source snapshot; a `<meta name="axiom-corpus-snapshot">`
element and the `snapshot_kind: rendered-dom` metadata key say so. A list
`html_content_selector` joins several parts of a page into one content root, and
`html_use_manifest_title` makes the manifest title the block heading. The first
use is 23 Texas Administrative Code rules from the Secretary of State viewer.
