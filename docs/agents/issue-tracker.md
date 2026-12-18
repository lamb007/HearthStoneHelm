# GitHub Issues

Track issues and specs in `lamb007/HearthStoneHelm`. Verify the target with `gh repo view --json nameWithOwner` before the first write each session. Pass `-R lamb007/HearthStoneHelm` to issue commands to avoid writing upstream.

- Publish with `gh issue create`. Fetch with `gh issue view <n> --comments` and list with `gh issue list`.
- Update labels with `gh issue edit`. Explain resolutions with `gh issue comment` before `gh issue close`.
- Use GitHub sub-issues and blocking dependencies. If unavailable, put `Part of #<parent>` and `Blocked by: #<n>` at the top of the child body. All blockers must be closed before work starts.

**PRs as a request surface: no.**

## Wayfinding

Use one `wayfinder:map` issue for notes, decisions, and open questions. Label children `wayfinder:<type>` using research, prototype, grilling, or task. If sub-issues are unavailable, list children in a map checklist.

In map order, claim the first open, unassigned, unblocked child with `gh issue edit <n> --add-assignee @me`. Comment with the answer, close the child, and add a summary and link under `## Decisions so far` on the map.
