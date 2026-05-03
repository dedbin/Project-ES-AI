# ES AI Lab

ES AI Lab is a deterministic research workbench for AI-assisted exploration of the
Erdos-Straus problem:

```text
4/n = 1/x + 1/y + 1/z
```

where `n > 2` and `x`, `y`, `z` are positive pairwise distinct integers.

This repository does not prove the Erdos-Straus conjecture. It provides a small,
exact, auditable Milestone 1, Milestone 2A, Milestone 2B, Milestone 3A, and
Milestone 3B toolchain for checking triples, solving bounded instances,
verifying simple parametric certificate families, reporting residue coverage,
generating small datasets, and mining conservative candidate patterns from
checked solution records and solution banks.

## Reproducibility Contract

- Mathematical checks use exact integer or symbolic arithmetic only.
- No floating point arithmetic is used for verification.
- Every solver result printed by the CLI is rechecked by `verify_triple`.
- Certificate acceptance requires symbolic proof obligations, not empirical
  search evidence.
- Empirical records with `"terms": null` only mean the bounded solver did not
  find a solution in that run.

The core triple identity is checked as:

```text
4*x*y*z == n*(x*y + x*z + y*z)
```

## Repository Layout

```text
es/core.py       exact normalization and triple validation
es/solver.py     deterministic divisor-based solver for small n
es/certs.py      certificate loading and symbolic verification
es/bank.py       strict solution-bank JSONL loading
es/candidates.py mined candidate report structures
es/coverage.py   residue coverage from accepted certificates
es/data.py       JSONL dataset generation
es/patterns.py   deterministic pattern mining and candidate reports
es/branch_patterns.py branch-aware mining over solution banks
es/support_patterns.py support-guided branch mining orchestration
es/support_formulas.py support-guided formula ranking helpers
es/grid_mining.py grid reports over multiple residues
es/cli.py        argparse command line interface
certificates/    JSON certificate files
candidates/      generated candidate reports
tests/           pytest test suite
```

## Setup

Use Python 3.11+ with `uv`:

```powershell
uv run pytest -q
```

This project expects dependencies to be installed through `uv`. Use
`uv run ...` unless your virtual environment is already active.

`uv run` creates or reuses the project environment from `pyproject.toml` and
`uv.lock`. In sandboxed Windows environments where the global uv cache or
system temp directory is not readable, use workspace-local paths before running
the examples:

```powershell
New-Item -ItemType Directory -Force temp\uv-cache | Out-Null
New-Item -ItemType Directory -Force temp\pytest-tmp | Out-Null
$env:UV_CACHE_DIR = "$PWD\temp\uv-cache"
$env:TEMP = "$PWD\temp\pytest-tmp"
$env:TMP = "$PWD\temp\pytest-tmp"
```

If dependencies are already installed in an active Python environment, the test
suite can also be run as:

```powershell
pytest -q
```

## CLI Examples

Show the available commands:

```powershell
uv run python -m es.cli --help
```

Verify a candidate triple exactly:

```powershell
uv run python -m es.cli verify-triple --n 5 --terms 2,5,10
```

Expected output:

```text
VALID
```

Solve one small instance:

```powershell
uv run python -m es.cli solve --n 5
```

Example output:

```text
n=5
terms=[2, 4, 20]
checked=true
```

Request more than one solver result:

```powershell
uv run python -m es.cli solve --n 7 --max-solutions 2
```

Check the bundled certificates:

```powershell
uv run python -m es.cli check-certs --path certificates/basic.json
```

Expected output:

```text
accepted: 3
rejected: 0
```

Check the discovered certificate set:

```powershell
uv run python -m es.cli check-certs --path certificates/discovered.json
```

Report residue coverage modulo 6:

```powershell
uv run python -m es.cli coverage --path certificates/basic.json --modulus 6
```

Expected output:

```text
covered: [0, 2, 3, 4, 5]
uncovered: [1]
```

Generate a small JSONL dataset:

```powershell
uv run python -m es.cli generate --limit 12 --out temp/readme_solutions_12.jsonl
```

Generate only prime `n` records:

```powershell
uv run python -m es.cli generate --limit 20 --out temp/readme_prime_solutions_20.jsonl --primes-only
```

Mine simple polynomial candidate patterns from generated data:

```powershell
uv run python -m es.cli mine-patterns --data data/solutions_100.jsonl --modulus 6 --residue 5 --out candidates/patterns_mod6_r5.json
```

Pattern mining is hypothesis generation, not proof of the full conjecture. The
miner loads JSONL records, rechecks every checked triple exactly, groups records
by residue class, fits low-degree rational polynomial formulas to sorted
denominator positions, and then sends every complete candidate through the
symbolic certificate verifier.

Candidate statuses mean:

- `accepted`: the current symbolic verifier accepted the candidate certificate.
- `rejected`: candidate validation or symbolic verification failed.
- `needs_review`: empirical structure was present, but the miner did not produce
  enough symbolic evidence for acceptance.

Generated datasets and fitted patterns do not prove the Erdos-Straus conjecture.
Only accepted certificates should be used for residue coverage reports, and even
then their strength is exactly the strength of the symbolic proof obligations
implemented in `es/certs.py`.

## Milestone 2B: Solution Bank Mining

Milestone 2B adds a multi-solution JSONL schema and a branch-aware miner. The
legacy `"terms"` field represents one verified solution for a given `n`. The
new `"solutions"` field stores a bank of verified triples for one `n`, together
with `solution_count`, `solver_cap`, `truncated`, `method`, `checked`,
`is_prime`, and residue metadata. `truncated` means the bounded solver stopped
after reaching `solver_cap`; it is not a proof that more solutions exist.

The branch-aware miner searches within a solution bank instead of relying on
the single sorted triple chosen by the older dataset generator. It interpolates
candidate denominator formulas from bank branches and then sends every complete
candidate through the symbolic certificate verifier. `accepted` means the
candidate passed that verifier; empirical samples and support counts are
diagnostics, not proof.

Generate a small solution bank:

```powershell
uv run python -m es.cli generate-bank `
  --limit 100 `
  --max-solutions 500 `
  --out temp/bank_100.jsonl
```

Mine one branch-aware residue class:

```powershell
uv run python -m es.cli mine-bank-patterns `
  --data temp/bank_100.jsonl `
  --modulus 3 `
  --residue 2 `
  --out temp/bank_mod3_r2.json
```

## Milestone 3A: Modulo-840 Grid Benchmark

Milestone 3A adds grid orchestration over the branch-aware miner. Instead of
mining one residue at a time, `mine-bank-grid` runs the same conservative
candidate search over a deterministic list of residue classes and writes one
auditable JSON report. The report keeps per-residue `accepted`, `rejected`, and
`needs_review` counts, and it computes coverage deltas only from candidates that
passed symbolic certificate verification.

Small smoke benchmark:

```powershell
uv run python -m es.cli generate-bank `
  --limit 30 `
  --max-solutions 100 `
  --out temp/grid_smoke_bank_30.jsonl

uv run python -m es.cli mine-bank-grid `
  --data temp/grid_smoke_bank_30.jsonl `
  --modulus 3 `
  --residues 0,2 `
  --out temp/grid_smoke_mod3.json
```

Research benchmark for the classical hard residue classes modulo 840:

```powershell
uv run python -m es.cli generate-bank `
  --limit 1000 `
  --max-solutions 500 `
  --primes-only `
  --out temp/prime_bank_1000.jsonl

uv run python -m es.cli mine-bank-grid `
  --data temp/prime_bank_1000.jsonl `
  --modulus 840 `
  --residues 1,49,121,169,289,361 `
  --base-certs certificates/basic.json `
  --coverage-modulus 840 `
  --out temp/mordell_hard_840.json
```

This is still hypothesis generation and benchmarking. A candidate is a
mathematical result only if the symbolic verifier accepts its certificate, and
this project does not claim that the Erdos-Straus conjecture is solved.

## Milestone 3B: Support-Guided Search

Milestone 3B adds an explicit `support` search mode for `mine-bank-grid`. The
default `strict` mode preserves the original branch-aware behavior. The new
mode first ranks denominator formulas by empirical support in the solution bank,
then combines the top formulas into candidate triples, and finally sends every
complete candidate through symbolic certificate verification.

Support is only a search heuristic. It is not proof. A mined candidate becomes a
mathematical claim only when its status is `accepted`, which means the symbolic
certificate verifier accepted integer-valuedness, positivity, pairwise
distinctness, and the exact identity.

Run a support-guided smoke benchmark:

```powershell
uv run python -m es.cli mine-bank-grid `
  --data temp/grid_smoke_bank_30.jsonl `
  --modulus 3 `
  --residues 0,2 `
  --search-mode support `
  --out temp/grid_support_mod3.json `
  --accepted-certs-out temp/grid_support_accepted_certs.json
```

Run a bounded support-guided hard-residue benchmark:

```powershell
uv run python -m es.cli mine-bank-grid `
  --data temp/hard_840_all_bank_5000.jsonl `
  --modulus 840 `
  --residues 1,49,121,169,289,361 `
  --search-mode support `
  --base-certs certificates/basic.json `
  --coverage-modulus 840 `
  --accepted-certs-out temp/hard_840_accepted_certs.json `
  --out temp/hard_840_support_grid.json
```

Recheck any exported accepted certificates before using them:

```powershell
uv run python -m es.cli check-certs --path temp/hard_840_accepted_certs.json
```

The `--accepted-certs-out` file contains only candidates whose status is
`accepted`; rejected and `needs_review` candidates remain in the grid report for
auditability but are not exported as certificates.

## Basic Certificates

The bundled `certificates/basic.json` file contains three elementary certificate
families. Each family is checked by substituting `n = modulus*k + residue` and
then proving integer-valued terms, positivity, pairwise distinctness, and the
symbolic identity exactly.

1. `even_n` covers even `n >= 4`. For `n = 2m`, it uses
   `m`, `m + 1`, and `m(m + 1)`, because
   `1/m + 1/(m + 1) + 1/(m(m + 1)) = 2/m = 4/n`.
2. `n_divisible_by_3` covers `n >= 3` with `n = 0 mod 3`. It uses
   `n/3`, `n + 1`, and `n(n + 1)`. The last two terms contribute `1/n`,
   while `1/(n/3)` contributes `3/n`.
3. `n_mod_3_eq_2` covers `n >= 5` with `n = 2 mod 3`. Since `(n + 1)/3`
   is integral, it uses `n`, `(n + 1)/3`, and `n(n + 1)/3`; the final two
   terms contribute `3/n`, plus the explicit `1/n` term.

## Discovered Certificates

The `certificates/discovered.json` file contains a symbolic certificate for
`n = 10 mod 15`, `n >= 25`. It uses
`n`, `(n + 5)/3`, and `n(n + 5)/15`. Since `n` is divisible by 5 and
`n = 1 mod 3`, all three terms are integer-valued. The identity is
symbolically exact:

```text
1/n + 1/((n + 5)/3) + 1/(n(n + 5)/15) = 4/n
```

This is a derived/lifted certificate, not an independent breakthrough. It is the
standard `m = 2 mod 3` certificate lifted through `n = 5m`: substituting
`m = n/5` into
`4/m = 1/m + 1/((m + 1)/3) + 1/(m(m + 1)/3)` and scaling by 5 gives the
displayed formula for `4/n`.

Relative to the basic certificates, this newly covers residue `25` modulo 30
inside this benchmark framework. This is a partial accepted certificate, not a
proof of the full conjecture, and it should be cited as derived/lifted rather
than as standalone mathematical novelty.

## Why `1 mod 6` Is the First Search Zone

The three basic certificates remove the elementary residue classes generated by
divisibility by 2 and by the two easy classes modulo 3:

- `even_n` covers residues `0`, `2`, and `4` modulo 6.
- `n_divisible_by_3` covers residues `0` and `3` modulo 6.
- `n_mod_3_eq_2` covers residues `2` and `5` modulo 6.

Their union covers `[0, 2, 3, 4, 5]` modulo 6. The only uncovered residue is
`1 mod 6`: numbers that are odd, not divisible by 3, and not in the easy
`2 mod 3` family. This makes `1 mod 6` the first interesting search zone after
the bundled elementary certificates are exhausted. Prime `n` with `n = 1 mod 3`
are a natural empirical filter, but this is a search target, not a claim of
unsolved status for every integer in that class.

## Development Checks

Run the full test suite:

```powershell
uv run pytest -q
```

The repository also supports direct `pytest -q` when the active environment
already contains the development dependencies.

## Milestone Status

- Milestone 1: complete.
- Milestone 2A: complete.
- Milestone 2B: solution bank + branch-aware rediscovery benchmark.
- Milestone 3A: grid benchmark over multiple branch-aware residues.
- Milestone 3B: support-guided candidate search with accepted-certificate export.

## Future Work

- coverage benchmark modulo 840;
- focused search for prime `n = 1 mod 3` patterns;
- search for new certificates;
- Lean formalization;
- LLM-assisted hypothesis generation outside the runtime package;
- runtime multi-agent orchestration outside Milestone 1.
