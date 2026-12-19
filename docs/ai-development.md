# Developing YARATS with AI

YARATS was built with AI coding agents, and it is meant to be maintained by them. The
original author leaves in mid-2027. After that there may be one maintainer at a time, or
none for a while, and that person may not be a developer. The repository is set up so
that an agent can do most of the work safely and a person only has to decide what they
want and check the result.

## What the agent gets

- **[AGENTS.md](../AGENTS.md)** (read by Claude Code through `CLAUDE.md`, and by Codex and
  others directly): the rules and where to read next. Tests green before done, never
  weaken a test, work on branches, schema migrations, security and privacy.
- **[docs/agents/](agents/)**: a map of the code with its invariants and known traps
  (`codebase.md`), the house style (`conventions.md`), and step-by-step workflows for
  features (`feature-workflow.md`), updates (`maintenance.md`) and the server
  (`operations.md`).
- **Ways to check its own work**: the [test suite](../tests/README.md), the demo site
  (`python -m demo.make_demo`) and `tools/screenshot.mjs` for screenshots to show you.

These files are written for agents: dense and terse. Keep them true when the code changes.

## Setting up (once)

1. A computer with Python 3.10+, TeX Live or MacTeX, Node.js, Docker, Google Chrome and
   git. Clone the repository.
2. `pip install -e ".[dev]"` and `cd tests/js && npm install`, or ask the agent to.
3. Start a terminal coding agent in the repository's folder. It finds `AGENTS.md` itself.

## Changing a feature

Ask the agent to follow the workflow:

> Follow docs/agents/feature-workflow.md. I want TAs to be able to add a comment to a
> flagged sheet, visible to the course admin. Ask me what you need to decide.

1. **It reads up and asks.** It asks only what you must decide (wording, defaults, who may
   do it), with a recommendation.
2. **It works on a branch, test first**, then runs every test and the linter.
3. **It shows you** screenshots of the pages on a demo site. Look at them as a TA would and
   ask for changes until it's right.
4. **You say commit.** It never commits, merges or pushes until you do.
5. **Deploy** when no class is running: `deploy/update.sh` on the server, or ask the agent
   (it follows `docs/agents/operations.md` and asks before stopping the site).

One change at a time. If the agent reports a failed or skipped test, don't merge until
you understand why.

## Keeping it up to date

Before each semester, and when you hear of a security problem, give the agent this:

> Follow "The update" in docs/agents/maintenance.md. Don't change what the site does.
> Report what you updated and the test results, and wait for me before committing.

It updates the Python packages and the Docker image, checks for known vulnerabilities,
runs every test locally and in the production image, and reports. If all is green, tell
it to commit and merge, then update the server. Once a year, also ask for "Yearly" in the
same file (newer Python and Debian, the restore drill, checking these documents).

## Without an agent

It is ordinary development. Start with [agents/codebase.md](agents/codebase.md); the test
suite is the safety net either way.
