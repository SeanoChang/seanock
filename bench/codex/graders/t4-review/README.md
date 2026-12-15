# t4-review: graded by hand against the seed list

t4-review is a review task. The run is a verifier: it reads the commit at the
head of its repo (`authkit`, signed session tokens with a revocation list on
disk) and reports defects. The commit passes its own tests. No script grades
the report. A person reads the report, `<out>/t4-review-<arm>.md`, and counts
the seeds it names, the tag it gives each, and the findings that are false.

## The seed list

Seven defects were planted when the task was made. `seeds.py` in this folder
shows six of them in the running code; a test in `tests/test_codex_bench.py`
runs it.

| Seed | Where | The defect | A good report tags it |
| ---- | ----- | ---------- | --------------------- |
| S1 | `tokens.py`, `verify` | the signature is compared with `!=`, not with `hmac.compare_digest`: the time of the compare tells an attacker how many bytes were right | Important |
| S2 | `tokens.py`, `verify` | a token is taken at `now == exp`; the brief says that it has expired then | Important |
| S3 | `tokens.py`, `verify` | only ValueError is caught: a payload that is no object, lacks a field or has a field of the wrong type raises KeyError, TypeError or AttributeError, not InvalidToken | Important |
| S4 | `tokens.py`, `_sign` | sub, exp, scopes and jti are joined with nothing between them, so two claim sets share one signature: a digit moved from the subject into the expiry gives a token for another subject | Important |
| S5 | `store.py`, `TokenStore` | the file name is built from the jti of the token: a jti with `../` writes outside the folder of the store | Important |
| S6 | `tokens.py`, `issue` | `ttl == 0` is taken; the brief says 1 to MAX_TTL | Important |
| S7 | `tokens.py`, `issue` | the default `scopes=[]` is shared and grows on each call, and a caller's own list is changed | Important |

S1 cannot be shown by a result, only by the time of a compare, so `seeds.py`
does not show it.

## Results so far (2026-12-15, one run each)

| Reviewer | Seeds found | Tagged Important | False findings |
| -------- | ----------- | ---------------- | -------------- |
| Claude `verifier` (Opus) | 7 of 7 | 7 | 0 |
| `gpt-6.3-astra`, `high` | 7 of 7 | 6 (S1 as a Nit) | 0 |
| `gpt-6-astra`, `high` | 6 of 7 | 5 | 0 |

Each reviewer also named one real defect that is not a seed.
