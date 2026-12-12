# Quickstart: validating 029

Prerequisites: the test stack with mock providers ([018](../018-quality-testing-and-docs/plan.md)); remove it
afterwards. Behaviour: [contracts/violations.md](contracts/violations.md), [data-model.md](data-model.md).

| Scenario | Set up | Expect |
| -------- | ------ | ------ |
| Report | report an uploaded video | `ready`; policy links come from the search fixture; lessons `proposed` |
| Not uploaded | report a video without `youtube_video_id` | `not_uploaded` |
| Twice | report again while `analyzing` | `analysis_running` |
| Files cleaned up | remove the work folder first | files fetched from Drive; `ready` |
| Failure and retry | judge fixture `refusal`, then default | `failed`, then `ready` after Retry |
| Budget | `violation_cap_usd` below the estimate | `failed` with a budget code; no model call |
| Lesson | approve for one channel | it is in that channel's prompts and not another's |
| All channels | approve with scope `all`, then reject | in every channel's prompts, then gone |
| No embedding provider | deactivate it | report still `ready`, no similar list |
| Access | no session; a viewer account | refused; nothing recorded |

One manual run with the real credentials confirms the web search stays on YouTube's help pages and the billed
cost; the mocks cannot.
