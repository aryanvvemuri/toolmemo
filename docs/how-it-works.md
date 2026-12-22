# How it works

## A tool call

1. **Policy.** A tool that isn't marked cacheable is forwarded. If it has `invalidates` tags, matching
   entries are cleared once it succeeds.
2. **Exact arguments.** Every argument not in `semantic_args` is canonicalized and hashed. Only entries
   with the same server, tool and hash are considered. A different date or ID changes the hash, so it
   can't match however similar the wording is.
3. **Free text.** Among those entries, the text must reach the similarity threshold (0.75 by default).
4. **Miss.** Identical calls in progress share one upstream execution, which then fills the cache.
   Errors are never cached.

Any cache failure is logged and the call is forwarded as if toolmemo weren't there.

## Why similarity alone isn't enough

Of 20 near-miss pairs, similarity alone wrongly matches 12:

| First call | Second call | Similarity |
| :--- | :--- | ---: |
| Find FAA flight restrictions near Boca Chica for September 4 | …for September 5 | 0.981 |
| Check status of Stripe customer charge ch_12345 | …charge ch_99999 | 0.966 |
| Query top 10 customers by revenue in 2025 | …in 2024 | 0.984 |

No threshold separates these from real paraphrases, which average 0.858. Eighteen of the 20 pairs
differ in a structured argument, so the hash rules them out. The other two have no structured
arguments and stayed below the threshold on similarity alone (0.705 and 0.742). All pairs are in the
[calibration report](calibration_report.md).

## Sharing between agents

| Setup | Shared results | Shared calls in progress |
| :--- | :---: | :---: |
| One HTTP server, many clients | yes | yes |
| Several stdio processes, `storage: "sqlite"` with the same absolute path | yes | no |
| Several stdio processes, `storage: "memory"` | no | no |

Coalescing also needs the free text to be identical apart from case and spacing. Two paraphrases sent
at the same moment both run.

## What can go wrong

- **Changes made elsewhere.** toolmemo sees only the writes that pass through it and that you gave
  `invalidates` tags. Anything else stays cached until its TTL expires.
- **Details hidden in free text.** If two calls have the same structured arguments and differ only in
  their wording, similarity is the only check.
- **Writes during a read.** If an entry is invalidated while a read is in progress, the result is
  returned but not cached. This works within one process. Processes sharing a SQLite file can still
  store the older result, so use one HTTP server if that matters.
- **An upstream that dies** is not reconnected. `/health` reports it and its calls fail until you
  restart toolmemo.
- **Resources, prompts and `tools/list_changed`** are not proxied.
