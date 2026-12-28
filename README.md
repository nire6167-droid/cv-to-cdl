# CV to Cdl

A small Windows desktop tool for electrochemists: drop in cyclic-voltammetry data from almost any potentiostat, get **publication-ready figures** and a **double-layer capacitance (Cdl)** fit without opening Origin.

![main window](docs/screenshot.png)

## Download and run (no Python needed)

Grab **[`bin/CVtoCdl_portable.exe`](bin/CVtoCdl_portable.exe)** (47 MB, Windows x64, v0.7.0, single file — double-click, no installation, first start takes about 3 seconds). SHA-256 of the committed file:

```
5C951C54A5E4957E5E921FDF13D139EF7BCFD4DD4CACC979DB91109B058BF2E2
```

Build from source below if you prefer; the folder build (`dist\CVtoCdl\CVtoCdl.exe`) starts faster but must be kept together with its `_internal` directory.

## What it does

- **Reads more than one vendor.** Ivium `.ids` (parsed natively, including method block area and per-cycle blocks), CHI/辰华 `.txt` exports, plain two-column `.csv`/`.tsv`/`.dat`, and `.xlsx`/`.xls` sheets.
- **Normalises units for you.** V / mV and A / mA / µA / nA are detected from the header text and converted to V and A; scan rate is picked up from the file header (`Scan Rate (V/s): 0.02`) or the file name (`CV_20mVs`, `scan30mV_s`).
- **Splits cycles automatically.** A CV file that contains several concatenated loops is cut at the potential turning points, so "last cycle" behaves the same as with Ivium blocks.
- **Publication figures.** Times New Roman, 600 dpi, tick marks outward on the left/bottom axes only, legend ordered from high to low scan rate, fixed physical page size (8.5 cm single column by default, or type any `width × height` in cm), optional reference-electrode correction to RHE (`E(RHE) = E_meas + E°(vs SHE) + 0.0592 × pH`).
- **Cdl in one click.** ΔI/2 versus scan rate, per-cycle median per rate, least-squares slope = Cdl (F), optionally normalised to mF cm⁻² once the electrode area is confirmed.
- **Three-tier CSV + Excel export.** One CSV per cycle, one stacked CSV per file, summary tables, and a six-sheet workbook with the figures embedded.

## Supported inputs

| Extension | Source | Notes |
| --- | --- | --- |
| `.ids` | IviumSoft | Native parser; reads method block, cycles, and electrode area |
| `.txt` | CHI / 辰华 and others | Header lines such as `Potential/V, Current/A` are detected |
| `.csv` `.tsv` `.dat` | generic | Comma, semicolon, tab or whitespace separated; first two numeric columns are potential and current |
| `.xlsx` `.xls` | generic | First sheet, first contiguous numeric block |

Binary raw formats (`.cor`, `.bin`, `.mpr`, `.dta`) are **not** parsed; export them to text from the vendor software first.

## Run from source

```bat
pip install -r requirements.txt
python app.py
```

Python 3.10/3.11. `python ids2csv.py your_file.ids -o out --area 2` gives the same export pipeline without the GUI (`.ids` only).

## Build a Windows exe

```bat
build_windows.bat
```

Produces `dist\CVtoCdl\CVtoCdl.exe` (folder build, fast start) and `dist\CVtoCdl_portable.exe` (single file). Output names are fixed on purpose — updates overwrite them instead of piling up version suffixes.

## Export layout

```
Per_Cycle/   one CSV per cycle (E_set_V, E_meas_V, I_A[, j_mA_cm2])
Per_File/    one stacked CSV per input file, ready for Origin
Summary/     CV_Summary.csv, File_Summary.csv, Cdl_Points.csv, Cdl_Rates.csv, Cdl_Fit.csv
             CVtoCdl_Analysis.xlsx (Readme / CV_Summary / File_Summary / CV_Raw_Data / Cdl / Figures)
Figures/     <figure name>.png + .pdf at 600 dpi, plus Cdl_Fit.png/.pdf
```

## How Cdl is computed

1. For every cycle, interpolate the forward and reverse branch at `E_mid` (the centre of the intersection of all potential windows) and take ΔI = I_forward − I_reverse.
2. Take the **median** of ΔI across cycles of the same scan rate (the mean is kept in `Cdl_Rates.csv` for reference).
3. Least-squares fit ΔI/2 against scan rate; the slope is Cdl in farads.

`Cdl_Rates.csv` also reports per-rate deviation, flags cycles that deviate by more than 25 %, and warns when ΔI/2 is not monotonic in scan rate — in that case the fitted value should not be quoted without comment.

## Known limitations

- `.ids` parsing is verified against IviumSoft 4.1247 CV exports only; EIS / GCD / Tafel blocks are not validated.
- Text and Excel inputs are read as "first two numeric columns"; reorder columns in the source file if your export differs.
- No smoothing, no background subtraction, and **no iR compensation** on CV.
- Parsing runs on the UI thread; a few hundred files will freeze the window briefly.

## License

Apache License 2.0 — see [LICENSE](LICENSE) and [NOTICE](NOTICE). Copyright 2026 nire6167-droid.

You may use, modify and redistribute this software, including commercially, provided you keep the license and attribution notices and state any changes you made. The license also includes an explicit patent grant from contributors and a disclaimer of warranty — if you use the tool in a published paper, please cite the repository.

## Citing

```
CV to Cdl (v0.7.0). https://github.com/nire6167-droid/cv-to-cdl
```
