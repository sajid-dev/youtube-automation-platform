# Quickstart: validating 028

Prerequisites: the test stack with mock providers ([018](../018-quality-testing-and-docs/plan.md)); remove it
afterwards. Behaviour is defined in [contracts/compliance.md](contracts/compliance.md) and
[data-model.md](data-model.md).

| Scenario | Set up | Expect |
| -------- | ------ | ------ |
| Clean video | default fixtures | a `pass` row, then `ready_for_review`; the review page shows it |
| Fix, then pass | `mock_llm['compliance/youtube'] = 'fail'` for the first check only | send-back, redo, second row `pass`; a frame fix adds no voiceover or thumbnail cost |
| Never passes | `fail` throughout | `compliance_fix_limit` rounds, then `failed` / `compliance_failed`; no review request; Retry gets new rounds without "no attempts left" |
| Blocked link | a research source on a blocked domain | a `link` finding; the description no longer has the URL |
| Changed file | change a stored metadata or thumbnail hash after the pass | approve → `compliance_missing`; upload refused |
| Frames | a short sample video to `/contact-sheets` | sheets exist, at most 160 frames |
| Cap | `compliance_cap_usd` below the estimate | no model call, the video does not pass |
| Migration | a `ready_for_review` and an `approved` video before migrating | both `producing` at `compliance`, approval void; a video failed at `upload` retries through `compliance` |

One manual run with the real Anthropic credential on a harmless video confirms image input and the billed cost;
the mocks cannot.
