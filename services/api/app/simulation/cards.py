"""What every simulation shows about its model: name, version, sources, who it was made for, how it handles doubt."""

from typing import Any

NAP = "https://nap.nationalacademies.org/resource/26818/DRIs_for_Energy_Highlights.pdf"
APPENDIX = "https://www.niddk.nih.gov/-/media/Files/BWP/Hall_Lancet_Web_Appendix.pdf"

CARDS: dict[str, dict[str, Any]] = {
    "day_effect": {
        "model_id": "day-totals",
        "model_version": "1.0.0",
        "name": "Day totals against the Dietary Reference Intakes",
        "what": "Adds up the nutrients of the day's logged meals with one meal or the other. It is arithmetic on food "
        "records, not a forecast.",
        "population": "People aged 14 and over who are not pregnant or breastfeeding: the reference values on file are "
        "for them.",
        "references": [
            {"name": "USDA FoodData Central (nutrients per 100 g)", "url": "https://fdc.nal.usda.gov/"},
            {
                "name": "Dietary Reference Intakes tables (U.S. National Academies, as published by Health Canada)",
                "url": "https://www.canada.ca/en/health-canada/services/food-nutrition/healthy-eating/"
                "dietary-reference-intakes/tables.html",
            },
        ],
        "uncertainty": "The sums are exact for the grams given. Doubt comes from the grams, from foods matched to the "
        "nearest record, and from missing values, which are marked and never counted as zero.",
    },
    "weight_trajectory": {
        "model_id": "hall-adult",
        "model_version": "1.0.0",
        "name": "NIH dynamic adult body-weight model (Hall et al.)",
        "what": "Estimates how body weight responds when daily energy changes and then stays changed. As weight "
        "changes, the body's energy use changes too, and the model follows that.",
        "population": "Adults of 18 and over who are not pregnant or breastfeeding.",
        "references": [
            {
                "name": "Hall KD et al. Quantification of the effect of energy imbalance on bodyweight. Lancet 2011; "
                "378:826-837",
                "url": "https://pubmed.ncbi.nlm.nih.gov/21872751/",
            },
            {"name": "The model's equations (web appendix, NIDDK)", "url": APPENDIX},
            {
                "name": "Chow CC, Hall KD. The dynamics of human body weight change. PLoS Comput Biol 2008;4:e1000045",
                "url": "https://doi.org/10.1371/journal.pcbi.1000045",
            },
            {
                "name": "R package bw 1.0.0 (reference implementation this code is tested against)",
                "url": "https://github.com/INSP-RH/bw",
            },
        ],
        "uncertainty": "The model is run again with 10% more and 10% less food than assumed, an activity level 0.1 "
        "higher and lower, and the meal's energy 10% higher and lower. The band covers every result. These steps were "
        "chosen for this app; the band is not a measured confidence interval, and people respond differently.",
    },
    "glycemic_load": {
        "model_id": "glycemic-load",
        "model_version": "1.0.0",
        "name": "Glycemic load from the 2021 international tables",
        "what": "Glycemic index x available carbohydrate (g) / 100 for each food, then added up for the meal.",
        "population": "The index values were measured in healthy adults of 18 to 65 with normal glucose tolerance, one "
        "food at a time.",
        "references": [
            {
                "name": "Atkinson FS et al. International tables of glycemic index and glycemic load values 2021. "
                "Am J Clin Nutr 2021;114:1625-1632",
                "url": "https://doi.org/10.1093/ajcn/nqab233",
            },
            {
                "name": "Glycemic load cut-offs: Linus Pauling Institute, Oregon State University",
                "url": "https://lpi.oregonstate.edu/mic/food-beverages/glycemic-index-glycemic-load",
            },
        ],
        "uncertainty": "The range uses the lowest and highest index tested for that food. Population average from GI "
        "tables; your personal response can differ. Fat, protein and eating foods together are not counted.",
    },
}


def card(kind: str) -> dict[str, Any]:
    return CARDS[kind]
