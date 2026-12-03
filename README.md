# ScopeCover

One proof unit cannot silently satisfy several independent acceptance criteria. ScopeCover locks supplied technical criteria and artifacts, independently checks their complete coverage matrix through GenLayer consensus, and deterministically finds a one-to-one assignment.

## Quick verification

- [Live contract](https://explorer-studio-dev.genlayer.com/address/0xc08A88F72D6cFD624896665CEce171f6d1509211) on Studio Devnet, chain 61997.
- [Finalized assessment](https://explorer-studio-dev.genlayer.com/tx/0x330c21ae67d2762881b09ca1187a161fb067aadbe58925e920f119fc6e1b42aa); [finalized one-time acceptance](https://explorer-studio-dev.genlayer.com/tx/0x07cf267227bc5c58fa39db4e26bf3f308679f6d6e8352adac67458b62b67f830).
- [Complete basic demo records](evidence/basic-demo.json) and [source verification](evidence/source-verification.json).
- Run `python test_contract.py`: 26 standard-library tests with controlled model/runtime outputs. These are distinct from the recorded native demo.

## Contract flow

Call `open_case(purpose, requirements_json, candidates_json)`, read `get_case(id).case_hash`, then call `assess(id, exact_case_hash)` from the owner. Inspect the complete stored receipt. A COVERED result can be consumed with `accept_plan(id, exact_receipt_hash, plan_json)`; read `get_accepted_plan(id)`. Exact hashes bind the case and receipt, and consumption is permitted once. Inputs stay immutable.

Unclear evidence, incomplete coverage or unresolved compatibility fails closed. Complete prompts are checked against the byte budget without slicing. At most three accepted unresolved receipts are stored; network disagreement does not consume a stored attempt. Full receipt equality can leave an assessment without consensus.

## Reproduce the basic demo

Deploy `ScopeCover.py` without constructor arguments and zero value. Use these synthetic locked inputs with your own owner/case ID:

```json
{
  "purpose": "Review two supplied CI reports for technical acceptance",
  "requirements": [
    "The supplied build report states npm run build exited with code zero.",
    "The supplied test report states all 12 tests passed with no failures."
  ],
  "candidates": [
    {
      "name": "Build report",
      "text": "Complete standalone CI build report, run BUILD-A, with its own independently produced output. npm run build finished. Exit code 0. No tests were executed or reported in this artifact. This build-only report is explicitly not a test report and does not state that any tests passed. It uses no output from the separate test run."
    },
    {
      "name": "Test report",
      "text": "Complete standalone CI test report, run TEST-B, with its own independently produced output. All 12 tests passed, 0 failed. npm run build was not invoked in this test run; this test-only report explicitly contains no build result. It uses no output from the separate build run."
    }
  ]
}
```

JSON lists are passed as string parameters. Assess using the new case hash. The recorded certified plan is `[0,1]`; submit it with the returned receipt hash.

## Scope and reproducibility

Version 1.0.0; source SHA-256 `fa0a84bd960c81186b6352a628e701d1a3f3437905bb6466ae319fe408529fca`. The complete deployed source was compared to this tracked file. Runtime pin: v0.4.0. Supplied artifacts are not authenticated CI events. The basic positive flow succeeded; a later unknown-evidence call had an undetermined consensus outcome, recorded separately in the evidence. No token transfers occur. These synthetic records do not establish a general model-accuracy or injection-resistance benchmark.
