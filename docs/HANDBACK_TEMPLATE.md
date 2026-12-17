# Stage XX handback
Commit: <sha>   Branch: <name>   CI run: <url>
## Acceptance criteria
| # | Criterion | Status (MET / PARTIAL / NOT MET) | Evidence (test name, output excerpt, screenshot path, number) |
## What I built (≤10 bullets)
## Deviations from the prompt and why
## Known issues / not done
## Test output (make test, last 40 lines)
## Screenshots (paths under handback/img/STAGE-XX/)
## Questions for the PM

---

## How to use this template

- Copy this file to `handback/STAGE-XX.md` for every stage. Replace `XX` with the two-digit stage
  number and fill every placeholder; do not leave angle-bracket placeholders behind.
- **Commit / Branch / CI run** must be real: the commit SHA that contains the work, the branch
  name pushed to the remote, and the GitHub Actions run URL for that commit.
- **Acceptance criteria:** one row per numbered criterion from the prompt, in order. Status is
  exactly `MET`, `PARTIAL` or `NOT MET`. Evidence must be checkable: test name plus an output
  excerpt or number, a file path, or a screenshot path under `handback/img/STAGE-XX/`. Be honest:
  `PARTIAL` or `NOT MET` with an explanation is better than a false `MET`.
- **What I built:** at most ten bullets, outcome-focused.
- **Deviations:** anything that differs from the prompt (technical constraints, Blender bugs,
  deliberate simplifications) and why.
- **Known issues / not done:** bugs, gaps, follow-ups for later stages.
- **Test output:** paste the last 40 lines of `make test` (not just a summary).
- **Screenshots:** list paths under `handback/img/STAGE-XX/`; write `None` and say why if the stage
  is CLI-only.
- **Questions for the PM:** concrete decisions needed from the product manager, or `None`.
