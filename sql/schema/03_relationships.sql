-- Many-to-many relationships and history.
-- NOTE: InnoDB creates an index for any FK column not already covered by a leftmost index
-- prefix. E.g. fk_ml_parent gets an index on (parent_model_id), which - because secondary
-- indexes carry the primary key - behaves like (parent_model_id, child_model_id).
-- Experiments that need a "no index" baseline must account for this (see docs/design.md).

CREATE TABLE model_tag (
  model_id  INT UNSIGNED NOT NULL,
  tag_id    INT UNSIGNED NOT NULL,
  PRIMARY KEY (model_id, tag_id),
  CONSTRAINT fk_mt_model FOREIGN KEY (model_id) REFERENCES model (model_id),
  CONSTRAINT fk_mt_tag   FOREIGN KEY (tag_id)   REFERENCES tag (tag_id)
) ENGINE=InnoDB;

-- From dataset: tags that resolve to a known dataset.
CREATE TABLE model_dataset (
  model_id    INT UNSIGNED NOT NULL,
  dataset_id  INT UNSIGNED NOT NULL,
  PRIMARY KEY (model_id, dataset_id),
  CONSTRAINT fk_md_model   FOREIGN KEY (model_id)   REFERENCES model (model_id),
  CONSTRAINT fk_md_dataset FOREIGN KEY (dataset_id) REFERENCES dataset (dataset_id)
) ENGINE=InnoDB;

-- From the baseModels field; self-referential many-to-many.
CREATE TABLE model_lineage (
  child_model_id   INT UNSIGNED NOT NULL,
  parent_model_id  INT UNSIGNED NOT NULL,
  relation         ENUM('finetune', 'adapter', 'quantized', 'merge') NOT NULL,
  PRIMARY KEY (child_model_id, parent_model_id),
  CONSTRAINT fk_ml_child  FOREIGN KEY (child_model_id)  REFERENCES model (model_id),
  CONSTRAINT fk_ml_parent FOREIGN KEY (parent_model_id) REFERENCES model (model_id),
  CONSTRAINT ck_ml_not_self CHECK (child_model_id <> parent_model_id)
) ENGINE=InnoDB;

-- From arxiv: tags (template citations removed during transform).
CREATE TABLE model_paper (
  model_id  INT UNSIGNED NOT NULL,
  arxiv_id  VARCHAR(32)  NOT NULL,
  PRIMARY KEY (model_id, arxiv_id),
  CONSTRAINT fk_mp_model FOREIGN KEY (model_id) REFERENCES model (model_id),
  CONSTRAINT fk_mp_paper FOREIGN KEY (arxiv_id) REFERENCES paper (arxiv_id)
) ENGINE=InnoDB;

-- Weekly history plus daily API snapshots, limited to models above a download threshold.
CREATE TABLE model_snapshot (
  model_id       INT UNSIGNED NOT NULL,
  snapshot_date  DATE NOT NULL,
  downloads_30d  INT UNSIGNED NOT NULL,
  likes          INT UNSIGNED NOT NULL,
  PRIMARY KEY (model_id, snapshot_date),
  CONSTRAINT fk_ms_model FOREIGN KEY (model_id) REFERENCES model (model_id)
) ENGINE=InnoDB;
