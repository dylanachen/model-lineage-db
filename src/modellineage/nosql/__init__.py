"""Phase 6 (optional) - document-store comparison.

Two candidate designs, to be chosen after profiling (see docs/design.md, "Depth component"):

* MongoDB: model documents embedding tags, base-model references, and card metadata; lineage
  queries with $graphLookup compared against the recursive CTE in MySQL.
* MySQL JSON: card metadata in a JSON column with an indexed generated column, compared against
  the normalized tables.

Start MongoDB with `make nosql-up` and install the extra with `pip install -e ".[nosql]"`.
"""
