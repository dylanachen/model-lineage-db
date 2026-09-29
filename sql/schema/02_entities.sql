-- Core entities. Integer surrogate keys keep the clustered PK (copied into every secondary
-- index and junction row) small; the natural "org/name" id stays as a UNIQUE column.

CREATE TABLE model (
  model_id            INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  hub_id              VARCHAR(128) NOT NULL,
  author_id           INT UNSIGNED NOT NULL,
  task_id             SMALLINT UNSIGNED NULL,
  library_id          SMALLINT UNSIGNED NULL,
  license_id          SMALLINT UNSIGNED NULL,
  gated               ENUM('none', 'auto', 'manual') NOT NULL DEFAULT 'none',
  created_at          DATETIME NOT NULL,
  last_modified       DATETIME NOT NULL,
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
  hub_id              VARCHAR(128) NOT NULL,
  author_id           INT UNSIGNED NOT NULL,
  created_at          DATETIME NOT NULL,
  downloads_30d       INT UNSIGNED    NOT NULL DEFAULT 0,
  downloads_all_time  BIGINT UNSIGNED NOT NULL DEFAULT 0,
  likes               INT UNSIGNED    NOT NULL DEFAULT 0,
  UNIQUE KEY uk_dataset_hub_id (hub_id),
  CONSTRAINT fk_dataset_author FOREIGN KEY (author_id) REFERENCES author (author_id)
) ENGINE=InnoDB;

-- arxiv_id is a short, stable natural key; details are NULL until enriched via /api/papers.
CREATE TABLE paper (
  arxiv_id      VARCHAR(32)  NOT NULL PRIMARY KEY,
  title         VARCHAR(512) NULL,
  published_at  DATE NULL,
  upvotes       INT UNSIGNED NULL,
  github_repo   VARCHAR(255) NULL
) ENGINE=InnoDB;
