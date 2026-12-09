# Query findings

Results checked on November 18, 2026 against the loaded, pinned dataset. These are snapshot
results, not live Hub statistics. Parameters below are the defaults in `sql/queries/`.
The implemented queries ran without MySQL warnings and matched their independent reference
checks. Q5 includes a bounded traversal of paper-linked model families.
The [evidence guide](evidence/README.md) links the saved verification records and separates
those full-data checks from the automated fixture tests.

| Query | Result | Interpretation |
|---|---|---|
| Q1: text-generation, created since January 2025 | Qwen3-0.6B leads with 29,308,906 rolling 30-day downloads; Qwen3-8B has 11,999,934. | Popularity within the selected task and creation period; older models are excluded. |
| Q2: direct derivatives | FLUX.1-dev has 43,410 children, including 42,696 adapters. Qwen1.5-0.5B has 32,534 children. | Immediate reuse, often dominated by adapter collections; not total descendants or model quality. |
| Q3: Llama-3.1-8B-Instruct, six generations | 14,718 models including the root; 7,126 direct children and 6,056 at generation two. | Each model appears once at its shortest depth. The depth bound can omit more distant descendants. |
| Q4: datasets for text-generation | structured_data_with_cot_dataset_512_v2 has 2,597 linked models; fineweb-2-trimming has 1,665. | Declared dataset references, not verified training usage or training volume. |
| Q5: paper reach within two generations | AssistanceZero has 98,580 directly citing models and no additional descendants. Qwen Technical Report has 305 direct and 71,135 additional models (71,440 total); BoolQ has 1,317 direct and 62,161 additional models (63,478 total). | Distinct model reach from citations plus lineage, not verified scholarly influence. Directly citing models are excluded from the additional count. |
| Q6: five authors per task | For text-generation, Qwen has 150,835,802 downloads across 307 models; NVIDIA has 28,330,438 across 259 models. | Sum of model downloads per publishing account, not unique users. |
| Q7: August 26 to September 23, 2026 | Qwen3-VL-8B-Instruct rises from 7,618,848 to 18,555,061 downloads, a change of 10,936,213. Krea-2 gains 7,657,059. | Absolute change between rolling 30-day counts, not percentage growth or downloads accumulated over the interval. |
| Q8: September 23, 2026 | all-MiniLM-L6-v2 leads with 245,656,284 downloads; ms-marco-MiniLM-L6-v2 has 87,160,224; bge-small-en-v1.5 has 63,423,862. | Historical rolling 30-day counts within the tracked cohort. |
| Q9: quantizer coverage | mradermacher covers 38,321 distinct direct parents with 58,503 quantized models; tensorblock covers 4,572 parents. | Breadth of publishing, deduplicated across variants of the same parent. |
| Q10: literal Llama-3.1 search | 17,965 matches; Llama-3.1-8B-Instruct leads with 6,079,804 downloads. | Full identifier substring matches, not proof of lineage. |
| Q11: offset 100,000 | The returned models have two likes. | Likes are highly skewed; deep pages contain many ties, resolved by downloads and model ID. |

## Findings needing care

- **Publisher concentration affects Q4.** Of the 1,665 text-generation models referencing
  `lbourdois/fineweb-2-trimming`, 1,664 belong to `alphaedge-ai`. One account drives almost
  the entire count. This is a correct linkage count, but does not establish broad adoption
  or confirm the accuracy of the model cards.
- **Repeated model collections affect Q5.** AssistanceZero's 98,580 citing models span 9,530
  authors, all lack a task, and 91,519 have `blockassist-bc-` in their identifier. The shared
  naming pattern warrants care when interpreting the lead. Qwen Technical Report instead
  gains most of its reach through lineage. Neither result establishes independent paper
  adoption by every reached model. The transform already removes the default model-card
  citation `1910.09700` (396,067 rows); other repeated references remain as source metadata.
- **Paper details can be missing.** Twenty-two referenced papers are stubs with no title.
  Q5 keeps these references and displays their IDs rather than dropping their model links.
  Their bibliographic details have not been verified.
- **Most models have no task.** 2,038,532 of 3,102,720 models (65.7%) have no assigned task.
  Q1, Q4, and Q6 exclude these models. Q6 returns 278 rows rather than 280 because
  `table-to-text` has only three authors; the other 55 tasks return five each.
- **History covers a selected cohort.** Tracking uses the bulk snapshot's threshold of
  10,000 all-time downloads, not each historical date's population. There are 50,016 tracked
  models and 50,014 observations on the latest date. Missing dates are not replaced or
  interpreted as zero. Q7 requires both exact endpoints.
- **Bulk and historical metrics are separate observations.** MiniLM has 242,677,197 downloads
  and 6,137 likes in bulk metadata, versus 245,656,284 downloads and 6,123 likes in the
  September 23 history. Comparing Q1/Q6/Q10 with Q8 requires accounting for their sources
  and observation dates; the difference is not a calculation error.
- **Declared lineage is incomplete and cyclic.** Cleaning dropped 13,111 unresolved parent
  edges and 2,045 self-loops. Fourteen edges in two-model cycles remain. Q2 and Q9 count
  resolved direct relationships; Q3 guards cycles and bounds traversal depth. These results
  describe reported relationships, not an independently verified ancestry graph.
- **Search is literal and case-sensitive.** Q10 searches the owner as well as the model name.
  For example, `llama` matches the owner `meta-llama`. Percent signs and underscores are
  literal input, not wildcards. Empty input returns no results.

No new calculation errors were found. Independent checks compare full ordered results for
selected cases as well as boundary cases; they do not verify the truth of the source metadata.

## Q5 validation and execution

Fourteen full-data cases matched an independent Python breadth-first traversal of the saved
CSVs. These included complete ordered rankings of all 19,280 cited papers at depths zero,
one, two, three, and six, plus limits and negative depth. Counts and titles matched, including
the cited stubs. Fixture checks also cover shared citing roots, merges, cycles, tied totals,
empty citations, and missing lineage. Baseline indexes were unchanged.

At depth two, 352,013 direct citation links expand to 2,678,355 distinct paper–model pairs.
One model can contribute to several papers, so this is not a count of distinct models overall.
The analyzed plan materializes about 3.31 million paper–model–depth rows before grouping
repeated models across depths. It uses the existing parent foreign-key index to expand each
generation. The top-20 limit applies after reach is computed for every paper.

The default query took about 11 seconds in local validation. This is a validation observation,
not a controlled timing experiment. Materializing and aggregating reach accounts for most
of the analyzed execution; reducing the result limit does not avoid that work. Larger depth
bounds can cost more, so the default stays at two generations.
