-- Drops every project table (children first). Run only via `lineage-schema --reset --yes`.
SET FOREIGN_KEY_CHECKS = 0;
DROP TABLE IF EXISTS model_snapshot, model_paper, model_lineage, model_dataset, model_tag;
DROP TABLE IF EXISTS paper, dataset, model;
DROP TABLE IF EXISTS tag, license, library, task, author;
SET FOREIGN_KEY_CHECKS = 1;
