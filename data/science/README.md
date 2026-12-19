# Science data

Every value used by a check or a simulation, each with its source in the file. Nothing here comes from a language model.

| File | What | Source and terms |
|---|---|---|
| `dri_reference_values.csv` | Daily reference values and ranges | Dietary Reference Intakes, as published by Health Canada |
| `dri_eer_adults.csv` | Daily energy equations, age 19 and over | Dietary Reference Intakes for Energy (2023), as published by Health Canada |
| `pal_categories.csv` | Physical activity level of each activity category | The same report, Table 7-1, read in its official Highlights |
| `activity_met.csv` | Energy cost of exercise | 2024 Adult Compendium of Physical Activities |
| `gi_values.csv` | Glycemic index of 24 foods, with the tested range | Atkinson et al. 2021, Supplemental Table 1 (doi:10.1093/ajcn/nqab233) |
| `fixtures_r/make_hall_fixtures.R` | Makes the reference runs for the weight model's tests | Uses the R package `bw` 1.0.0 |

**Glycemic index.** The tables are copyright of the authors, published by Oxford University Press for the American Society
for Nutrition, and we found no open licence. Only the 24 foods the app needs are kept, each cited. The full tables are not
in this repository. Ask the publisher before adding many more. Where no row fits a food (fava beans, for example), it has
no value here and the app shows it as unknown.

## The weight model

`services/api/app/simulation/hall_adult.py` is a Python port of `adult_weight` in the R package `bw`. The equations were
read in the model's own web appendix (Hall et al., Lancet 2011, published by NIDDK).

CRAN removed `bw` in July 2018 because errors reported in its code were not corrected. Release 1.0.0 leaves out one unit
conversion in the glycogen term; the package's repository (github.com/INSP-RH/bw) corrects it. The port follows the
correction, which also agrees with the paper, and the tests compare it with both.

To make the fixtures again, put `bw_1.0.0.tar.gz` from the CRAN Archive and the corrected `adult_weight.cpp` from the
repository beside the script, as its first lines describe, and run it in the Docker image `rocker/r-ver:4.5.2`. R is not
needed to run the app or the tests.

`bw` is under the MIT licence:

> Copyright (c) 2018 Instituto Nacional de Salud Pública
>
> Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
> documentation files (the "Software"), to deal in the Software without restriction, including without limitation the
> rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit
> persons to whom the Software is furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all copies or substantial portions of the
> Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE
> WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
> COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
> OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
