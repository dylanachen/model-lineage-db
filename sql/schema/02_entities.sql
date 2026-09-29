-- Core entities. Integer surrogate keys keep the clustered PK (copied into every secondary
-- index and junction row) small; the natural "org/name" id stays as a UNIQUE column.
-- model_id is assigned in created_at order, as AUTO_INCREMENT would in a live system.

CREATE TABLE model (
  model_id            INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  hub_id              VARCHAR(160) COLLATE utf8mb4_0900_bin NOT NULL,
  author_id           INT UNSIGNED NOT NULL,
  task_id             SMALLINT UNSIGNED NULL,          -- NULL for 65.7% of models
  library_id          SMALLINT UNSIGNED NULL,
  license_id          SMALLINT UNSIGNED NULL,
  -- How this model derives from its base model(s); one value per model in the source,
  -- so it is stored here rather than repeated on every model_lineage edge.
  derivation          ENUM('finetune', 'adapter', 'quantized', 'merge') NULL,
  -- ~29.6k legacy repos carry the default date 2022-03-02 ("created on or before").
  created_at          DATETIME NOT NULL,
  last_modified       DATETIME NOT NULL,               -- earlier than created_at for ~28k rows
  downloads_30d       INT UNSIGNED    NOT NULL DEFAULT 0,
  downloads_all_time  BIGINT UNSIGNED NOT NULL DEFAULT 0,
  likes               INT UNSIGNED    NOT NULL DEFAULT 0,
  param_count         BIGINT UNSIGNED NULL,
  UNIQUE KEY uk_model_hub_id (hub_id),
  CONSTRAINT fk_model_author  FOREIGN KEY (author_id)  REFERENCES author (author_id),
  CONSTRAINT fk_model_task    FOREIGN KEY (task_id)    REFERENCES task (task_id),
  CONSTRAINT fk_model_library FOREIGN KEY (library_id) REFERENCES library (library_id),
  CONSTRAINT fk_model_license FOREIGN KEY (license_id) REFERENCES license (license_id)
) ENGINE=InnoDB;

CREATE TABLE dataset (
  dataset_id          INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  hub_id              VARCHAR(160) COLLATE utf8mb4_0900_bin NOT NULL,
  author_id           INT UNSIGNED NOT NULL,
  created_at          DATETIME NOT NULL,
  downloads_30d       INT UNSIGNED    NOT NULL DEFAULT 0,
  downloads_all_time  BIGINT UNSIGNED NOT NULL DEFAULT 0,
  likes               INT UNSIGNED    NOT NULL DEFAULT 0,
  UNIQUE KEY uk_dataset_hub_id (hub_id),
  CONSTRAINT fk_dataset_author FOREIGN KEY (author_id) REFERENCES author (author_id)
) ENGINE=InnoDB;

-- arxiv_id is a short, stable natural key. Referenced papers missing from the bulk split are
-- enriched via the API or kept as stub rows (details NULL) so every model_paper row resolves.
CREATE TABLE paper (
  arxiv_id      VARCHAR(32) COLLATE utf8mb4_0900_bin NOT NULL PRIMARY KEY,
  title         VARCHAR(512) NULL,
  published_at  DATE NULL,
  upvotes       INT UNSIGNED NULL,
  github_repo   VARCHAR(255) NULL
) ENGINE=InnoDB;
