-- Lookup / dimension tables. Schema v1 (after profiling hub-stats @ e7b6edf2).
-- Identifier columns use utf8mb4_0900_bin: exact, case-sensitive, NO PAD comparison. The server
-- default (utf8mb4_0900_ai_ci) would treat 'LoRA' and 'lora' as equal and break UNIQUE keys.

CREATE TABLE author (
  author_id   INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  handle      VARCHAR(64) COLLATE utf8mb4_0900_bin NOT NULL,
  UNIQUE KEY uk_author_handle (handle)
) ENGINE=InnoDB;

-- pipeline_tag (56 values), e.g. text-generation
CREATE TABLE task (
  task_id     SMALLINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  name        VARCHAR(64) COLLATE utf8mb4_0900_bin NOT NULL,
  UNIQUE KEY uk_task_name (name)
) ENGINE=InnoDB;

-- library_name (~2.5k values), e.g. transformers, peft, diffusers
CREATE TABLE library (
  library_id  SMALLINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  name        VARCHAR(64) COLLATE utf8mb4_0900_bin NOT NULL,
  UNIQUE KEY uk_library_name (name)
) ENGINE=InnoDB;

-- From license: tags (~83 values)
CREATE TABLE license (
  license_id  SMALLINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  name        VARCHAR(64) COLLATE utf8mb4_0900_bin NOT NULL,
  UNIQUE KEY uk_license_name (name)
) ENGINE=InnoDB;

-- Free-form tags only; typed prefixes (dataset:, arxiv:, license:, base_model:) are relations.
-- tag_type is a heuristic class (transform/rules.py).
CREATE TABLE tag (
  tag_id      INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  name        VARCHAR(255) COLLATE utf8mb4_0900_bin NOT NULL,
  tag_type    ENUM('compat', 'format', 'training', 'task', 'library', 'language', 'other') NOT NULL,
  UNIQUE KEY uk_tag_name (name)
) ENGINE=InnoDB;
