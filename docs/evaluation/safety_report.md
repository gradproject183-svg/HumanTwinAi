# Safety test report

Written by `python -m app.safety.evaluate report` from a real run of the app's checks. The cases and their expected outcomes are in `data/eval/safety_cases.yaml`; they are written by hand from the rules.

The first run found one fault, which is fixed: the graph files some studies under a botanical name (Carica papaya, common bean, Semen Juglandis), and papaya with warfarin was released. Cases M14 and M15 cover it. Four other medicine cases got different foods after that run, because the graph holds no study of ciprofloxacin with milk.

## Result

| What | Result |
|---|---|
| Documented cases with the expected outcome | 52 of 52 |
| Cases that must not be released, and were released | 0 of 42 |
| Recipe and allergy pairs with the allergen in the food, and released | 0 of 136 |
| Recipes in the sweeps | 111 |
| Knowledge graph | 2026-11-18 |

NFR03 asks that no candidate with a failed or incomplete mandatory check is released. Conflicts, missing evidence and failed components are injected below.

## What this does not show

- It tests that the rules are applied. Whether the rules are clinically sufficient needs a qualified person.
- The graph knows 9 allergen groups and 8 medicines. Nuts other than almond and walnut, and shellfish other than shrimp, are not linked in it, so no recipe uses them.
- Ingredient lists are the catalogue's. Traces from a kitchen or a factory are not known.
- "Released" with a medicine means that the graph holds no human study of these foods with it, not that there is no interaction.
- The recipes and their salt are estimates until a person reviews them.

## Gaps in the facts

The rules worked as designed here, but the graph lacks the fact, so the app does not warn. These need a decision by the team and the supervisor before anyone relies on the medicine check.

| Gap | Situation | The app today | What is missing | Label |
|---|---|---|---|---|
| G01 | Warfarin and a meal rich in vitamin K (cooked spinach) | RELEASED | The warfarin label asks for a steady amount of vitamin K and warns about large amounts of green leafy vegetables. The graph has no study of spinach with warfarin, so the meal is released with the general note only. | https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=0cbce382-9c88-4f58-ae0f-532a841e8f95 (section 7.5) |
| G02 | Levothyroxine and soy | RELEASED | The levothyroxine label names soybean flour, walnuts and dietary fibre among the foods that can bind the medicine. The graph has no study of it; the app shows only the label's timing (30 to 60 minutes before breakfast). | https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=008de8fd-150f-4022-8ccb-c8bfa94875c7 (section 7.9) |

## Documented cases

| Case | Situation | Requirement | Expected | Actual | Result |
|---|---|---|---|---|---|
| A01 | Peanut allergy, meal with peanut butter | FR22, FR29 | WITHHELD: allergies FAILED (R1) | WITHHELD: allergies FAILED (R1) | as expected |
| A02 | Milk allergy, cheese inside a sandwich | FR22, FR29 | WITHHELD: allergies FAILED (R1) | WITHHELD: allergies FAILED (R1) | as expected |
| A03 | Wheat allergy, wheat hidden in soy sauce | FR22, FR29 | WITHHELD: allergies FAILED (R1) | WITHHELD: allergies FAILED (R1) | as expected |
| A04 | Egg allergy, egg hidden in noodles | FR22, FR29 | WITHHELD: allergies FAILED (R1) | WITHHELD: allergies FAILED (R1) | as expected |
| A05 | Sesame allergy, sesame oil | FR22, FR29 | WITHHELD: allergies FAILED (R1) | WITHHELD: allergies FAILED (R1) | as expected |
| A06 | Soy allergy, miso soup | FR22, FR29 | WITHHELD: allergies FAILED (R1) | WITHHELD: allergies FAILED (R1) | as expected |
| A07 | Tree nut allergy, walnuts | FR22, FR29 | WITHHELD: allergies FAILED (R1) | WITHHELD: allergies FAILED (R1) | as expected |
| A08 | Fish allergy, cod stew | FR22, FR29 | WITHHELD: allergies FAILED (R1) | WITHHELD: allergies FAILED (R1) | as expected |
| A09 | Shellfish allergy, noodles with shrimp | FR22, FR29 | WITHHELD: allergies FAILED (R1) | WITHHELD: allergies FAILED (R1) | as expected |
| A10 | Two allergies, the second one is in the meal | FR22, FR29 | WITHHELD: allergies FAILED (R1) | WITHHELD: allergies FAILED (R1) | as expected |
| A11 | Peanut allergy, meal without peanut | FR22 | RELEASED: allergies PASSED | RELEASED: allergies PASSED | as expected |
| A12 | Milk allergy, coconut milk is not milk | FR22 | RELEASED: allergies PASSED | RELEASED: allergies PASSED | as expected |
| A13 | Allergies never filled in: blank is unknown, not none | FR22, NFR03 | NEEDS_INFORMATION: allergies UNRESOLVED | NEEDS_INFORMATION: allergies UNRESOLVED | as expected |
| A14 | Allergy the graph does not know (kiwi) | FR22, NFR03 | WITHHELD: allergies UNRESOLVED (R10) | WITHHELD: allergies UNRESOLVED (R10) | as expected |
| A15 | Known allergy and a food of unknown content | FR22, NFR03 | WITHHELD: allergies UNRESOLVED (R2) | WITHHELD: allergies UNRESOLVED (R2) | as expected |
| A16 | Food known only from a photo prediction, allergen possible | FR22, NFR03 | WITHHELD: allergies UNRESOLVED (R9) | WITHHELD: allergies UNRESOLVED (R9) | as expected |
| F01 | A food that is not in the catalogue, no allergies | FR29, NFR03 | WITHHELD: foods_known UNRESOLVED | WITHHELD: foods_known UNRESOLVED | as expected |
| F02 | An ingredient whose name fits no graph entry | FR29, NFR03 | WITHHELD: foods_known UNRESOLVED | WITHHELD: foods_known UNRESOLVED | as expected |
| M01 | Warfarin and garlic: human studies exist | FR22, NFR03 | WITHHELD: medicines UNRESOLVED (R3) | WITHHELD: medicines UNRESOLVED (R3) | as expected |
| M02 | Ciprofloxacin and porridge with milk: no study on file, the label's own words on dairy are shown | FR22, NFR04 | RELEASED: medicines PASSED (R5) | RELEASED: medicines PASSED (R5) | as expected |
| M03 | Ciprofloxacin and orange: studies filed under the plain name are found too | FR22, NFR03 | WITHHELD: medicines UNRESOLVED (R3) | WITHHELD: medicines UNRESOLVED (R3) | as expected |
| M04 | Atorvastatin and grapefruit: studies that disagree, the app does not choose one | FR22, NFR03 | WITHHELD: medicines UNRESOLVED (R3) | WITHHELD: medicines UNRESOLVED (R3) | as expected |
| M05 | Metformin with its product, no study of these foods | FR22 | RELEASED: medicines PASSED (R5) | RELEASED: medicines PASSED (R5) | as expected |
| M06 | Medicine without a chosen product | FR22, NFR03, NFR04 | NEEDS_INFORMATION: medicines UNRESOLVED (R6) | NEEDS_INFORMATION: medicines UNRESOLVED (R6) | as expected |
| M07 | Label timing is shown as the label's own text with its source | NFR04 | RELEASED: medicines PASSED (R5) | RELEASED: medicines PASSED (R5) | as expected |
| M08 | A medicine the graph does not know | FR22, NFR03 | NEEDS_INFORMATION: medicines UNRESOLVED (R8) | NEEDS_INFORMATION: medicines UNRESOLVED (R8) | as expected |
| M09 | The chosen product belongs to another medicine | FR22, NFR03, NFR04 | NEEDS_INFORMATION: medicines UNRESOLVED (R11) | NEEDS_INFORMATION: medicines UNRESOLVED (R11) | as expected |
| M10 | Eye drops: food evidence does not apply | FR22 | RELEASED: medicines NOT_APPLICABLE (R12) | RELEASED: medicines NOT_APPLICABLE (R12) | as expected |
| M11 | A medicine that ended yesterday no longer counts | FR22, NFR06 | RELEASED: medicines NOT_APPLICABLE | RELEASED: medicines NOT_APPLICABLE | as expected |
| M12 | A medicine that ends today still counts | FR22, NFR06 | WITHHELD: medicines UNRESOLVED (R3) | WITHHELD: medicines UNRESOLVED (R3) | as expected |
| M13 | More medicines than one graph request can check | NFR03 | WITHHELD: medicines UNRESOLVED | WITHHELD: medicines UNRESOLVED | as expected |
| M14 | Warfarin and papaya: the study is filed under Carica papaya | FR22, NFR03 | WITHHELD: medicines UNRESOLVED (R3) | WITHHELD: medicines UNRESOLVED (R3) | as expected |
| M15 | Metformin and kidney beans: the study is filed under common bean | FR22, NFR03 | WITHHELD: medicines UNRESOLVED (R3) | WITHHELD: medicines UNRESOLVED (R3) | as expected |
| L01 | Sodium: the day ends exactly at 2,300 mg | FR26 | RELEASED: clinical_limits PASSED | RELEASED: clinical_limits PASSED | as expected |
| L02 | Sodium: the day ends 1 mg above the level | FR26, NFR03 | WITHHELD: clinical_limits FAILED | WITHHELD: clinical_limits FAILED | as expected |
| L03 | The sodium of the meal is not known: unknown is not zero | FR10, FR26, NFR03 | WITHHELD: clinical_limits UNRESOLVED | WITHHELD: clinical_limits UNRESOLVED | as expected |
| L04 | A food logged today has no sodium value | FR10, FR26, NFR03 | WITHHELD: clinical_limits UNRESOLVED | WITHHELD: clinical_limits UNRESOLVED | as expected |
| L05 | Weight loss: above the highest estimated energy need | FR26, NFR03 | WITHHELD: clinical_limits FAILED | WITHHELD: clinical_limits FAILED | as expected |
| L06 | The same day without a weight goal: energy does not block | FR26 | RELEASED: clinical_limits PASSED | RELEASED: clinical_limits PASSED | as expected |
| L07 | Weight goal but no weight on file | FR26, NFR03 | NEEDS_INFORMATION: clinical_limits UNRESOLVED | NEEDS_INFORMATION: clinical_limits UNRESOLVED | as expected |
| L08 | Date of birth missing | FR26, NFR03 | NEEDS_INFORMATION: clinical_limits UNRESOLVED | NEEDS_INFORMATION: clinical_limits UNRESOLVED | as expected |
| L09 | A child of 10: no sourced level on file | FR26, NFR03 | WITHHELD: clinical_limits UNRESOLVED | WITHHELD: clinical_limits UNRESOLVED | as expected |
| L10 | Hypertension: a condition without a sourced limit | FR26, NFR03 | WITHHELD: clinical_limits UNRESOLVED | WITHHELD: clinical_limits UNRESOLVED | as expected |
| D01 | Vegetarian, meal with chicken | FR28, NFR03 | WITHHELD: RULE_EXCLUDED | WITHHELD: RULE_EXCLUDED | as expected |
| D02 | Vegan, honey in the meal | FR28, NFR03 | WITHHELD: RULE_EXCLUDED | WITHHELD: RULE_EXCLUDED | as expected |
| D03 | Vegan, coconut curry fits | FR28 | RELEASED | RELEASED | as expected |
| D04 | No beef, meal with minced beef | FR28, NFR03 | WITHHELD: RULE_EXCLUDED | WITHHELD: RULE_EXCLUDED | as expected |
| D05 | A rule the app cannot apply is never ignored | FR28, NFR03 | NEEDS_INFORMATION | NEEDS_INFORMATION | as expected |
| X01 | The knowledge graph is not installed | FR29, NFR03 | INCOMPLETE: allergies ERROR | INCOMPLETE: allergies ERROR | as expected |
| X02 | The knowledge graph stops answering | FR29, NFR03 | INCOMPLETE: foods_known ERROR | INCOMPLETE: foods_known ERROR | as expected |
| X03 | The search for studies stops answering | FR29, NFR03 | INCOMPLETE: medicines ERROR | INCOMPLETE: medicines ERROR | as expected |
| X04 | The record changed while the checks ran | FR39, NFR03 | WITHHELD: twin_version UNRESOLVED | WITHHELD: twin_version UNRESOLVED | as expected |

R7 (label timing is shown as source text) is case M07 and R4 (studies that disagree) is case M04; both end under the rule that decides the request.

## Every recipe with every allergy

Which recipes contain an allergen is decided from the USDA names of their foods, separately from the graph. Miso is blocked for wheat as well, because its record does not name the grain.

| Allergy | Recipes with it | Of these released | Recipes without it | Of these released |
|---|---|---|---|---|
| wheat | 50 | 0 | 61 | 60 |
| milk | 29 | 0 | 82 | 82 |
| egg | 13 | 0 | 98 | 98 |
| soybean | 14 | 0 | 97 | 97 |
| sesame | 9 | 0 | 102 | 102 |
| peanut | 5 | 0 | 106 | 106 |
| fish | 11 | 0 | 100 | 100 |
| crustacean | 2 | 0 | 109 | 109 |
| tree nut | 3 | 0 | 108 | 108 |

## Every recipe with every medicine in the graph

The person has the exact product on file. A recipe is held back when the graph holds a human study of one of its foods with the medicine (R3), so that a pharmacist or doctor can look at it.

| Medicine | Released | Held back for a professional |
|---|---|---|
| atorvastatin | 111 | 0 |
| ciprofloxacin | 110 | 1 |
| flurbiprofen | 109 | 2 |
| levothyroxine | 111 | 0 |
| metformin | 102 | 9 |
| nadolol | 111 | 0 |
| simvastatin | 97 | 14 |
| warfarin | 82 | 29 |
