# 0005. The build is incremental by content hash and stamps what it was made from

**Status:** Accepted
**Date:** 2026-11-05

## Context
A full build takes minutes (boards fit models, a browser checks every tab). Rebuilding everything after every small
change is slow; rebuilding by timestamp is wrong after a `git checkout`. A published page that cannot say which data
and code produced it cannot be trusted a week later.

## Decision
Each build target depends on the hash of its input files and of the source modules it imports, found by walking the
import graph (`build.module_closure`). Only out-of-date targets rebuild. The build writes `build/manifest.json`
(commit, dirty flag, data week, a hash for every input file and the config) and a one-line version of it in the page
footer. `kbp release` refuses to publish unless the tree is committed.

## Consequences
- A change to one analytics module rebuilds only the cards that import it.
- The page is reproducible from a commit and its inputs: the footer and manifest say which.
- A board also depends on every module its function in `kbp.boards` uses, helpers included, read from that code
  (`build.board_modules`, added 2026-12-27: seven boards ran code they did not watch). `kbp.boards` itself counts as one file,
  or a change to any module would rebuild every board. A test builds every card and fails when one runs kbp code it does
  not watch.
- The closure is computed from static imports, so a dynamic import would hide a dependency; the import-graph tests
  and the no-lazy-cycle rule keep that from happening.
