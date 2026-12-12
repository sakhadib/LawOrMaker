# Data license

Everything under `data/`, `results/` and `analysis/` is released under the
**Creative Commons Attribution-ShareAlike 4.0 International** license
([CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)), the license of the BLAD corpus it is built on.

- `data/Contextualized_Bangladesh_Legal_Acts.json.gz` is the public BLAD release
  (Sakhawat, 2025; Kaggle DOI [10.34740/KAGGLE/DSV/12931928](https://doi.org/10.34740/KAGGLE/DSV/12931928)).
- `data/BLAD_contextualized_fixed.json.gz` is the same corpus after the three documented metadata
  corrections applied by `scripts/fix_context.py`.
- `results/` holds raw model outputs and `analysis/` holds statistics derived from them.

Source code (`scripts/`, `site/`) is released under the MIT license in [`LICENSE`](LICENSE).
Fonts in `site/assets/fonts/` keep their own SIL Open Font Licenses, and provider logos in
`site/assets/logos/` come from [lobe-icons](https://github.com/lobehub/lobe-icons) (MIT) and remain trademarks of their owners.
