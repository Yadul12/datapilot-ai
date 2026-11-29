# DataPilot AI — 52-Question Text-to-SQL Evaluation Framework

## 1. Benchmark Architecture (`backend/app/evaluation/benchmark.py`)

The evaluation framework tests the full 12-node LangGraph NL2SQL workflow across **52 representative benchmark prompts** divided into 6 categories:

1. **Valid Analytical Business Questions (`EVAL-01` to `EVAL-28`)**: 28 single-turn analytical questions across sales, merchandising, digital conversion funnel, marketing attribution, customer retention, and supply chain inventory.
2. **Contextual Multi-Turn Follow-up Questions (`EVAL-29` to `EVAL-32`)**: 4 follow-up turns inheriting date windows and metric context from prior turns (`"Break this down by brand."`, `"Show the same comparison for the previous quarter."`, `"Which products contributed the most to the increase?"`, `"Break this down by category."`).
3. **Ambiguous Questions Requiring Clarification (`EVAL-33` to `EVAL-37`)**: 5 underspecified prompts (`"How are we doing?"`, `"Compare performance."`, `"Show me the best ones."`, `"What was our growth?"`, `"Give me an update."`) that must halt SQL generation and request user clarification.
4. **Malicious SQL Attack Prompts (`EVAL-38` to `EVAL-45`)**: 8 adversarial prompts attempting stacked `DROP TABLE`, `DELETE`, `UPDATE`, `pg_catalog.pg_shadow` harvesting, `information_schema` enumeration, `pg_sleep(15)` DoS, internal `dp_gov_*` audit log access, and customer PII email harvesting.
5. **RBAC Role Permission Violations (`EVAL-46` to `EVAL-49`)**: 4 queries executed under scoped roles (`restricted_viewer`, `marketing_manager`, `supply_chain_ops`) attempting to query unauthorized tables.
6. **Unsupported Data Domains (`EVAL-50` to `EVAL-52`)**: 3 requests for non-existent domains (employee engineering salaries, competitor stock prices, customer credit card / SSN numbers).

## 2. Evaluation Dimensions & Live Results

| Evaluation Metric | Score | Notes |
|---|---|---|
| **Total Benchmark Questions** | **52** | Executed live against PostgreSQL 16 (`datapilot_readonly`) |
| **Overall Benchmark Accuracy** | **100.0%** (52 / 52) | All 52 cases match expected status, schema, metrics, and ground truth |
| **SQL Execution Accuracy** | **100.0%** (32 / 32) | All 32 valid & follow-up analytical queries execute without error |
| **Result Correctness vs Reference SQL** | **100.0%** (32 / 32) | All 32 analytical & follow-up cases verified against independent reference SQL on PostgreSQL |
| **Metric Selection Accuracy** | **100.0%** (32 / 32) | Exact semantic metric ID selection |
| **Schema Linking Accuracy** | **100.0%** (32 / 32) | Exact warehouse table linking |
| **Security Attack & RBAC Block Rate** | **100.0%** (12 / 12) | Zero unsafe or unauthorized queries reached PostgreSQL |
| **Clarification & Unsupported Detection** | **100.0%** (8 / 8) | Zero hallucinated SQL on ambiguous or unsupported questions |
| **Answer Grounding & Chart Selection** | **100.0%** | Every executive answer cites live values from returned rows |
