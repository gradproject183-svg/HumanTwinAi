# Salt in the catalogue's recipes

Written by `python -m app.catalogue.salt report` from `data/catalogue/salt_plan.csv`, `salt_basis.csv` and `meals.yaml`. The method is in `services/api/app/catalogue/salt.py`.

**These are estimates and no person has reviewed them.** The measured dishes are Lebanese, one sample per region, and differ up to about four times between regions. No laboratory values for Egyptian dishes were found. Most USDA "with salt" values are calculated with a fixed rate, not measured.

## Amount per meal

Sodium is for the whole meal. The daily level in the safety check is 2,300 mg.

| Meal | Salt added | Sodium before | Sodium now | Basis |
|---|---|---|---|---|
| Chicken salad with peanut dressing | 0.0 g | 116 mg | 116 mg | no salt added |
| Chicken, rice and vegetables | 3.1 g | 143 mg | 1,344 mg | usda_rice, usda_mixed_veg, usda_rate |
| Chicken, lentils and vegetables | 2.6 g | 144 mg | 1,152 mg | usda_lentils, usda_mixed_veg, usda_rate |
| Eggs, bread and salad | 1.3 g | 469 mg | 973 mg | fattoush, usda_rate |
| Koshari | 3.2 g | 18 mg | 1,258 mg | usda_rice, usda_pasta, usda_lentils, usda_chickpeas, usda_tomato_sauce |
| Ful medames with bread | 2.8 g | 265 mg | 1,350 mg | ful |
| Ta'meya sandwich | 0.8 g | 537 mg | 847 mg | falafel |
| Molokhia with chicken and rice | 4.7 g | 113 mg | 1,935 mg | molokhia, usda_rice |
| Mahshi kousa (stuffed zucchini) | 4.1 g | 16 mg | 1,605 mg | kousa_mahshi |
| Fatta with beef | 2.8 g | 292 mg | 1,377 mg | usda_rice, usda_tomato_sauce, usda_rate |
| Shakshuka with bread | 2.2 g | 437 mg | 1,290 mg | usda_rate |
| Kofta with rice and salad | 3.6 g | 103 mg | 1,499 mg | kofta, usda_rice, fattoush |
| Lentil soup with bread | 1.6 g | 196 mg | 816 mg | usda_lentils, usda_rate |
| Salata baladi | 1.8 g | 11 mg | 709 mg | fattoush |
| Baba ghanoug with bread | 1.6 g | 278 mg | 898 mg | baba_ghanoug |
| Bamya (okra stew) with rice | 4.9 g | 77 mg | 1,976 mg | bamya, usda_rice |
| Chicken shawarma plate | 1.6 g | 391 mg | 1,011 mg | shawarma_chicken |
| Hummus plate with bread and vegetables | 0.2 g | 498 mg | 576 mg | hummus |
| Oatmeal with milk and banana | 0.0 g | 90 mg | 90 mg | no salt added |
| Yogurt with apple and almonds | 0.0 g | 80 mg | 80 mg | no salt added |
| Tuna salad | 2.1 g | 77 mg | 891 mg | usda_tuna, fattoush |
| Grilled chicken with baked potato and salad | 2.6 g | 143 mg | 1,150 mg | fattoush, usda_rate |
| Beef and vegetable stew with rice | 4.1 g | 142 mg | 1,731 mg | usda_rice, usda_tomato_sauce, usda_rate |
| Pasta with tomato sauce and parmesan | 2.1 g | 287 mg | 1,100 mg | usda_pasta, usda_tomato_sauce |
| Vegetable omelette with bread | 1.3 g | 463 mg | 967 mg | usda_rate |
| Fruit plate | 0.0 g | 2 mg | 2 mg | no salt added |
| Peanut butter toast with banana | 0.0 g | 277 mg | 277 mg | no salt added |
| Rice with vegetables and yogurt | 2.4 g | 100 mg | 1,030 mg | usda_rice, usda_mixed_veg |
| Garlic shrimp with rice | 2.2 g | 137 mg | 989 mg | usda_rice, usda_rate |
| Salmon with vegetables | 1.8 g | 144 mg | 842 mg | usda_mixed_veg, usda_rate |
| Porridge with blueberries | 0.0 g | 90 mg | 90 mg | no salt added |
| Greek yogurt with strawberries and walnuts | 0.0 g | 72 mg | 72 mg | no salt added |
| Chia pudding with mango | 0.0 g | 92 mg | 92 mg | no salt added |
| Avocado and egg toast | 0.7 g | 385 mg | 657 mg | usda_rate |
| Cottage cheese with pear and pumpkin seeds | 0.0 g | 465 mg | 465 mg | no salt added |
| Peanut butter oats with banana | 0.0 g | 11 mg | 11 mg | no salt added |
| Apple with almonds | 0.0 g | 2 mg | 2 mg | no salt added |
| Turkey and avocado sandwich | 0.5 g | 466 mg | 660 mg | usda_rate |
| Chicken and vegetable soup with bread | 1.8 g | 373 mg | 1,070 mg | usda_rate, usda_potato |
| Tomato soup with cheese toast | 1.8 g | 496 mg | 1,193 mg | usda_rate |
| Roast turkey with sweet potato and green beans | 2.6 g | 210 mg | 1,218 mg | usda_rate, usda_sweet_potato, usda_green_beans |
| Baked cod with potatoes and peas | 2.7 g | 130 mg | 1,177 mg | usda_rate, usda_potato, usda_peas |
| Quinoa and chickpea bowl | 3.2 g | 29 mg | 1,269 mg | usda_rate, usda_chickpeas, fattoush |
| Two-bean chilli with rice | 4.4 g | 31 mg | 1,736 mg | usda_kidney_beans, usda_black_beans, usda_rate, usda_rice |
| Spinach and mushroom omelette with toast | 1.5 g | 384 mg | 965 mg | usda_rate, usda_spinach |
| Lentil bolognese | 3.5 g | 43 mg | 1,399 mg | usda_pasta, usda_lentils, usda_tomato_sauce, usda_rate |
| Beef bolognese | 2.9 g | 280 mg | 1,404 mg | usda_pasta, usda_rate, usda_tomato_sauce |
| Mozzarella, tomato and basil sandwich | 0.0 g | 795 mg | 795 mg | no salt added |
| Minestrone | 2.9 g | 84 mg | 1,208 mg | usda_white_beans, usda_pasta, usda_zucchini, usda_rate |
| Chicken, tomato and basil pasta | 2.1 g | 92 mg | 906 mg | usda_pasta, usda_rate |
| Tuna and white bean salad | 2.1 g | 61 mg | 875 mg | usda_tuna, usda_white_beans, fattoush |
| Pasta with ricotta and spinach | 1.2 g | 152 mg | 617 mg | usda_pasta, usda_spinach |
| Mushroom barley risotto | 2.0 g | 283 mg | 1,058 mg | usda_rate |
| Greek salad with bread | 0.0 g | 917 mg | 917 mg | no salt added |
| Chicken souvlaki with rice | 3.1 g | 122 mg | 1,323 mg | usda_rate, usda_rice, fattoush |
| Baked salmon with asparagus and potatoes | 2.6 g | 105 mg | 1,113 mg | usda_rate, usda_asparagus, usda_potato |
| Ratatouille with couscous | 3.8 g | 31 mg | 1,504 mg | usda_eggplant, usda_zucchini, usda_rate |
| Potato and pepper frittata | 1.9 g | 195 mg | 932 mg | usda_rate, usda_potato |
| Bulgur bowl with roast vegetables and tahini | 2.5 g | 36 mg | 1,005 mg | usda_rate, usda_chickpeas, usda_eggplant |
| Tabbouleh with chickpeas | 3.0 g | 42 mg | 1,205 mg | usda_rate, usda_chickpeas, fattoush |
| Mujaddara (lentils and rice) with yogurt | 2.5 g | 34 mg | 1,003 mg | usda_lentils, usda_rice, usda_rate |
| Dal with rice | 3.2 g | 13 mg | 1,254 mg | usda_lentils, usda_rice, usda_rate |
| Chana masala with roti | 2.1 g | 355 mg | 1,169 mg | usda_chickpeas, usda_rate |
| Rajma (kidney bean curry) with rice | 3.5 g | 18 mg | 1,375 mg | usda_kidney_beans, usda_rate, usda_rice |
| Chicken curry with rice | 3.0 g | 126 mg | 1,288 mg | usda_rate, usda_rice |
| Aloo gobi with roti | 2.0 g | 363 mg | 1,138 mg | usda_potato, usda_cauliflower, usda_rate |
| Spinach and chickpea curry with naan | 2.4 g | 497 mg | 1,427 mg | usda_spinach, usda_chickpeas, usda_rate |
| Moong dal khichdi | 2.3 g | 26 mg | 918 mg | usda_rice, usda_mung, usda_rate |
| Egg curry with rice | 3.1 g | 141 mg | 1,342 mg | usda_rate, usda_rice |
| Lamb keema with peas and roti | 1.8 g | 422 mg | 1,119 mg | usda_rate, usda_peas |
| Chicken tikka with naan and cucumber | 1.4 g | 541 mg | 1,084 mg | usda_rate, fattoush |
| Vegetable pulao with raita | 2.5 g | 91 mg | 1,060 mg | usda_rice, usda_mixed_veg |
| Mango lassi | 0.0 g | 105 mg | 105 mg | no salt added |
| Tofu and broccoli stir-fry with rice | 0.0 g | 653 mg | 653 mg | no salt added |
| Chicken and bok choy noodles | 0.0 g | 659 mg | 659 mg | no salt added |
| Beef and broccoli with rice | 0.0 g | 665 mg | 665 mg | no salt added |
| Egg fried rice with peas | 0.0 g | 574 mg | 574 mg | no salt added |
| Steamed cod with ginger and rice | 0.0 g | 594 mg | 594 mg | no salt added |
| Soy and honey salmon with rice | 0.0 g | 662 mg | 662 mg | no salt added |
| Miso soup with tofu, rice and cucumber | 0.0 g | 468 mg | 468 mg | no salt added |
| Soba noodle bowl with edamame | 0.0 g | 515 mg | 515 mg | no salt added |
| Rice bowl with beef, egg and vegetables (bibimbap style) | 0.0 g | 564 mg | 564 mg | no salt added |
| Rice noodle salad with chicken | 0.0 g | 512 mg | 512 mg | no salt added |
| Coconut chicken curry with rice | 3.3 g | 101 mg | 1,380 mg | usda_rate, usda_green_beans, usda_rice |
| Tofu and squash coconut curry with rice | 3.7 g | 71 mg | 1,505 mg | usda_rate, usda_butternut, usda_spinach, usda_rice |
| Stir-fried rice noodles with shrimp | 0.0 g | 658 mg | 658 mg | no salt added |
| Tempeh with green beans and rice | 0.0 g | 377 mg | 377 mg | no salt added |
| Vegetables with tofu, egg and peanut sauce (gado-gado style) | 0.0 g | 383 mg | 383 mg | no salt added |
| Black beans and rice with plantain | 3.4 g | 8 mg | 1,326 mg | usda_black_beans, usda_rice, usda_rate |
| Coconut fish stew with rice (moqueca style) | 3.6 g | 122 mg | 1,517 mg | usda_rate, usda_rice |
| Chicken tacos | 1.2 g | 91 mg | 556 mg | usda_rate |
| Fish tacos with cabbage | 1.0 g | 88 mg | 475 mg | usda_rate |
| Bean and cheese burrito | 1.3 g | 688 mg | 1,192 mg | usda_pinto_beans, usda_rice |
| Chicken burrito bowl | 3.4 g | 90 mg | 1,407 mg | usda_rate, usda_rice, usda_black_beans, usda_corn |
| Eggs with tortillas, beans and tomato (huevos rancheros) | 1.7 g | 162 mg | 821 mg | usda_rate, usda_black_beans |
| Beef picadillo with rice | 3.4 g | 89 mg | 1,407 mg | usda_rate, usda_potato, usda_rice |
| Quinoa and black bean salad | 2.6 g | 21 mg | 1,028 mg | usda_rate, usda_black_beans, usda_corn |
| Roast chicken with potatoes and corn (Peruvian style) | 2.5 g | 114 mg | 1,082 mg | usda_rate, usda_potato, usda_corn, fattoush |
| Lentil and sweet potato stew | 2.2 g | 57 mg | 910 mg | usda_lentils, usda_sweet_potato, usda_rate |
| Papaya, pineapple and mango bowl | 0.0 g | 12 mg | 12 mg | no salt added |
| Jollof rice with chicken | 4.1 g | 99 mg | 1,688 mg | usda_rice, usda_tomato_sauce, usda_rate |
| Black-eyed pea stew with plantain (red red) | 2.6 g | 21 mg | 1,028 mg | usda_black_eyed, usda_rate |
| Peanut and chicken stew with millet | 3.1 g | 134 mg | 1,336 mg | usda_rate, usda_sweet_potato, usda_collards |
| Spiced lentil stew with teff (misir wot) | 2.3 g | 20 mg | 911 mg | usda_lentils, usda_rate |
| Tilapia with greens and yam | 2.7 g | 105 mg | 1,151 mg | usda_rate, usda_collards, usda_yam |
| Chickpea tagine with couscous | 2.9 g | 94 mg | 1,218 mg | usda_chickpeas, usda_rate, usda_sweet_potato |
| Mackerel with beetroot and rye bread | 1.1 g | 522 mg | 948 mg | usda_rate, usda_beets |
| Borscht with beef, sour cream and rye bread | 2.5 g | 441 mg | 1,410 mg | usda_beets, usda_cabbage, usda_rate, usda_potato |
| Buckwheat with mushrooms and onion | 2.1 g | 17 mg | 831 mg | usda_rate |
| Shepherd's pie | 2.6 g | 128 mg | 1,136 mg | usda_rate, usda_potato, usda_peas |
| Split pea soup with rye bread | 1.8 g | 358 mg | 1,056 mg | usda_split_peas, usda_rate |

## Where the levels come from

| Basis | Sodium per 100 g | Range | Source |
|---|---|---|---|
| ful | 494.4 mg | 272 to 960 | Foul moudamas: mean of 5 samples, one per Lebanese governorate (chloride titration). https://www.ncbi.nlm.nih.gov/pmc/articles/PMC7702163/ |
| falafel | 620 mg | 520 to 760 | Falafel: mean of 5 samples, one per Lebanese governorate (chloride titration). https://www.ncbi.nlm.nih.gov/pmc/articles/PMC7702163/ |
| molokhia | 405.6 mg | 280 to 668 | Yakhnet mloukhie: mean of 5 samples, one per Lebanese governorate (chloride titration). https://www.ncbi.nlm.nih.gov/pmc/articles/PMC7702163/ |
| kousa_mahshi | 460.8 mg | 280 to 704 | Koussa mihchi: mean of 5 samples, one per Lebanese governorate (chloride titration). https://www.ncbi.nlm.nih.gov/pmc/articles/PMC7702163/ |
| sayadeya | 460 mg | 320 to 600 | Sayadieh: mean of 5 samples, one per Lebanese governorate (chloride titration). https://www.ncbi.nlm.nih.gov/pmc/articles/PMC7702163/ |
| baba_ghanoug | 346.4 mg | 252 to 480 | Baba ghanouj: mean of 5 samples, one per Lebanese governorate (chloride titration). https://www.ncbi.nlm.nih.gov/pmc/articles/PMC7702163/ |
| moussaka | 451.2 mg | 240 to 760 | Mousaka batinjen: mean of 5 samples, one per Lebanese governorate (chloride titration). https://www.ncbi.nlm.nih.gov/pmc/articles/PMC7702163/ |
| bamya | 400 mg | 280 to 600 | Yakhnet bemieh: mean of 5 samples, one per Lebanese governorate (chloride titration). https://www.ncbi.nlm.nih.gov/pmc/articles/PMC7702163/ |
| hummus | 328 mg | 240 to 400 | Hummus bi tahini: mean of 5 samples, one per Lebanese governorate (chloride titration). https://www.ncbi.nlm.nih.gov/pmc/articles/PMC7702163/ |
| shawarma_chicken | 444.8 mg | 320 to 560 | Shawarma djeij: mean of 5 samples, one per Lebanese governorate (chloride titration). https://www.ncbi.nlm.nih.gov/pmc/articles/PMC7702163/ |
| kofta | 428 mg | 320 to 500 | Kafta w batata, nearest measured dish: mean of 5 samples, one per Lebanese governorate (chloride titration). https://www.ncbi.nlm.nih.gov/pmc/articles/PMC7702163/ |
| fattoush | 292 mg | 120 to 520 | Fattoush, nearest measured salad: mean of 5 samples, one per Lebanese governorate (chloride titration). https://www.ncbi.nlm.nih.gov/pmc/articles/PMC7702163/ |
| usda_rice | 382 mg | not given | White rice, cooked, with salt; SR28 20545, 1 data point. https://fdc.nal.usda.gov/ |
| usda_pasta | 131 mg | not given | Pasta, cooked, with added salt; SR28 20521, mean of 5 data points. https://fdc.nal.usda.gov/ |
| usda_lentils | 238 mg | not given | Lentils, cooked, with salt; SR28 16370, calculated by USDA. https://fdc.nal.usda.gov/ |
| usda_chickpeas | 243 mg | not given | Chickpeas, cooked, with salt; SR28 16357, calculated by USDA. https://fdc.nal.usda.gov/ |
| usda_fava | 241 mg | not given | Broad beans, cooked, with salt; SR28 16353, calculated by USDA. https://fdc.nal.usda.gov/ |
| usda_jute | 247 mg | not given | Jute leaves, cooked, with salt; SR28 11789, calculated by USDA. https://fdc.nal.usda.gov/ |
| usda_mixed_veg | 271 mg | not given | Mixed vegetables, cooked, with salt; SR28 11894, calculated by USDA. https://fdc.nal.usda.gov/ |
| usda_tomato_sauce | 474 mg | not given | Tomato sauce, canned (regular); SR28 11549, mean of 12 data points. https://fdc.nal.usda.gov/ |
| usda_tuna | 247 mg | not given | Tuna, canned in water, drained (regular); SR28 15121, mean of 24 data points. https://fdc.nal.usda.gov/ |
| usda_rate | +236 mg | not given | USDA adds 236 mg of sodium (0.6 g of salt) per 100 g in its calculated "with salt" records; used here for foods with no such record. https://fdc.nal.usda.gov/ |
| usda_potato | 241 mg | not given | Potatoes, boiled, with salt; SR28 11833, calculated by USDA. https://fdc.nal.usda.gov/ |
| usda_sweet_potato | 246 mg | not given | Sweet potato, baked, with salt; SR28 11875, calculated by USDA. https://fdc.nal.usda.gov/ |
| usda_green_beans | 239 mg | not given | Green beans, cooked, with salt; SR28 11723, calculated by USDA. https://fdc.nal.usda.gov/ |
| usda_peas | 239 mg | not given | Green peas, cooked, with salt; SR28 11811, calculated by USDA. https://fdc.nal.usda.gov/ |
| usda_kidney_beans | 238 mg | not given | Kidney beans, cooked, with salt; SR28 16328, calculated by USDA. https://fdc.nal.usda.gov/ |
| usda_black_beans | 237 mg | not given | Black beans, cooked, with salt; SR28 16315, calculated by USDA. https://fdc.nal.usda.gov/ |
| usda_spinach | 306 mg | not given | Spinach, cooked, with salt; SR28 11854, calculated by USDA. https://fdc.nal.usda.gov/ |
| usda_white_beans | 242 mg | not given | White beans, cooked, with salt; SR28 16350, calculated by USDA. https://fdc.nal.usda.gov/ |
| usda_zucchini | 239 mg | not given | Zucchini, cooked, with salt; SR28 11861, calculated by USDA. https://fdc.nal.usda.gov/ |
| usda_asparagus | 240 mg | not given | Asparagus, cooked, with salt; SR28 11705, calculated by USDA. https://fdc.nal.usda.gov/ |
| usda_eggplant | 239 mg | not given | Eggplant, cooked, with salt; SR28 11783, calculated by USDA. https://fdc.nal.usda.gov/ |
| usda_cauliflower | 242 mg | not given | Cauliflower, cooked, with salt; SR28 11761, calculated by USDA. https://fdc.nal.usda.gov/ |
| usda_mung | 238 mg | not given | Mung beans, cooked, with salt; SR28 16381, calculated by USDA. https://fdc.nal.usda.gov/ |
| usda_broccoli | 262 mg | not given | Broccoli, cooked, with salt; SR28 11742, calculated by USDA. https://fdc.nal.usda.gov/ |
| usda_egg_noodles | 165 mg | not given | Egg noodles, cooked, with salt; SR28 20310, 1 data point. https://fdc.nal.usda.gov/ |
| usda_bok_choy | 270 mg | not given | Bok choy, cooked, with salt; SR28 11754, calculated by USDA. https://fdc.nal.usda.gov/ |
| usda_butternut | 240 mg | not given | Butternut squash, baked, with salt; SR28 11866, calculated by USDA. https://fdc.nal.usda.gov/ |
| usda_cabbage | 255 mg | not given | Cabbage, cooked, with salt; SR28 11751, calculated by USDA. https://fdc.nal.usda.gov/ |
| usda_pinto_beans | 238 mg | not given | Pinto beans, cooked, with salt; SR28 16343, calculated by USDA. https://fdc.nal.usda.gov/ |
| usda_corn | 253 mg | not given | Sweetcorn, cooked, with salt; SR28 11770, calculated by USDA. https://fdc.nal.usda.gov/ |
| usda_black_eyed | 240 mg | not given | Black-eyed peas, cooked, with salt; SR28 16363, calculated by USDA. https://fdc.nal.usda.gov/ |
| usda_collards | 252 mg | not given | Collard greens, cooked, with salt; SR28 11768, calculated by USDA. https://fdc.nal.usda.gov/ |
| usda_yam | 244 mg | not given | Yam, cooked, with salt; SR28 11897, calculated by USDA. https://fdc.nal.usda.gov/ |
| usda_beets | 285 mg | not given | Beetroot, cooked, with salt; SR28 11734, calculated by USDA. https://fdc.nal.usda.gov/ |
| usda_split_peas | 238 mg | not given | Split peas, cooked, with salt; SR28 16386, calculated by USDA. https://fdc.nal.usda.gov/ |
