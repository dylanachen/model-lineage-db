# Query Findings

These results were checked against the saved database on November 18, 2026. Parameters
are the defaults in [sql/queries/](../sql/queries/). They describe the snapshot, not live
Hub statistics. The [verification records](evidence/README.md) contain the saved checks.

| Query | Result | Meaning |
|---|---|---|
| Q1: models for text-generation, created since January 2025 | Qwen3-0.6B leads with 29,308,906 rolling 30-day downloads. | Popularity within the selected task and creation period. |
| Q2: direct derivatives | FLUX.1-dev has 43,410 children, including 42,696 adapters. | Immediate reuse; adapter collections can dominate. |
| Q3: Llama-3.1-8B-Instruct, six generations | 14,718 models including the root, with 7,126 direct children. | Each model appears once at its shortest depth within the bound. |
| Q4: datasets for text-generation | structured_data_with_cot_dataset_512_v2 has 2,597 linked models; fineweb-2-trimming has 1,665. | Declared dataset links, not verified training usage or volume. |
| Q5: paper reach, two generations | AssistanceZero has 98,580 direct citations and no additional descendants. Qwen Technical Report reaches 71,440 models: 305 direct and 71,135 downstream. | Distinct model reach through citations and lineage, not verified scholarly influence. |
| Q6: authors within each task | Qwen leads text-generation with 150,835,802 downloads across 307 models. | Sum of model downloads per publishing account, not unique users. |
| Q7: August 26 to September 23, 2026 | Qwen3-VL-8B-Instruct rises from 7,618,848 to 18,555,061 downloads, a change of 10,936,213. | Change between rolling 30-day counts, not downloads accumulated during the interval. |
| Q8: September 23, 2026 | all-MiniLM-L6-v2 leads with 245,656,284 downloads. | Historical rolling 30-day downloads within the tracked cohort. |
| Q9: quantizer coverage | mradermacher covers 38,321 distinct direct parents with 58,503 quantized models. | Several variants of the same parent count once toward coverage. |
| Q10: literal Llama-3.1 search | 17,965 matches; Llama-3.1-8B-Instruct leads with 6,079,804 downloads. | Case-sensitive identifier search, including the owner name; matching names do not establish lineage. |
| Q11: offset 100,000 | The returned models have two likes. | Many models tie, so downloads and model ID complete the ordering. |

## Findings That Need Care

- **Dataset counts can reflect one publisher.** Of the 1,665 text-generation models linked
  to `lbourdois/fineweb-2-trimming`, 1,664 belong to `alphaedge-ai`. The count is correct,
  but broad adoption cannot be inferred from it.
- **Repeated collections affect paper rankings.** AssistanceZero's citing models span
  9,530 authors, all lack a task, and 91,519 contain `blockassist-bc-` in their identifier.
  Qwen Technical Report gains most of its reach through descendants. Neither pattern
  establishes independent paper adoption by every model. Twenty-two cited papers are
  stubs with missing titles; their IDs and links remain eligible.
- **Task filters omit many models.** 2,038,532 models (65.7%) have no task. Q1, Q4, and Q6
  exclude them. Q6 returns 278 rows rather than 280 because `table-to-text` has three authors.
- **History is a selected cohort.** The bulk download threshold selects 50,016 models;
  the latest date has 50,014 observations. Q7 requires both exact endpoints. Missing rows
  are not zeros. Bulk and weekly metrics are separate observations: MiniLM has 242,677,197
  bulk downloads versus 245,656,284 in the September 23 history.
- **Links are reported metadata.** Cleaning removed unresolved parents and self-loops,
  but other cycles remain. Traversals use depth bounds and deduplication. Search matches,
  dataset links, and lineage do not independently verify a model's ancestry or training.

## Q5 Validation and Cost

Fourteen full-data cases matched an independent Python breadth-first traversal of the saved
CSVs, including complete rankings of all 19,280 cited papers at depths zero, one, two,
three, and six. No calculation errors were found in the checked answers.

At the default depth of two, 352,013 citation links expand to 2,678,355 distinct paper–model
pairs. A model can contribute to several papers. The query computes reach for all papers
before applying the result limit; reducing that limit does not avoid the traversal.
The default took about 11 seconds in local validation, which was not a controlled benchmark.
