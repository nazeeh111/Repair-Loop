# Controlled Replays for Reversible Repair of Retrieval and Tool Failures

[PDF](../output/pdf/controlled-replay.pdf) · [arXiv source bundle](../output/pdf/controlled-replay-source.tar.gz) · [Evidence index](../evidence/README.md)

The unbranded paper omits the byline and date. It is prepared for source compilation. No manuscript submission or author registration is performed. The source archive has a root-level `main.tex` and seven table or text fragments. It needs no network, image files, shell escape or external bibliography. All references are in the manuscript.

## Compile the released archive directly

From the repository root with a current TeX Live installation, extract to a fresh directory and run pdfLaTeX.

```sh
mkdir -p work/manuscript
tar -xzf output/pdf/controlled-replay-source.tar.gz -C work/manuscript
cd work/manuscript
pdflatex -no-shell-escape -halt-on-error main.tex
pdflatex -no-shell-escape -halt-on-error main.tex
pdflatex -no-shell-escape -halt-on-error main.tex
```

## Regenerate the manuscript

Run `python3 paper/build.py --engine pdflatex --out work/paper` from the checkout root. The script regenerates numerical tables from the analysis CSVs and both model summaries, packages the source, checks the extracted members and compiles only the extracted files. Use `--tables` to refresh the seven checked-in fragments when making a revision. An alternate `--engine tectonic` accepts `TECTONIC_BUNDLE` for a complete local bundle and `--cached` for offline builds. The release PDF uses pdfLaTeX.

Render every page with `pdftoppm -r 113 -png work/paper/controlled-replay.pdf work/paper/page`. Inspect all ten pages after changing text, layout or measurements. The build fails on unresolved references, missing glyphs and overfull boxes. PDF bytes and pagination can vary across TeX engines.
