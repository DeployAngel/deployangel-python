# Changelog

## 0.1.32 (2026-12-29)

- Security advisories: the agent lists the installed packages, with their
  versions, in its application metadata, and watches the functions
  DeployAngel names for advisories that affect them. On Python 3.12 and later
  it counts calls with `sys.monitoring`; on 3.10 and 3.11 it wraps the
  function on its module or class. It watches a function only when the
  package is installed at an affected version and its module is imported, and
  each payload counts its calls, split into requests and jobs. DeployAngel
  shows which advisories' code runs in production on the app's Advisories tab
  and in the weekly report. Turn both off with `DEPLOYANGEL_ADVISORIES=false`
  (servers from 2026-12-29).

## 0.1.31 (2026-11-14)

- `deployangel context` says what each clearance outlook means once, after the
  routes and jobs, rather than under every one, and names the new `scheduled`
  outlook: a declared job whose next run is handed to watching after a
  release clears, so there's nothing to exercise (servers from 2026-11-14).

## 0.1.30 (2026-11-14)

- `deployangel context <files>` and the MCP server's `get_production_context`
  say what production does with code before you change it: the routes and
  tasks the files serve, how often production ran them in the last week and
  how many failed, whether a release's clearance would cover a change to them
  at this time of day, their schedules and critical flows, and failed
  releases and late regressions on them in the last 90 days. Files it can't
  map are listed as unmapped, never as unused. The MCP server's instructions,
  and the block `deployangel install agents` writes, tell coding agents to
  call it before changing code that serves requests or runs as a job
  (servers from 2026-11-14).

## 0.1.29 (2026-11-05)

- The MCP server's instructions, and the block `deployangel install agents`
  writes, say a failing `p95_latency` finding with an `accept_url` may be an
  intended slowdown, such as a page that now does more work: as with a volume
  or checkpoint drop, a coding agent hands the link to a person with its
  evidence, never accepts it (servers from 2026-11-05).

## 0.1.28 (2026-11-05)

- `deployangel verify` marks a late regression that someone dismissed as a
  false alarm, with who and why (servers from 2026-11-05), and the MCP
  server's `list_late_regressions` says that one with `dismissed` set needs
  no action. Only a person can dismiss one, on the release page. Matches the Ruby gem.

## 0.1.27 (2026-11-05)

- The agent keeps an hour of unsent minutes (60 payloads, up from 10) when
  DeployAngel can't be reached, so an outage of up to an hour loses no
  telemetry. A minute that is lost leaves a gap DeployAngel has to learn
  the app's normal traffic around. Kept gzipped, a full hour peaks at
  0.73 MB with every list at its cap (`python bench/overhead.py`, which now
  fills the configured buffer). `max_queued_payloads` still sets it.
  Matches the Ruby gem.

## 0.1.26 (2026-11-04)

- `deployangel doctor` warns when the project's AGENTS.md or CLAUDE.md has
  an older copy of the block `deployangel install agents` writes, and
  `deployangel status` says so on stderr at the start of a session, where
  a coding agent reads it. Running `deployangel install agents` updates
  it. Hand-written instructions without the block's markers aren't
  checked. Matches the Ruby gem.

## 0.1.25 (2026-11-04)

- `deployangel verify` shows a volume drop (servers from 2026-11-04) as
  what ran against what was expected (`0 requests, about 27 expected`),
  and lists findings a person accepted as an intended change, with who
  and why. A failing finding that could be intended gets the link where a
  person can accept it; the CLI and MCP server can't, so an agent never
  accepts its own failure.
- The MCP server's instructions, and the block `deployangel install
  agents` writes, tell agents to hand that link to the user with their
  evidence and never report the release as a success.

## 0.1.24 (2026-11-03)

- An exception raised entirely in packages, with no frame from the app's
  code, now sends its first library frames as its stack trace
  (`django/core/mail/backends/smtp.py#open`), normalized like the top
  frame, with no absolute paths or versions. Before, it sent none, so an
  error such as an email task's SMTP timeout showed no trace. Matches the
  Ruby gem.

## 0.1.23 (2026-11-01)

- `deployangel exercise --param pk=42` fills path parameters (`<int:pk>`,
  `{pk}`, `:pk`), so routes with IDs in their paths can be exercised.
  Skipped routes name the parameters they need.
- `deployangel exercise --header="Name: value"`, or
  `DEPLOYANGEL_EXERCISE_HEADERS` (one per line), sends headers with every
  request, such as a Bearer token or a test account's session cookie. The
  output names them but never shows their values, and they go only to the
  `--url` host. Matches the Ruby gem.

## 0.1.22 (2026-11-01)

- `deployangel exercise` prints each route's status codes (`404 ×1`)
  instead of their class (`1 4xx`). When every page answers 404, 405, or
  410, as when `--url` is the app's marketing site rather than its own
  host, it says so, records nothing on the release, and exits 5. Matches
  the Ruby gem.

## 0.1.21 (2026-11-01)

- `deployangel verify` prints a failed release's next steps: the last
  cleared release a rollback would go to, with the migrations it would
  cross, and where to look first. They come from the verdict document's new
  `next_steps` field, so servers before 2026-11-01 show none. The coding
  agent instructions mention them, and still say to ask before rolling back.

## 0.1.20 (2026-10-21)

- `deployangel mcp` starts without an API token. Each tool then answers with
  how to set `DEPLOYANGEL_API_TOKEN` (or run `deployangel setup`), instead of
  the server failing to start, which many coding agents only report as
  "failed to start".

## 0.1.19 (2026-10-21)

- The MCP server is listed in the official MCP Registry as
  `com.deployangel/deployangel`, a name proven by deployangel.com's DNS.

## 0.1.18 (2026-10-21)

- The MCP server is listed in the official MCP Registry as
  `io.github.DeployAngel/deployangel`, so MCP clients and directories that read
  the registry can find and install it (`uvx deployangel mcp`). The README
  carries the registry name, which is how the registry confirms the package is
  ours.

## 0.1.17 (2026-10-21)

- The instructions `deployangel install agents` writes to `AGENTS.md` now tell
  coding agents to check recent releases and late regressions at the start
  of a session, and to read `fix_check` in the verdict after deploying a fix
  for a failed release. Run it again to update them.

## 0.1.16 (2026-10-16)

- Reports jobs still running at the end of each minute, and how long the
  oldest of each task has been running, for Celery and RQ, so DeployAngel can
  fail a release in which a task hangs while every task that finishes still
  succeeds. Needs a DeployAngel cloud that understands the new fields; older
  ones ignore them.

## 0.1.15 (2026-10-12)

- Clearer setup for coding agents, from a first-day rehearsal: `setup` says
  the running app reads its token only from `DEPLOYANGEL_TOKEN` and points to
  the per-host steps instead of printing Fly and Heroku examples; `install
  agents` says the saved token is used here once `setup` has run; `doctor`'s
  fix for an agent that hasn't reported says how to pass a saved app token;
  and the help says `release` defaults to the current commit and when
  `--format` defaults to json.

## 0.1.14 (2026-10-12)

- The MCP server's instructions, and the ones `deployangel install agents`
  writes, tell coding agents that a medium-confidence clearance is a full
  clearance and to report warnings as "watching closely" with the verdict's
  new `watching_closely` list, rather than calling a release "suspicious" or
  its confidence "only medium".

## 0.1.13 (2026-10-11)

- `deployangel setup --code=CODE` redeems a one-time code from "Set up with
  your coding agent" and saves the app's token and a "CI deploys" token to
  `.deployangel/credentials.json` (readable only by you, kept out of git),
  without printing either, so tokens stay out of coding agents' chats. The
  command and MCP server use the saved token when `DEPLOYANGEL_API_TOKEN`
  isn't set. `deployangel token app|api` prints a saved token for piping into
  a host's or CI's secrets. Same as the Ruby gem's.

## 0.1.12 (2026-10-10)

- `verify` prints what a clearance doesn't cover right under it: app-wide
  signals without enough data, critical flows and changed items not run
  since the deploy, and latency that rose but stayed within limits (from
  the verdict document's new `clearance.scope`). The coding-agent
  instructions `install agents` writes now say to report it too.

## 0.1.11 (2026-10-10)

- `deployangel doctor` checks the setup: the agent in the project's
  dependencies (`pyproject.toml`, `requirements*.txt`, `uv.lock`,
  `poetry.lock`, `Pipfile`, `Pipfile.lock`) and how production will know
  the release; then, with a token, what DeployAngel has seen (processes
  reporting and their releases, what the agent reported, and setup problems
  with fixes). Only errors fail it. Run where the app runs, it uses the
  agent's `DEPLOYANGEL_TOKEN` and shows the release that process reports.
  It never loads the app, so schedules are left to what the agent reported.
  Needs a DeployAngel server with `GET /api/v1/setup`.

## 0.1.10 (2026-10-09)

- Work scheduled outside the app's own scheduler is watched too.
  `recurring_jobs` declares it by the name it runs under (a task,
  `"manage.py <command>"`, or a `deployangel.task` name) with a cron line or
  words like `"every day at 4am"`, for cron, Heroku Scheduler, or a
  Kubernetes CronJob.
- `deployangel.task("name")`, as a `with` block or a decorator, records
  plain code that a scheduler starts as a run of that name, with its
  duration and whether it raised.
- Django management commands a schedule names are recorded with no code
  change.
- django-crontab's `CRONJOBS` setting is read: each job is expected on its
  schedule in the server's zone, and its runs are recorded.

## 0.1.9 (2026-10-09)

- `deployangel exercise` stops requesting a page after its first 404, 405,
  or 410, since a route table can list pages an app doesn't serve, and sends
  that page's share to the pages that answered.

## 0.1.8 (2026-10-09)

- `deployangel exercise --url=<production URL>` sends a release's exercise
  plan's read-only requests (GET routes without path parameters, at most
  200, about 5 a second) so a quiet release can clear sooner, then records
  what it sent on the release, which lists it as exercised from your side.
  It skips and names routes that change data or need a path parameter.
  `--dry-run` shows what it would send.
- The agent instructions `deployangel install agents` writes now tell the
  agent to run `deployangel exercise` when a release isn't cleared yet.

## 0.1.7 (2026-10-09)

- `deployangel install agents` sets up Claude Code, Cursor, and Codex in a
  project: the MCP server in `.mcp.json`, `.cursor/mcp.json`, and
  `.codex/config.toml` (forwarding `DEPLOYANGEL_API_TOKEN`), and instructions
  to wait for a verdict after deploying in `AGENTS.md`, with a `CLAUDE.md`
  that imports it. It runs through `uv run` or `poetry run` in projects that
  use them, never replaces existing entries, and re-running it only updates
  its own instructions.

## 0.1.6 (2026-10-08)

- The agent gets its file digests when it starts, so the reporter works out
  the code fingerprint right away rather than at its first send, a minute or
  two later. A file changed in between, as by an in-place `git pull`, no
  longer ends up in the fingerprint of code that isn't running.

## 0.1.5 (2026-10-08)

- The agent finds the release in two more places, so fewer apps report it as
  unknown. After a `REVISION` file, it reads the commit from a git checkout
  (source `git_head`): `.git` in the app's root or up to 3 directories above
  it, following worktrees and packed refs, without running `git`. After ECS,
  it falls back to a code fingerprint (source `code_fingerprint`): `code:`
  and the first 12 characters of the hash of the file digests it already
  sends, computed in the reporter thread as soon as it starts rather than at
  boot. It logs a warning suggesting `DEPLOYANGEL_REVISION`: without a commit
  DeployAngel shows which files changed in a release, but not its commits and
  pull requests. With file digests off the release stays unknown.
- `deployangel install docker` bakes the commit into a Docker image: it adds
  `ARG GIT_SHA` and `ENV DEPLOYANGEL_REVISION=$GIT_SHA` at the end of the
  Dockerfile's last stage, before `CMD` and `ENTRYPOINT`, so earlier layers
  stay cached, and prints the `--build-arg` to pass. It never edits CI
  workflows.

## 0.1.4 (2026-10-06)

- Checkpoints report whether they were recorded while handling an HTTP request
  or while running a job (each entry in `checkpoints` gains `http` and `job`
  counts), so DeployAngel compares a checkpoint recorded in jobs against job
  traffic rather than requests. A task run eagerly inside a request counts as
  a job. This needs a DeployAngel server that reads the new fields; older
  servers ignore them.

## 0.1.3 (2026-10-06)

- `deployangel plan` separates what clearance waits on ("Needed to clear")
  from changed and rarely used paths that are only worth running, and
  `deployangel verify` and the GitHub Actions job summary list only what's
  needed. The MCP tool `get_exercise_plan` describes the server's new
  `needed` flag on each item.

## 0.1.2 (2026-10-06)

- The MCP tools `list_deployments` and `list_late_regressions` return their
  lists inside an object (`{"deployments": [...]}`, `{"late_regressions":
  [...]}`). MCP requires a tool's structured content to be an object, so
  clients such as Claude Code rejected the bare lists before the agent saw
  them.

## 0.1.1 (2026-10-06)

- The package includes the `deployangel` command and MCP server, so Python
  projects no longer need the Ruby gem for them: `verify`, `status`, `plan`,
  `release`, `check`, `exception`, `install kamal`, and `mcp`, with the same
  options, output, and exit codes as the Ruby gem's command. `uvx deployangel
  mcp` runs the MCP server without installing anything. Standard library
  only, like the agent; the command never starts the agent.

## 0.1.0 (2026-10-06)

- First release: the DeployAngel agent for Python, speaking Agent Protocol v1.
- Django 4.2+ (WSGI and ASGI), FastAPI 0.100+, Starlette 0.27+, and Flask 2.3+:
  requests by matched route pattern, status codes, latency histograms, and
  unhandled exceptions; the route table with each view's file.
- Celery 5.3+: every task attempt, retries and failures, queue latency, task
  files, and Celery Beat schedules, from settings and from django-celery-beat.
- RQ 1.16+: `deployangel.rq.Worker` and `SimpleWorker` record every job,
  including failures from RQ's forked work horses.
- Checkpoints (`deployangel.checkpoint`), handled exceptions
  (`deployangel.notify`), critical flows, ignored routes, and turning
  exception messages off.
- Release identity from the same sources as the Ruby agent: configuration,
  Heroku dyno metadata, Kamal, Render, Fly.io, Railway, Coolify, Dokku, a
  `REVISION` file, and ECS.
