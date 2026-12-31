# SQL X-ray: a text-to-SQL agent that shows its receipts

Ask a question in plain English and get a SQL answer. Then see **what every clause does to that
answer, and which business rule asked for it**.

![An X-ray of a query. One filter is backed by a rule, one is unexplained, one has no effect, and a missed refund rule is listed below.](docs/xray.svg)

That is real output. The query runs without errors and returns a believable number, but it is
wrong. The X-ray shows why:

- `charge_amt < 4000` changes the answer, but **nobody asked for it**.
- `charge_no IS NOT NULL` does **nothing**.
- The rule about refunds was **missed**.

No AI model is involved in that check. It changes one clause at a time, runs the query again and
compares the results.

## Try it without an API key

After [setup](#setup):

```bash
# X-ray your own SQL
uv run xray "SELECT AVG(charge_amt) FROM Credit.charge WHERE charge_amt < 4000"

# X-ray a reference answer, and save the report as a web page
uv run xray --eval hard 1 --html reports/case1.html

# Find out which business rules a question set really tests
uv run audit
```

## What is different here

| Usual check | Question it answers | X-ray |
| --- | --- | --- |
| Does the SQL run? | Is it valid? | Also checked, before an answer is accepted |
| Ask a model to review it | Does it look right? | Measures it on the real data instead |
| Compare with a reference answer | Is it right? | Needs no reference answer |

It combines three things:

1. **Impact.** Remove a filter, change `<=` to `<`, keep a join's unmatched rows. Does the answer
   change?
2. **Receipts.** Each clause is traced to the question or to a line in a rule file, such as
   `credit_card_operations.md:8`.
3. **Rule coverage.** Like code coverage, but for business rules: which rules does a question set
   really test?

The agent uses the same check on itself. If it submits without an X-ray, the first answer comes
back once with the findings.

**Is it new?** The parts have relatives. Deleting conditions is a known mutation-testing idea, and
[SQLMorph](https://arxiv.org/pdf/2609.08950) uses it to evaluate text-to-SQL.
[SQLENS](https://arxiv.org/pdf/2506.04494v1.pdf) finds errors clause by clause. In a short search I
did not find a project that joins impact, rule citations and rule coverage in one tool, but that
was not a full survey.

## What the audit found

`uv run audit` on the 64 hard reference queries:

| Kind of clause | Changes the answer | No effect |
| --- | ---: | ---: |
| Filters | 82 | 62 |
| Exact limits (`<` or `<=`) | 33 | 29 |
| Joins (inner or left) | 4 | 64 |
| `CASE` branches | 26 | 1 |
| `DISTINCT` | 5 | 12 |

So 62 of 144 filters could each be left out without changing the result on this data. An agent can
forget one of those rules and still pass.

## Agent results

Not measured yet. A comparison on a local model is running, and its numbers will go here.

## Setup

You need [uv](https://docs.astral.sh/uv/getting-started/installation/),
[Git LFS](https://git-lfs.com) and `unzip`. Tested on Windows 11 with Git Bash.

```bash
git clone https://github.com/siva-jega/text-to-sql-agent.git
cd text-to-sql-agent
uv sync

# Get the 645 MB database from Hex's repo
git lfs install
git clone --depth 1 https://github.com/hex-inc/ai-eng-takehome.git ../hex-upstream
unzip ../hex-upstream/hecks.duckdb.zip -d .
```

`xray` and `audit` work now. The agent also needs a model. Copy `.env.example` to `.env` and choose
one:

- **OpenRouter:** set `OPENROUTER_API_KEY`.
- **Local, free and private:** with [Ollama](https://ollama.com), set `AGENT_BASE_URL`,
  `AGENT_MODEL` and `AGENT_TIMEOUT` as shown in the file. Start Ollama with
  `OLLAMA_CONTEXT_LENGTH=16384`, or long rule files will be cut off.

Then:

```bash
uv run interactive                    # ask questions; type /xray after an answer
uv run evaluate --limit 12            # score a random sample of the hard set
uv run traces --open                  # read what the agent did, step by step
```

## Problems fixed in the starter code

| Problem | Effect |
| --- | --- |
| SQL could read and write local files | A query could read the API key from `.env` |
| The agent had no way to see tables or rules | It could only guess |
| Broken SQL was accepted as a final answer | The run ended with nothing to score |
| `SELECT a.id, b.id` failed on the repeated name | Correct answers were marked wrong |
| Plain-text replies ended the run | No answer was submitted |
| A tool call after submitting got no reply | The next question in the chat would fail |
| Queries had no time limit | One bad join could hang the agent |
| Files used the system's default encoding | Trace pages could crash on Windows |

## Limits

- "No effect" is about today's data. If a rule asks for a filter, keep it.
- Receipts match words and values, not meaning. A missing receipt means "check this", not "wrong".
- An X-ray runs the query up to 32 times. Think before using it on a warehouse that bills per scan.

## Learn more

- [How the X-ray works](docs/how-xray-works.md)
- [Where things are, how to add a tool, and how to use your own data](docs/architecture.md)
- [ASSIGNMENT.md](ASSIGNMENT.md), [SETUP.md](SETUP.md): Hex's original documents

Run the checks with `uv run pytest`, `uv run ruff check .` and `uv run ty check`.

## Credit

The assignment, starter code, evaluation data and rule guides are by [Hex](https://hex.tech), from
[hex-inc/ai-eng-takehome](https://github.com/hex-inc/ai-eng-takehome) at commit `a008277`, used
under the [MIT License](LICENSE). In Hex's evaluation script only the list of tools was changed.

This is self-directed practice. It is not affiliated with or endorsed by Hex.
