# exposure-check

**Check what your files and your draft give away about a source, before you publish.**

Status: in design. Nothing is built yet, and nothing here is ready to rely on.

exposure-check will be a command-line tool that reads the photos, scans, PDFs and Office files
going out with a story, and the draft of the story, and lists what could help someone identify a
source: GPS positions and camera serial numbers, author names in tracked changes, PDF producer
fields, C2PA content credentials, printer tracking dots, and details in the text that narrow a
source down to a few people. It runs entirely on your machine, using a local language model for
the draft.

- The design and threat model: [`design/overview.md`](design/overview.md)
- Decisions and their reasons: [`design/decisions.md`](design/decisions.md)
- The plan for the first version: [`plans/2026-12-20-first-slice.md`](plans/2026-12-20-first-slice.md)

Licensed under the Apache License 2.0.
