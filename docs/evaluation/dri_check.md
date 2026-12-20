# Reference values: check against the National Academies

Written by `python -m app.safety.dri_check report`. The app's values were read from Health Canada; the values below were read separately from the reports of the National Academies (USA), which set them.

**Result: 55 reference values and 8 energy equations compared, 0 differences.**

The pages were read by Claude Code, not by a dietitian. A person should open the sources and confirm the values before the project claims a clinical check.

| Nutrient | Kind | Who | National Academies | The app |
|---|---|---|---|---|
| fibre | AI | male, 14 to 18 | 38 g/day | same |
| fibre | AI | male, 19 to 30 | 38 g/day | same |
| fibre | AI | male, 31 to 50 | 38 g/day | same |
| fibre | AI | male, 51 to 70 | 30 g/day | same |
| fibre | AI | male, 71 and older | 30 g/day | same |
| fibre | AI | female, 14 to 18 | 26 g/day | same |
| fibre | AI | female, 19 to 30 | 25 g/day | same |
| fibre | AI | female, 31 to 50 | 25 g/day | same |
| fibre | AI | female, 51 to 70 | 21 g/day | same |
| fibre | AI | female, 71 and older | 21 g/day | same |
| protein | RDA | male, 14 to 18 | 52 g/day | same |
| protein | RDA | male, 19 to 30 | 56 g/day | same |
| protein | RDA | male, 31 to 50 | 56 g/day | same |
| protein | RDA | male, 51 to 70 | 56 g/day | same |
| protein | RDA | male, 71 and older | 56 g/day | same |
| protein | RDA | female, 14 to 18 | 46 g/day | same |
| protein | RDA | female, 19 to 30 | 46 g/day | same |
| protein | RDA | female, 31 to 50 | 46 g/day | same |
| protein | RDA | female, 51 to 70 | 46 g/day | same |
| protein | RDA | female, 71 and older | 46 g/day | same |
| sodium | AI | male, 14 to 18 | 1500 mg/day | same |
| sodium | AI | male, 19 to 30 | 1500 mg/day | same |
| sodium | AI | male, 31 to 50 | 1500 mg/day | same |
| sodium | AI | male, 51 to 70 | 1500 mg/day | same |
| sodium | AI | male, 71 and older | 1500 mg/day | same |
| potassium | AI | male, 14 to 18 | 3000 mg/day | same |
| potassium | AI | male, 19 to 30 | 3400 mg/day | same |
| potassium | AI | male, 31 to 50 | 3400 mg/day | same |
| potassium | AI | male, 51 to 70 | 3400 mg/day | same |
| potassium | AI | male, 71 and older | 3400 mg/day | same |
| sodium | AI | female, 14 to 18 | 1500 mg/day | same |
| sodium | AI | female, 19 to 30 | 1500 mg/day | same |
| sodium | AI | female, 31 to 50 | 1500 mg/day | same |
| sodium | AI | female, 51 to 70 | 1500 mg/day | same |
| sodium | AI | female, 71 and older | 1500 mg/day | same |
| potassium | AI | female, 14 to 18 | 2300 mg/day | same |
| potassium | AI | female, 19 to 30 | 2600 mg/day | same |
| potassium | AI | female, 31 to 50 | 2600 mg/day | same |
| potassium | AI | female, 51 to 70 | 2600 mg/day | same |
| potassium | AI | female, 71 and older | 2600 mg/day | same |
| sodium | CDRR | male, 14 to 18 | up to 2300 mg/day | same |
| sodium | CDRR | male, 19 and older | up to 2300 mg/day | same |
| sodium | CDRR | female, 14 to 18 | up to 2300 mg/day | same |
| sodium | CDRR | female, 19 and older | up to 2300 mg/day | same |
| fat | AMDR | any, 4 to 18 | 25 to 35 % of energy | same |
| fat | AMDR | any, 19 and older | 20 to 35 % of energy | same |
| carbohydrate | AMDR | any, 4 to 18 | 45 to 65 % of energy | same |
| carbohydrate | AMDR | any, 19 and older | 45 to 65 % of energy | same |
| protein | AMDR | any, 4 to 18 | 10 to 30 % of energy | same |
| protein | AMDR | any, 19 and older | 10 to 35 % of energy | same |
| fibre | AI_DENSITY | any, 14 to 18 | 14 g/1000 kcal | same |
| fibre | AI_DENSITY | any, 19 to 30 | 14 g/1000 kcal | same |
| fibre | AI_DENSITY | any, 31 to 50 | 14 g/1000 kcal | same |
| fibre | AI_DENSITY | any, 51 to 70 | 14 g/1000 kcal | same |
| fibre | AI_DENSITY | any, 71 and older | 14 g/1000 kcal | same |

## Estimated energy requirement, adults 19 and older (kcal/day)

For adults with a stable weight the report sets this equal to total energy expenditure.

| Sex | Activity | Start | age (years) | height (cm) | weight (kg) |
|---|---|---|---|---|---|
| male | inactive | 753.07 | -10.83 | 6.5 | 14.1 |
| male | low active | 581.47 | -10.83 | 8.3 | 14.94 |
| male | active | 1004.82 | -10.83 | 6.52 | 15.91 |
| male | very active | -517.88 | -10.83 | 15.61 | 19.11 |
| female | inactive | 584.9 | -7.01 | 5.72 | 11.71 |
| female | low active | 575.77 | -7.01 | 6.6 | 12.14 |
| female | active | 710.25 | -7.01 | 6.54 | 12.34 |
| female | very active | 511.83 | -7.01 | 9.07 | 12.56 |

## Sources

- Recommended Dietary Allowances and Adequate Intakes, Total Water and Macronutrients (2019 report, Appendix J): https://nap.nationalacademies.org/read/25353/chapter/28
- Recommended Dietary Allowances and Adequate Intakes, Elements (2019 report, Appendix J): https://nap.nationalacademies.org/read/25353/chapter/28
- Chronic Disease Risk Reduction Intakes (2019 report, Appendix J): https://nap.nationalacademies.org/read/25353/chapter/28
- Acceptable Macronutrient Distribution Ranges (2019 report, Appendix J): https://nap.nationalacademies.org/read/25353/chapter/28
- Table 1, Dietary Reference Intakes for Total Fiber by Life Stage Group (Essential Guide, 2006): https://nap.edu/read/11537/chapter/11
- Table S-1, TEE prediction equations (Dietary Reference Intakes for Energy, 2023): https://www.nationalacademies.org/read/26818/chapter/2
