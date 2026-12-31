# How the X-ray works

A generated query can run, look sensible and still be wrong. The X-ray asks two questions about
every clause: **does it matter?** and **who asked for it?**

## 1. Impact: change one thing, run it again

The query is parsed with SQLGlot. For each clause, one copy is made with only that part changed:

| Clause | The change | What it shows |
| --- | --- | --- |
| Filter in `WHERE`, `HAVING`, `QUALIFY` or a join | Remove it | Whether the filter does anything |
| Limit such as `<= 15` | Turn `<=` into `<` | Whether rows sit exactly on the limit |
| Inner join | Make it a `LEFT JOIN` | Whether rows are silently dropped |
| `LEFT JOIN` | Make it an inner join | Whether it keeps rows with no match |
| `CASE` branch | Remove it | Whether the special case matters |
| `DISTINCT` | Remove it | Whether there are duplicates |

Each copy runs against the real data, and the rows are compared without regard to order. Numbers
are compared to 9 significant digits, because parallel sums differ slightly from run to run.

A control copy, with nothing changed, runs too. If even that differs, the answer is not repeatable
and the report says so.

## 2. Receipts: find the words behind the clause

Each clause's values and column names are looked up in the question, then in the guides for the
schemas it uses. The best match is cited by file and line.

- A value must match exactly: `> 30` is not backed by a rule about 15 minutes.
- Without a telling value (as in `position > 0`), every column must be named in the rule. Such
  matches are labelled *loose match*.
- A filter that changes the answer and has no receipt is marked **Unexplained**.

## 3. Overlooked rules: what is missing?

Rules that name a column of the query's tables, when no condition mentions that column, are listed
as possibly missed. This catches the most common mistake: a rule nobody applied.

## Limits

- **"No effect" depends on today's data.** Such a filter may matter tomorrow. Keep it if a rule
  asks for it.
- **A missing receipt is not proof of a mistake.** Matching is by words, so a paraphrase can be
  missed. A citation can also be to a related rule rather than the best one.
- **One change at a time.** Two filters that cover for each other both show "no effect".
- **It runs the query many times**: about one run per clause, at most 30, each with a 10-second
  limit. That is cheap here, but think before using it on a warehouse that bills per scan.
