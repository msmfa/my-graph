---
type: stage
---
# 01_spec - snapshot the spec into sections

One job: copy the spec doc into one file per section, so each later stage loads only the sections it needs.

## Inputs
- Working (this run): the spec doc, https://claude.ai/artifact/Y36CcxEni92gtKirKP9tAZ (a Claude Doc: read it with the Claude Docs tools, or ask Michael for a Markdown export)

Do NOT load: anything else in this workspace. This stage only copies; it decides nothing.

## Process
1. If the doc cannot be read, stop and say so.
2. Write each `##` section of the doc to its file below, its `###` headings becoming `##`. Keep wording, tables and code blocks exactly; where the doc has a diagram, leave a one-line note pointing to the doc.
3. Give each file frontmatter `type: spec`, `source:` (the doc URL), `source_rev:` (the doc's revision) and `snapshot:` (today's date).
4. If a section is new or renamed, add or rename its file and fix every stage's Inputs list that names it. Run `python -I _tools/links.py` until it reports 0 broken.

## Outputs
In `output/`, one file per section:
- [summary](output/summary.md), [product](output/product.md), [learning-approach](output/learning-approach.md), [content-pipeline](output/content-pipeline.md)
- [architecture](output/architecture.md), [data-model](output/data-model.md), [engine-api](output/engine-api.md), [tutor](output/tutor.md)
- [privacy](output/privacy.md), [validation](output/validation.md), [risks](output/risks.md), [glossary](output/glossary.md)

## Check
Michael skims the section files against the doc and writes `output/check.md`: `pass`, or `fail: <what is missing or wrong>`.
