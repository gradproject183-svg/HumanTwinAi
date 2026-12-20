"""Photo-model evaluation (INC-03 task 7, NFR12): run each adapter on a labelled photo set and report precision,
recall per food, failures, latency p50/p95 and cost, with every photo in the denominator.

A photo set is a folder with the photos and a `ground_truth.csv`:

    file,foods,grams,dish,source,licence
    koshari_01.jpg,rice;macaroni;lentils;tomato sauce;fried onion,,Koshari,team (Rawan),own photo
    dish_1556572657.png,chicken;rice;broccoli,120;150;80,,Nutrition5k,CC BY 4.0

`foods` and `grams` are separated by ";" (grams optional, same order). An optional `synonyms.csv` (name,means) tells
the scorer that two names are the same food (e.g. "baladi bread,pita bread").

    uv run python -m app.analyzer.evaluate --photos DIR --adapters ollama:qwen3.5:9b,ollama:qwen2.5vl:7b
        [--timeout 30] [--min-grams 10] [--per-source N] [--name NAME]
    (photo sets: app.analyzer.datasets)

Matching is per photo and one-to-one, closest pairs first: the same name after normalising (case, punctuation, plural
"s") or a synonym; else every food word of one name inside the other ("chicken" ~ "grilled chicken"); else a shared
food word ("penne pasta" ~ "pasta with cherry tomatoes"), where descriptive words (boiled, green, ...) do not count
and a few food families are joined (bun ~ bread, cod ~ fish). A dish needs one of the first two levels.
Failures (timeout, unavailable, error) are counted: all their foods are missed.
"""

import argparse
import csv
import io
import json
import random
import statistics
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from PIL import Image

from app.analyzer.adapters import get_analyzer
from app.analyzer.base import NOT_FOOD, PROMPT_VERSION
from app.core.config import REPO_ROOT
from app.nutrition.names import normalize_name

# Groq list prices for qwen/qwen3.8-27b, USD per million tokens (console.groq.com/docs/models, read 2026-12-18)
PRICES = {"groq": (0.80, 4.00)}
N5K = "https://storage.googleapis.com/nutrition5k_dataset/nutrition5k_dataset"
UA = {"User-Agent": "humantwin-evaluation/1.0"}


def _key(name: str) -> str:
    words = [
        w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in normalize_name(name).split()
    ]
    return " ".join(words)


@dataclass
class Truth:
    file: str
    foods: list[str]
    grams: list[float | None]
    dish: str = ""
    source: str = ""
    licence: str = ""


@dataclass
class Row:
    file: str
    adapter: str
    outcome: str
    latency_ms: int | None
    truth: list[str]
    predicted: list[str]
    matched: list[tuple[str, str]] = field(default_factory=list)
    missed: list[str] = field(default_factory=list)
    extra: list[str] = field(default_factory=list)
    gram_errors: list[float] = field(default_factory=list)  # |estimate - truth| for matched foods with both
    usage: dict[str, int] = field(default_factory=dict)
    source: str = ""
    dish_truth: str = ""
    dish_predicted: str | None = None
    dish_hit: bool | None = None  # None when the photo has no dish label


def load_set(folder: Path, min_grams: float = 0) -> tuple[list[Truth], dict[str, set[str]]]:
    truths = []
    with (folder / "ground_truth.csv").open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            foods = [f.strip() for f in (r.get("foods") or "").split(";") if f.strip()]
            raw = [g.strip() for g in (r.get("grams") or "").split(";")] if r.get("grams") else []
            grams: list[float | None] = [float(g) if g else None for g in raw] + [None] * (len(foods) - len(raw))
            keep = [i for i, g in enumerate(grams[: len(foods)]) if g is None or g >= min_grams]
            truths.append(
                Truth(r["file"], [foods[i] for i in keep], [grams[i] for i in keep],
                      r.get("dish", ""), r.get("source", ""), r.get("licence", ""))
            )  # fmt: skip
    synonyms: dict[str, set[str]] = {}
    syn = folder / "synonyms.csv"
    if syn.exists():
        with syn.open(encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                synonyms.setdefault(_key(r["name"]), set()).add(_key(r["means"]))
    return truths, synonyms


# Words that describe, not identify, a food: a shared "boiled" or "green" does not make two foods the same.
GENERIC = frozenset(
    "with and in of on a an the fresh mixed boiled baked grilled fried roasted steamed cooked raw sliced slice "
    "chopped diced mashed small large piece plain homemade white green red yellow orange black brown dark light "
    "sauce dressing side bowl plate cup glass".split()
)
# Food families: a specific word counts as its family word too (bun -> bread, cod -> fish, penne -> pasta).
FAMILY = {
    **dict.fromkeys("bun roll baguette toast pita flatbread loaf breadstick crouton".split(), "bread"),
    **dict.fromkeys("cod mackerel salmon tuna hake tilapia sardine trout seabass sole plaice pollock".split(), "fish"),
    **dict.fromkeys("penne fusilli spaghetti macaroni farfalle rigatoni tagliatelle linguine noodle".split(), "pasta"),
    **dict.fromkeys("courgette zucchini".split(), "zucchini"),
    **dict.fromkeys("yoghurt yogurt".split(), "yogurt"),
    **dict.fromkeys("fries potato".split(), "potato"),
    **dict.fromkeys("patty burger".split(), "burger"),
}


def _words(key: str) -> set[str]:
    return {FAMILY.get(w, w) for w in key.split() if w not in GENERIC}


def match_level(a: str, b: str, synonyms: dict[str, set[str]]) -> int:
    """3 same name or synonym; 2 one name's words all inside the other's; 1 a shared food word; 0 different."""
    ka, kb = _key(a), _key(b)
    if ka == kb or (synonyms.get(ka, set()) | {ka}) & (synonyms.get(kb, set()) | {kb}):
        return 3
    wa, wb = _words(ka), _words(kb)
    if not wa or not wb:
        return 0
    if wa <= wb or wb <= wa:
        return 2
    return 1 if wa & wb else 0


def _same(a: str, b: str, synonyms: dict[str, set[str]]) -> bool:
    """Same dish: a name or synonym match, or one name inside the other (a shared word alone is not enough)."""
    return match_level(a, b, synonyms) >= 2


def score(
    truth: Truth, predicted: list[tuple[str, float | None]], synonyms: dict[str, set[str]], dish: str | None = None
) -> Row:
    """Foods one-to-one (when the truth lists foods): the closest pairs first (match_level 3, then 2, then 1). The
    dish (when the truth names one): the model's dish name or one of its food names must match it."""
    row = Row(truth.file, "", "ok", None, truth.foods, [p for p, _ in predicted], source=truth.source)
    if truth.dish:
        row.dish_truth, row.dish_predicted = truth.dish, dish
        names = ([dish] if dish else []) + [p for p, _ in predicted]
        row.dish_hit = any(_same(n, truth.dish, synonyms) for n in names)
    pairs = sorted(
        ((match_level(name, t, synonyms), -pi, -ti) for pi, (name, _) in enumerate(predicted)
         for ti, t in enumerate(truth.foods)),
        reverse=True,
    )  # fmt: skip
    used_p: set[int] = set()
    used_t: set[int] = set()
    found: dict[int, int] = {}
    for level, npi, nti in pairs:
        pi, ti = -npi, -nti
        if level == 0 or pi in used_p or ti in used_t:
            continue
        used_p.add(pi)
        used_t.add(ti)
        found[pi] = ti
    for pi, (name, est) in enumerate(predicted):
        if pi not in found:
            row.extra.append(name)
            continue
        ti = found[pi]
        row.matched.append((truth.foods[ti], name))
        g = truth.grams[ti] if ti < len(truth.grams) else None
        if est is not None and g is not None:
            row.gram_errors.append(abs(est - g))
    row.missed = [t for ti, t in enumerate(truth.foods) if ti not in used_t]
    return row


def _photo_bytes(path: Path) -> bytes:
    """JPEG bytes as the app would upload them (PNG photos are converted, ≤ 1600 px)."""
    with Image.open(path) as im:
        rgb = im.convert("RGB")
        rgb.thumbnail((1600, 1600))
        buf = io.BytesIO()
        rgb.save(buf, "JPEG", quality=85)
        return buf.getvalue()


def sample(truths: list[Truth], per_source: int | None, seed: int = 7) -> list[Truth]:
    """At most `per_source` photos from each source, picked at random with a fixed seed (repeatable)."""
    if not per_source:
        return truths
    out: list[Truth] = []
    for src in sorted({t.source for t in truths}):
        group = [t for t in truths if t.source == src]
        rng = random.Random(f"{seed}-{src}")  # noqa: S311 - a repeatable sample per source, not security
        out += sorted(rng.sample(group, min(per_source, len(group))), key=lambda t: t.file)
    return out


def _checkpoint(path: Path | None) -> dict[str, dict[str, Any]]:
    if not path or not path.exists():
        return {}
    done = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        done[r["file"]] = r
    return done


def run(
    folder: Path,
    adapters: list[str],
    timeout_s: float,
    min_grams: float,
    per_source: int | None = None,
    work: Path | None = None,
) -> dict[str, Any]:
    """Run every adapter on every photo. With `work`, each result is saved as it arrives and a rerun resumes."""
    truths, synonyms = load_set(folder, min_grams)
    truths = sample(truths, per_source)
    rows: list[Row] = []
    models: dict[str, dict[str, Any]] = {}
    for name in adapters:
        a = get_analyzer(name)
        if a is None:
            raise SystemExit(f"Unknown adapter: {name}")
        ready, why = a.ready()
        models[name] = {"model_id": a.model_id, "ready": ready, "note": why}
        ckpt = work / f"{name.replace(':', '_').replace('/', '_')}.jsonl" if work else None
        done = _checkpoint(ckpt)
        for t in truths:
            if t.file in done:  # raw model answer saved earlier: re-score it (scoring rules may have changed)
                d = done[t.file]
                preds = [(p["name"], p["grams"]) for p in d["predictions"] if p["name"] not in NOT_FOOD]
                outcome, latency, usage, version, dish = (
                    d["outcome"],
                    d["latency_ms"],
                    d["usage"],
                    d["version"],
                    d["dish"],
                )
            else:
                r = a.analyze(_photo_bytes(folder / t.file), timeout_s)
                preds = [(p.name, p.grams) for p in r.predictions]
                outcome, latency, usage, version, dish = r.outcome, r.latency_ms, r.usage, r.model_version, r.dish
                if ckpt:
                    found = [{"name": n, "grams": g} for n, g in preds]
                    rec = {"file": t.file, "outcome": outcome, "latency_ms": latency, "usage": usage,
                           "version": version, "dish": dish, "predictions": found}  # fmt: skip
                    with ckpt.open("a", encoding="utf-8") as fh:
                        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            row = score(t, preds, synonyms, dish)
            row.adapter, row.outcome, row.latency_ms, row.usage = name, outcome, latency, usage
            models[name]["model_version"] = version or models[name].get("model_version")
            rows.append(row)
            print(f"{name:7} {t.file:32} {outcome:12} {latency or 0:>7} ms  "
                  f"{len(row.matched)}/{len(t.foods)} found, {len(row.extra)} extra", file=sys.stderr)  # fmt: skip
    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "photo_set": str(folder.name),
        "photos": len(truths),
        "prompt_version": PROMPT_VERSION,
        "timeout_s": timeout_s,
        "min_grams": min_grams,
        "sources": sorted({f"{t.source} ({t.licence})" for t in truths}),
        "models": models,
        "summary": {name: summarise([r for r in rows if r.adapter == name], name) for name in adapters},
        "by_source": {
            name: {
                src: summarise([r for r in rows if r.adapter == name and r.source == src], name)
                for src in sorted({t.source for t in truths})
            }
            for name in adapters
        },
        "per_food": {name: per_food([r for r in rows if r.adapter == name]) for name in adapters},
        "rows": [asdict(r) for r in rows],
    }


def _pct(values: list[int], q: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    return float(s[min(len(s) - 1, round(q * (len(s) - 1)))])


def summarise(rows: list[Row], adapter: str) -> dict[str, Any]:
    food_rows = [r for r in rows if r.truth]  # photos labelled with a food list (a dish-only label scores the dish)
    tp = sum(len(r.matched) for r in food_rows)
    fp = sum(len(r.extra) for r in food_rows)
    fn = sum(len(r.missed) for r in food_rows)
    dish_rows = [r for r in rows if r.dish_hit is not None]
    lat = [r.latency_ms for r in rows if r.latency_ms is not None]
    failures = [r for r in rows if r.outcome not in ("ok", "no_food")]
    tokens_in = sum(r.usage.get("prompt_tokens", 0) for r in rows)
    tokens_out = sum(r.usage.get("completion_tokens", 0) for r in rows)
    price = PRICES.get(adapter)
    cost = (tokens_in * price[0] + tokens_out * price[1]) / 1e6 if price else 0.0
    errors = [e for r in rows for e in r.gram_errors]
    return {
        "photos": len(rows),
        "failures": len(failures),
        "failure_kinds": {k: sum(r.outcome == k for r in failures) for k in sorted({r.outcome for r in failures})},
        "foods_in_truth": tp + fn,
        "found": tp,
        "extra": fp,
        "precision": round(tp / (tp + fp), 3) if tp + fp else None,
        "recall": round(tp / (tp + fn), 3) if tp + fn else None,
        "f1": round(2 * tp / (2 * tp + fp + fn), 3) if tp + fp + fn else None,
        "food_photos": len(food_rows),
        "dish_photos": len(dish_rows),
        "dish_accuracy": round(sum(bool(r.dish_hit) for r in dish_rows) / len(dish_rows), 3) if dish_rows else None,
        "latency_p50_ms": _pct(lat, 0.5),
        "latency_p95_ms": _pct(lat, 0.95),
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "cost_usd": round(cost, 4),
        "cost_per_photo_usd": round(cost / len(rows), 5) if rows else None,
        "grams_mae": round(statistics.mean(errors), 1) if errors else None,
        "grams_compared": len(errors),
    }


def per_food(rows: list[Row]) -> list[dict[str, Any]]:
    """Recall for each ground-truth food (how often it was found) and precision of each predicted name."""
    rows = [r for r in rows if r.truth]
    seen: dict[str, list[int]] = {}
    for r in rows:
        for t, _ in r.matched:
            seen.setdefault(_key(t), [0, 0])[0] += 1
        for t in r.missed:
            seen.setdefault(_key(t), [0, 0])[1] += 1
    said: dict[str, list[int]] = {}
    for r in rows:
        for _, p in r.matched:
            said.setdefault(_key(p), [0, 0])[0] += 1
        for p in r.extra:
            said.setdefault(_key(p), [0, 0])[1] += 1
    out: list[dict[str, Any]] = [
        {"food": k, "in_photos": f + m, "found": f, "recall": round(f / (f + m), 2)} for k, (f, m) in seen.items()
    ]
    out.sort(key=lambda x: (-x["in_photos"], x["food"]))
    for x in out:
        s = said.get(x["food"])
        x["predicted"] = sum(s) if s else 0
        x["precision"] = round(s[0] / sum(s), 2) if s and sum(s) else None
    return out


def _cell(v: Any, unit: str = "") -> str:
    return "n/a" if v is None else f"{v}{unit}"


def markdown(rep: dict[str, Any]) -> str:
    header = [
        "| Model | Photos | Failures | F1 | Precision | Recall | Dish accuracy | Grams error | p50 | p95 |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    lines = [
        f"# Photo-model evaluation ({rep['generated_at']})",
        "",
        f"Photo set `{rep['photo_set']}`: **{rep['photos']} photos**, every one counted for every model (a failure "
        f"counts as all its foods missed). Prompt {rep['prompt_version']}; time limit {rep['timeout_s']:.0f} s per "
        "photo"
        + (f"; ingredients under {rep['min_grams']:g} g left out of the truth" if rep["min_grams"] else "")
        + ".",
        "Sources: " + "; ".join(rep["sources"]) + ".",
        "",
        "**F1, precision, recall:** foods named, on photos labelled with a food list. **Dish accuracy:** photos "
        "labelled only with a dish name, counted right when the model's dish or one of its foods matches it. "
        "**Grams error:** mean absolute error over matched foods that have weighed grams.",
        "",
        *header,
    ]

    def fails(s: dict[str, Any]) -> str:
        kinds = ", ".join(f"{v} {k}" for k, v in s["failure_kinds"].items())
        return f"{s['failures']} ({kinds})" if kinds else str(s["failures"])

    def line(label: str, s: dict[str, Any]) -> str:
        return (
            f"| {label} | {s['photos']} | {fails(s)} | {_cell(s['f1'])} | {_cell(s['precision'])} | "
            f"{_cell(s['recall'])} | {_cell(s['dish_accuracy'])} ({s['dish_photos']}) | "
            f"{_cell(s['grams_mae'], ' g')} ({s['grams_compared']}) | "
            f"{(s['latency_p50_ms'] or 0) / 1000:.1f} s | {(s['latency_p95_ms'] or 0) / 1000:.1f} s |"
        )

    for name, s in rep["summary"].items():
        lines.append(line(f"`{rep['models'][name]['model_id']}` ({name.split(':')[0]})", s))
    lines += ["", "## By source", "", *header]
    for name, by in rep.get("by_source", {}).items():
        for src, s in by.items():
            lines.append(line(f"`{rep['models'][name]['model_id']}` · {src}", s))
    for name, foods in rep["per_food"].items():
        lines += ["", f"## Most common foods: {rep['models'][name]['model_id']}", ""]
        lines += ["| Food (truth) | In photos | Found | Recall | Predicted | Precision |", "|---|---|---|---|---|---|"]
        lines += [
            f"| {x['food']} | {x['in_photos']} | {x['found']} | {x['recall']} | {x['predicted']} | {x['precision']} |"
            for x in foods[:30]
        ]
    failed = [r for r in rep["rows"] if r["outcome"] not in ("ok", "no_food")]
    lines += ["", f"## Failed photos ({len(failed)})", "", "| Model | Photo | Outcome | Time |", "|---|---|---|---|"]
    lines += [
        f"| {r['adapter']} | {r['file']} | {r['outcome']} | {(r['latency_ms'] or 0) / 1000:.1f} s |" for r in failed
    ]
    lines += ["", "Every photo's result (foods found, missed, extra; dish) is in the JSON file next to this report."]
    return "\n".join(lines) + "\n"


def fetch_nutrition5k(out: Path, count: int) -> None:
    """Download `count` overhead dish photos and their ingredient lists from Nutrition5k (CC BY 4.0, Thames et al.,
    CVPR 2021). Dishes are taken in file order, skipping ones whose photo is missing; nothing else is downloaded."""
    out.mkdir(parents=True, exist_ok=True)
    meta = httpx.get(f"{N5K}/metadata/dish_metadata_cafe1.csv", headers=UA, timeout=60)
    meta.raise_for_status()
    rows: list[tuple[str, list[str], list[str]]] = []
    for line in meta.text.splitlines():
        parts = line.split(",")
        if not parts[0].startswith("dish_"):
            continue
        # each ingredient is a block that starts with its id (ingr_…), then name, grams, …
        starts = [i for i, x in enumerate(parts) if x.startswith("ingr_") and i + 2 < len(parts)]
        foods, grams = [parts[i + 1] for i in starts], [parts[i + 2] for i in starts]
        if 2 <= len(foods) <= 8:
            rows.append((parts[0], foods, grams))
    written: list[tuple[str, list[str], list[str]]] = []
    skipped = 0
    for dish, foods, grams in rows:
        if len(written) >= count:
            break
        r = httpx.get(f"{N5K}/imagery/realsense_overhead/{dish}/rgb.png", headers=UA, timeout=60)
        if r.status_code != 200:
            skipped += 1  # some dishes have no overhead photo
            continue
        data = r.content
        (out / f"{dish}.png").write_bytes(data)
        written.append((dish, foods, grams))
        time.sleep(0.2)
    with (out / "ground_truth.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["file", "foods", "grams", "dish", "source", "licence"])
        for dish, foods, grams in written:
            w.writerow([f"{dish}.png", ";".join(foods), ";".join(f"{float(g):.0f}" for g in grams), "",
                        "Nutrition5k (Thames et al., CVPR 2021)", "CC BY 4.0"])  # fmt: skip
    print(f"{len(written)} Nutrition5k photos in {out} ({skipped} dishes without an overhead photo skipped)")


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["fetch-nutrition5k"]:
        p = argparse.ArgumentParser(prog="evaluate fetch-nutrition5k")
        p.add_argument("--out", type=Path, required=True)
        p.add_argument("--count", type=int, default=25)
        a = p.parse_args(argv[1:])
        fetch_nutrition5k(a.out, a.count)
        return
    p = argparse.ArgumentParser(prog="evaluate", description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--photos", type=Path, required=True, help="folder with the photos and ground_truth.csv")
    p.add_argument("--adapters", default="ollama", help="comma list; ollama:MODEL picks a local model")
    p.add_argument("--timeout", type=float, default=30.0, help="seconds per photo (NFR02: 30)")
    p.add_argument("--min-grams", type=float, default=0.0, help="leave out ingredients lighter than this")
    p.add_argument("--out", type=Path, default=REPO_ROOT / "docs" / "evaluation")
    p.add_argument("--per-source", type=int, default=None, help="random sample of at most N photos per source")
    p.add_argument("--name", default=None, help="report name (default: the photo folder's name)")
    a = p.parse_args(argv)
    stem = f"analyzer_{a.name or a.photos.name}"
    work = a.photos / "runs" / stem  # raw answers, so an interrupted run resumes (kept with the photos, not in git)
    work.mkdir(parents=True, exist_ok=True)
    adapters = [x.strip() for x in a.adapters.split(",") if x.strip()]
    rep = run(a.photos, adapters, a.timeout, a.min_grams, a.per_source, work)
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / f"{stem}.json").write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    (a.out / f"{stem}.md").write_text(markdown(rep), encoding="utf-8")
    print(markdown(rep).split("\n## Most common foods")[0])
    print(f"Written: {a.out / stem}.md and .json")


if __name__ == "__main__":
    main()
