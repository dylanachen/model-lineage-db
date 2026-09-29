-- Lookup / dimension tables. Small; referenced by the entity tables.
-- Schema v0 (pre-profiling): types and ENUM values are confirmed against profile_report.md.

CREATE TABLE author (
  author_id   INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  handle      VARCHAR(64) NOT NULL,
  UNIQUE KEY uk_author_handle (handle)
) ENGINE=InnoDB;

-- pipeline_tag, e.g. text-generation
CREATE TABLE task (
  task_id     SMALLINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  name        VARCHAR(64) NOT NULL,
  UNIQUE KEY uk_task_name (name)
) ENGINE=InnoDB;

-- library_name, e.g. transformers, gguf, peft
CREATE TABLE library (
  library_id  SMALLINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  name        VARCHAR(64) NOT NULL,
  UNIQUE KEY uk_library_name (name)
) ENGINE=InnoDB;

CREATE TABLE license (
  license_id  SMALLINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  name        VARCHAR(64) NOT NULL,
  UNIQUE KEY uk_license_name (name)
) ENGINE=InnoDB;

-- Free-form tags only; typed prefixes (dataset:, arxiv:, license:, base_model:) become relations.
CREATE TABLE tag (
  tag_id      INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  name        VARCHAR(128) NOT NULL,
  tag_type    VARCHAR(32)  NOT NULL DEFAULT 'other',
  UNIQUE KEY uk_tag_name (name)
) ENGINE=InnoDB;
