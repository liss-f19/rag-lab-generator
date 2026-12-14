# Stage 4 Document: Subsystem Integration & Alpha Release

**Engineering / Master's Degree Project – Faculty of MIS, WUT**

---

## 1. Scope of Integration and Alpha Release Status

The Alpha release integrates all application subsystems into a coherent multi-container environment:

* **Web Client (React SPA):** Integrated with the backend API; covers materials, retrieval search, assignment generation, and the evidence view, and tracks background jobs by polling their status.
* **Backend API (FastAPI):** Connected to PostgreSQL and the Redis job queue; supports JWT authentication and role-based authorization.
* **Worker (RQ):** Processes jobs asynchronously: document ingestion and Chroma indexing, retrieval, and assignment generation with validation of every citation.
* **Model Layer (Ollama):** Runs the embedding model (`bge-m3`) and the generation model (`qwen2.5:7b`) locally.
* **CI Pipeline (GitHub Actions):** Runs code checks, unit and integration tests, the web client and Docker image builds, and an end-to-end trace of the full stack on every Pull Request.

The Hybrid RAG, LightRAG, and GraphRAG architectures are not part of the Alpha release; it uses the baseline vector retrieval.

---

## 2. Integration Test Report in CI

The integration test suite verifies component collaboration with a real PostgreSQL database and Redis broker running in test containers, the RQ worker, and the Chroma index; the models are replaced by deterministic stand-ins. The run below used the same container images and command as the CI job (header shortened):

```
============================= test session starts ==============================
platform darwin -- Python 3.12.13, pytest-9.1.1, pluggy-1.6.0
plugins: cov-7.1.0, anyio-4.16.0
collected 171 items / 149 deselected / 22 selected

tests/integration/test_api_auth_flow.py ........                         [ 36%]
tests/integration/test_assignment_generation.py ....                     [ 54%]
tests/integration/test_jobs_and_reindexing.py .....                      [ 77%]
tests/integration/test_postgres_pipeline.py ..                           [ 86%]
tests/integration/test_retrieval_policy.py ...                           [100%]

===================== 22 passed, 149 deselected in 15.48s ======================
```

| Test file | Tests | What it verifies |
|---|---|---|
| `test_postgres_pipeline.py` | 2 | Migrations match the data model; upload, indexing, and retrieval work end to end, and data survives a restart. |
| `test_api_auth_flow.py` | 8 | Password login, token checks, and role-based access to endpoints and jobs. |
| `test_assignment_generation.py` | 4 | Generation, storage, and export of assignments; private practice assignments for students; refusal without primary evidence. |
| `test_retrieval_policy.py` | 3 | Mandatory evidence comes only from primary materials; metadata filters and course scope apply to retrieval. |
| `test_jobs_and_reindexing.py` | 5 | Job states and logs, duplicate job delivery, re-indexing, embedding model changes, and an unavailable Redis queue. |

---

## 3. Alpha Release Demonstration Protocol before Supervisor

* **Demonstration Date:** December 15, 2026
* **Preparation (before the meeting):** With the stack running, the Ollama models `bge-m3` and `qwen2.5:7b` (about 6 GB together) are pulled with `make models`. The whole `dataset/` is uploaded to the course `operating-systems` with `scripts/e2e_trace.py --token <instructor token> --skip-generation`, using the token printed by `make user`, because indexing it on a laptop CPU takes about 7 minutes.
* **Demo Scenario:**
  1. Start the stack with `make up-ollama`. Run `make health` to show that all services are healthy and that the API reports the database and the queue as `ok`, with the names of both models.
  2. Create the accounts with `make user EMAIL=<instructor e-mail>` and `make user EMAIL=<student e-mail> ROLE=student`; each command asks for the password. Then sign in to the web client at `http://localhost:8000` as the instructor.
  3. **Materials:** show the indexed `operating-systems` course. Upload one file to a new course, `demo-supplementary`, as *supplementary* material, and show the ingestion job finish with the document marked `indexed`.
  4. **Generate:** request an assignment on *Inter-process communication with FIFO pipes*, with one learning outcome, intermediate difficulty, and 120 minutes. Generation takes about 4 minutes on a CPU, so step 5 is shown while the job runs.
  5. **Search:** run the query *How do I create a FIFO with mkfifo?* and show the ranked evidence with the source file, knowledge base, and section path of each fragment.
  6. **Assignment:** open the finished assignment. Show the citation chips, the evidence fragment behind a citation, any validation warnings, and the Markdown export.
  7. **Refusal without primary evidence:** request an assignment for `demo-supplementary`. Show that it is marked *incomplete* with the issue `NO_PRIMARY_EVIDENCE` and cannot be exported.
  8. **Student role:** sign in as the student and generate an assignment. Show that it is a private *practice* assignment and that the student's history lists only their own assignments.
  9. **Persistence and logs:** run `make data` to show the number of courses, documents, fragments, and assignments in PostgreSQL. Restart the stack with `make restart`, which waits until the API is healthy again, and run `make data` again to show the same numbers. Finally, `make errors` scans the `api` and `worker` logs and confirms they contain no errors.
  10. **CI:** show the latest GitHub Actions run with all four jobs passing: build, web client, integration, and end-to-end trace.
* **Supervisor Feedback & Notes:**
  * *To be completed after the demonstration.*

---

## 4. Feature Freeze Protocol

In accordance with the schedule, effective **January 12, 2027**, **Feature Freeze** enters into effect in the repository:

1. Complete freeze on introducing new features and modifying the architecture. The comparative retrieval architectures (Hybrid RAG, LightRAG, and GraphRAG) must be merged before this date; an architecture that is not merged by then is left out of the comparative evaluation.
2. Development work strictly limited to critical bug fixes and optimization. Every change still goes through a Pull Request with all four CI jobs passing.
3. The experiment configuration is frozen so that the results in the thesis can be reproduced: the prompt version (`assignment-v2`), the output schema (`assignment-draft-v1`), the models (`bge-m3` and `qwen2.5:7b`), and the chunking, retrieval, and generation settings in `.env.template`. The freeze commit is marked with a Git tag. If a bug fix changes any of these, it is recorded and the affected experiments are run again.
4. Work after the freeze focuses on:
   * Running the comparative evaluation on the held-out benchmark for Chapter 4 of the thesis: test results and claim validation (Section 4.4), and comparative results, operational costs, and the decision rule (Section 4.5). As the proposal requires, the benchmark is not used for tuning prompts, configuration, or architectures.
   * Writing and editing the thesis text in LaTeX (`diploma paper/thesis.tex`).
   * Preparing the 1-page installation guide for the laboratory, based on the README and the `make` commands (`make up-ollama`, `make models`, `make user`).

---

**Supervisor Signature (Alpha Version Approval):** ............................................ **Date:** December 15, 2026
