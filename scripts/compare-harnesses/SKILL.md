---
name: compare-harnesses
description: Compare how installed Greenware clients and two reference clients receive the same tools, model and picture.
---

# Compare clients in a private Greenware checkout

1. Read the [client guide](../../docs/harnesses.md). Use the checkout's locked
   `compare` group. Keep existing user profiles untouched. Work locally with the
   fixed model. A real provider requires separate permission from the owner.
2. Reproduce missing tool reports first with
   `python scripts/compare_harnesses.py --probe --out out/client-discovery`.
   Choose an unused folder. State which clients were available.
3. For missing pictures or inconsistent geometry take the exclusive drawing lock
   with `python scripts/one_at_a_time.py python scripts/compare_harnesses.py --out out/client-builds`.
   Use `--clients` for a focused rerun. Keep the first report.
4. Compare the same bench across clients. Inspect the actual sheets, the three
   returned operations, tool lists, generation, image and GLB hashes. Identify
   the first step that differs. Do not count a probe as an image check.
5. Return the table and paths to the local reports. Say which observation point
   each comparison used, which clients remain unverified and which changes would
   fix the failure. Do not infer model quality from deterministic tool calls.
