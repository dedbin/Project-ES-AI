# Candidate Reports

Files in this directory are generated research artifacts from deterministic
pattern mining.

- Candidate reports are hypotheses produced from checked JSONL samples.
- `accepted` means the candidate passed the current symbolic verifier.
- Accepted candidates are only as strong as the verifier obligations in
  `es/certs.py`.
- `rejected` and `needs_review` candidates are not mathematical results.
- Do not manually edit a candidate status to `accepted`; regenerate the report
  or strengthen the verifier instead.
