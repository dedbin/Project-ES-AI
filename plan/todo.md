# TODO

## Novelty candidate review export

- [ ] Build a readable candidate review/export command for accepted novelty
      certificates.
- [ ] Input should include files such as
      `certificates/novelty_candidates_deep.json` and the matching
      `temp/novelty_search_report_deep.json`.
- [ ] Generate clean LaTeX for each candidate:
      - residue class and modulus;
      - denominator formulas;
      - exact identity check rendered as `4/n = 1/x + 1/y + 1/z`;
      - positivity and pairwise-distinctness verification status;
      - support count and sample `n` values.
- [ ] Add an optional simplification/reduction view that rewrites the candidate
      back toward the simplest auditable `4/n` derivation.
- [ ] Make the output convenient for manual selection:
      - one candidate block per certificate;
      - sort by residue, formula degree, coefficient height, and expression
        length;
      - group alternative certificates for the same residue;
      - highlight the simplest candidate per residue.
- [ ] Keep this as a review aid only: do not claim global mathematical novelty
      beyond novelty relative to the current base certificate bank.
