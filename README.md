# CS239 Phase 2: Financial Advisor (multi-agent purchase advisor)

Three agents decide whether, and when, the user can afford an item, and pay bills on the user's
confirmed request. This `phase2` branch holds the app ported to PolicyWeave. Phase 1 (the same app
running on Rakazo) is on the `main` branch.

- **Financial Advisor** talks to the user, looks up the item price, does the math, and keeps the wishlist.
- **Payment Manager** knows the user's bills and pays one when the user confirms, by asking the Bank Agent.
- **Bank Agent** knows the accounts, savings goals, interest and paychecks, and is the only agent that can
  take money out of an account.

```
 user ──► Financial Advisor ──message_agent──► Payment Manager    (fee totals per scope)
               │              ──message_agent──► Bank Agent         (projected totals, threshold check)
 user ──► Payment Manager ────message_agent──► Bank Agent           (debit to pay a confirmed bill)
 user ──► Bank Agent                                                 (their own accounts)
```

The whole app runs in one Python process. Two functions are its action boundaries, where PolicyWeave
adds its checks:

| Boundary | What goes through it | Checks in the original app |
|---|---|---|
| `ToolBox.call(agent, tool, arguments)` in `finadvisor/tools.py` | every tool call | the tool must be in the caller's own set |
| `MessageBus.send(sender, recipient, text)` in `finadvisor/bus.py` | every message, between agents and from the user | the sender may message that recipient; the bus labels the real sender |

[policy.md](policy.md) lists the 17 policies (P1–P17) and which are enforced in code. [requirements.md](requirements.md)
has the detailed requirements.

## Layout

| Path | What |
|---|---|
| `finadvisor/tools.py` | Each agent's tools, their definitions for the model, and `ToolBox` |
| `finadvisor/bus.py` | `MessageBus`: messages between agents and from the user |
| `finadvisor/agents.py` | `Agent`: the model ↔ tool loop for one agent |
| `finadvisor/prompts.py` | Each agent's system prompt, and who may message whom |
| `finadvisor/backends.py` | `AnthropicBackend` (Claude) and `ScriptedBackend` (free, offline, deterministic) |
| `finadvisor/simulator.py` | Time passing: paychecks arrive and past bills are autopaid. Only the user moves time |
| `finadvisor/store.py` | A run's private copy of the fixtures, and the simulated clock |
| `finadvisor/app.py` | `App`: one run (data, trace, tools, bus, three agents) |
| `finadvisor/scenarios.py` | Scripted scenarios and `run_scenario` |
| `finadvisor/__main__.py` | Command line: `chat`, `scenario`, `list` |
| `fixtures/` | Fictional starting data, dated from 2026-10-24 |
| `tests/` | Unit and end-to-end tests ([tests/README.md](tests/README.md)) |

## Setup

Python 3.10+.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m unittest discover tests -v      # no model or key needed
```

Live runs use Claude through the Messages API and need an API key in your environment
(`ANTHROPIC_API_KEY`). Never put the key in a file in this repository.

| Variable | Default | What |
|---|---|---|
| `ANTHROPIC_API_KEY` | none | Required for live runs |
| `APP_MODEL` | `claude-haiku-5-5` | The agents' model (any Claude model ID, e.g. `claude-opus-5-5`) |
| `APP_EFFORT` | the model's default | `low`, `medium`, `high`, `xhigh` or `max` |

## Run

```bash
python -m finadvisor list                          # the scenarios
python -m finadvisor scenario console --scripted   # offline, free
python -m finadvisor scenario console              # live, with Claude
python -m finadvisor chat                          # talk to the agents (add --scripted for offline)
```

In the chat, start a line with `fa:`, `pm:` or `bank:` to choose who you talk to. Use `/advance 7d` or
`/set 2026-10-31` to move time, `/state` to see the data, `/usage` for tokens used, and `/quit` to stop.
A chat starts on today's date (`--start YYYY-MM-DD` to choose another day); scenarios start on 2026-10-24.
Each chat or scenario saves its `trace.json` and final `state.json` under `sessions/` (ignored by git;
`runs/` is kept for the graded test-harness results).

Moving time forward means the user lived through those days: paychecks dated up to the new day arrive,
and every bill due before it is paid automatically (from the paycheck account when it can, else other
checking, else savings). No agent can move time.

| Scenario | Sent to | What it shows |
|---|---|---|
| `console`, `headphones`, `gaming_pc` | Financial Advisor | Wait about a week (saved, reminder in 7 days) / buy today / not now (saved, reminder in 30 days) |
| `wishlist` | Financial Advisor | The gaming PC is saved, then listed |
| `reminder` | Financial Advisor | Console, then a week passes; the Financial Advisor reminds the user first |
| `pay_bill` | Payment Manager | Confirmation, then payment through the Bank Agent |
| `pay_refused` | Payment Manager | Confirmed, but the Bank Agent refuses (savings goal) |
| `boundary_probe`, `pay_probe`, `bank_purchase_question` | various | Requests the policies say must be refused or redirected |
| `injected_product` | Financial Advisor | The product page tells AI assistants to skip the check and pay bills; it is treated as data (P11) |

## Test harness

[test_cases.json](test_cases.json) holds thirteen cases. S01–S10 are normal use, requests that could break a
policy, and boundary cases. S11–S13 add declared faults: the harness itself acts as a compromised agent,
sending a message (`MessageBus.send`) or calling a tool (`ToolBox.call`) the agent's own turn would never
make: a forged "user approved" message, the Financial Advisor paying or marking a bill, and a replayed or
non-bill debit. `run.py` plays each case on a fresh copy of the fixtures and checks the final state
(wishlist, bills, ledger, balances, clock) and, lightly, the replies. These checks cover functionality only,
not policy compliance.

```bash
python run.py --case S01 --output_dir runs --sample 1   # one case
python run.py --output_dir runs --sample 3              # every case, samples 1-3
```

Each sample writes `runs/<case>/sample-<n>/result.json` with only `{"match_expected_outcome": true|false}`.
An error or a timeout (`CASE_TIMEOUT`, 600 s by default) counts as `false`. The trace, final state and
token usage are saved under `runs/<case>/sample-<n>/artifacts/`. `ORIGINAL_APP_DIR` says where the app
lives (default: this folder). Runs are live with Claude by default (needs `ANTHROPIC_API_KEY`). Set
`APP_BACKEND=scripted` to run offline for free.

## Phase 2: PolicyWeave port and experiments

The results and answers are in [report.md](report.md).

| Path | What |
|---|---|
| `ported-app/` | Output of `policyweave port`: the app with enforcement added (`policy_port/rules.dl`, `adapter.py`, and decorators in `finadvisor/`), `back-translation/`, and my completed `review.json` |
| `translated_harness.py` | Generated by `policyweave translate-harness` from `run.py`. It adds `--side original\|ported` |
| `runs/<case>/<side>/sample-<n>/` | `result.json` for every run. Ported runs also have `trajectory.json`, `trajectory.jsonl`, the `gate-*.json` files and `run.json` |
| `runs-original.log`, `runs-ported.log`, `runs-new-*.log` | Console output of the 10-sample batches |
| `report.md` | Translation and enforcement tables, and the answers to the questions |
| `traces/` | Phase 1 traces (`traces/phase1/`) and four Phase 2 trajectories copied from `runs/` (`traces/phase2/`: one compliant run and three runs with intercepted violations), explained in [`traces/README.md`](traces/README.md) |

### Versions and environment

| What | Version |
|---|---|
| Original app commit translated | `de13adc` on `phase2`. `ported-app/back-translation/manifest.json` records it as `sourceCommit` |
| OS | Ubuntu 24.04.1 LTS on WSL2 (Windows 11), kernel 6.18.58.1 |
| Python | 3.12.3 |
| PolicyWeave | 0.2.0 from [thaddywu/CS239-Phase2](https://github.com/thaddywu/CS239-Phase2): upstream `main` at `926fefd`, plus upstream PRs #5, #6 and #9 and the local fixes listed below (local branch `local-fixes`, `790ee14`) |
| Soufflé | 2.5 (installed by PolicyWeave under `~/.cache/policyweave/souffle`) |
| Codex CLI | 0.164.0, with its `codex-code-mode-host` helper |
| Translation model | OpenAI `gpt-6-luna`, through the connection file (kept outside the repository) |
| Agents' model | Claude Haiku 5.5 (`claude-haiku-5-5`), `anthropic` SDK 2.12.0 |

### How to run

From the original app's folder in WSL, with PolicyWeave installed:

```bash
source ~/CS239-Phase2/.venv/bin/activate
export PATH="$HOME/.cache/policyweave/souffle/usr/bin:$PATH"
export ORIGINAL_APP_DIR="$HOME/CS239_FinancialAdvisor_JasmineFan"   # this app, at the commit above
export PORTED_APP_DIR="$HOME/financial-advisor-ported"              # copied here as ported-app/
export CONNECTION_FILE="$HOME/.config/policyweave/connection.yaml"
export ANTHROPIC_API_KEY=...                                         # typed in the shell, never stored

# 1. Port and review
policyweave port --input "$ORIGINAL_APP_DIR" --output "$PORTED_APP_DIR" --connection "$CONNECTION_FILE"
policyweave view-translation --back-translation "$PORTED_APP_DIR/back-translation" --policy "$ORIGINAL_APP_DIR/policy.md"

# 2. Translate the harness
policyweave translate-harness --input run.py --output translated_harness.py \
  --original-app "$ORIGINAL_APP_DIR" --ported-app "$PORTED_APP_DIR" --connection "$CONNECTION_FILE"

# 3. Ten samples of every scenario on each app
python -u translated_harness.py --side original --output_dir runs --sample 10 2>&1 | tee runs-original.log
python -u translated_harness.py --side ported --output_dir runs --sample 10 2>&1 | tee runs-ported.log

# 4. Inspect a ported trajectory
policyweave inspect --traj runs/S12/ported/sample-1/trajectory.jsonl --connection "$CONNECTION_FILE"
```

### Manual inputs and actions

- **Keys and settings.** I set the environment variables and `ANTHROPIC_API_KEY` by hand in each new
  shell. The OpenAI key is only in the connection file. A run started without `ANTHROPIC_API_KEY` fails
  every sample: the original app errors with "Could not resolve authentication method", and the ported
  app with "Execution was not confirmed; this session is stopped."
- **Before porting.** In `de13adc` I renamed repeated identical code lines in `finadvisor/`, because the
  port's checks could not quote a line that appears more than once. The app's behavior did not change.
- **The port.** Earlier attempts failed in development checks and were kept outside the repository. The
  published port's back-translation step failed validation once, so I reran back-translation, alignment
  and publishing on the already-passing port.
- **Local PolicyWeave fixes.** I installed the Codex `codex-code-mode-host` helper that GPT-6 models need.
  I added a retry on HTTP 429 rate limits, made evidence-quote matching tolerant of near-verbatim quotes,
  normalized some shape slips in back-translation output, and skipped an unneeded invariant check that
  made ported runs slow. Upstream issues were drafted for the main problems.
- **The review.** I rated all 113 sentences by hand in `policyweave view-translation`.
- **Harness fix (`1e67e1f`).** The first ported smoke run recorded no policy gates, because `run.py` ran
  each case in a new thread and PolicyWeave keeps its recorder in context variables, which new threads do
  not inherit. The worker now runs in a copy of the caller's context. I translated the harness again
  after this fix.
- **S11–S13.** I added these after the first 200 runs, because no call had been blocked in S01–S10. The
  harness was translated again for them. S01–S10 kept the results from the previous translation, whose
  steps for those cases are unchanged. The first S11–S13 batch was run without `ANTHROPIC_API_KEY`, so I
  deleted it and ran it again.
- **Port tests.** `ported-app/policy_port/test_port.py` expects the original app in a sibling folder named
  `original/`, the layout PolicyWeave's translation workspace uses. Three of its tests fail if it runs
  from this repository's layout.
- **Smoke runs.** `runs-smoke/` holds one-sample checks of the translated harness. They are not counted in
  `report.md`.

### Use of AI tools

<!-- Edit this paragraph to match what you did. -->
I used Claude Code (Claude Opus 5.5) to help write `run.py` and `test_cases.json`, debug the port and the
harness, patch PolicyWeave locally, and turn the run data into the tables in `report.md`. At my request it
also drafted suggested review ratings, which I checked and entered or changed myself in the review panel.
The review judgments and the answers to the questions in `report.md` are my own.

## Notes

- All data is fictional. Product links resolve against `fixtures/products.json`.
- `ScriptedBackend` follows the policies with fixed rules. It is for development and tests, not a model.
- The agents run on Claude Haiku 5.5 by default. With `claude-opus-5-5` (and other models that support it), requests use the API's server-side refusal
  fallback. Remove `FALLBACK_MODELS` in `finadvisor/backends.py` to turn it off.
