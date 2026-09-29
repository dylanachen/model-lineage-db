"""modellineage - a relational database of open models and how they derive from one another.

Sub-packages follow the project phases:

    common       shared configuration, database, SQL-file, and data-source helpers
    profiling    phase 0 - profile the raw snapshot before designing the schema
    acquisition  phase 1 - download the pinned bulk snapshot; collect daily API snapshots
    transform    phase 2 - turn raw Parquet into one CSV per MySQL table
    database     phase 3 - create the schema and bulk-load the CSVs
    experiments  phase 5 - run physical-design / query-plan experiments
    nosql        phase 6 - optional document-store comparison
    app          phase 7 - Streamlit user interface
"""

__version__ = "0.1.0"
