"""Knowledge graph access for the checks (IKnowledgeEvidenceService): facts, sources and the Cypher actually run."""

import re
from collections.abc import Mapping, Sequence
from typing import Any

from app.kg.bridge import KnowledgeGraph
from app.safety.checks import Ingredient

_NAME_QUERY = (
    "MATCH (a:Alias)-[:FOOD_ALIAS]->(n:Food) WHERE a.key IN $keys AND starts_with(n.kind,$prefix) "
    "RETURN DISTINCT n.id AS id, a.key AS key"
)

# Studies the graph files under the botanical or pharmacy name of an everyday food. Only exact identities: papaya is
# Carica papaya, these beans are Phaseolus vulgaris, and Semen Juglandis is the walnut kernel.
_STUDY_NAMES = {
    "papaya": "Carica papaya",
    "walnut": "Semen Juglandis",
    "kidney bean": "Common bean",
    "black bean": "Common bean",
    "black turtle bean": "Common bean",
    "pinto bean": "Common bean",
    "white bean": "Common bean",
}


def same_food_names(item: Ingredient) -> dict[str, str]:
    """Exact names of this food to search studies by, normalised -> shown. "Orange" also gives "
    ""oranges"; never fuzzy."""
    from common import normalize  # type: ignore[import-not-found]

    out: dict[str, str] = {}
    for raw in (item.name, item.kg or "", *item.names):
        base = re.sub(r"\(.*?\)", "", raw).split(",")[0].strip()
        if base and not base.startswith(("FOODON_", "DDID")):
            for variant in (base, base + "s", base[:-1] if base.endswith("s") else base):
                out.setdefault(normalize(variant), item.name)
                if other := _STUDY_NAMES.get(variant.casefold()):
                    out.setdefault(normalize(other), item.name)
    return out


class KnowledgeEvidence:
    """Asks the read-only graph. Any failure is returned as an error text; the checks turn it into ERROR."""

    def __init__(self, kg: KnowledgeGraph) -> None:
        self.kg = kg

    @property
    def version(self) -> dict[str, Any]:
        return {"created_on": self.kg.manifest.get("created_on"), "available": self.kg.ok}

    def ask(self, payload: Mapping[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
        if not self.kg.ok:
            return None, "The knowledge graph is not available, so this could not be checked."
        try:
            return self.kg.check_meal(dict(payload)), None
        except Exception as exc:  # a graph failure is never a result
            return None, f"The knowledge graph did not answer ({type(exc).__name__})."

    def name_studies(
        self, items: Sequence[Ingredient], meds: Sequence[Mapping[str, Any]]
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Human studies filed under a food's plain name.

        The graph looks studies up by name only when it is asked by name. A catalogue food is stored by its exact graph
        id, so without this step "orange" + ciprofloxacin would report no study although the graph holds four.
        """
        oral = [m for m in meds if (m.get("route") or "unknown") in ("oral", "unknown")]
        if not oral:
            return [], []
        names = {k: shown for it in items for k, shown in same_food_names(it).items()}

        def run() -> list[dict[str, Any]]:
            found = []
            for row in self.kg.graph.query(_NAME_QUERY, {"keys": sorted(names), "prefix": "DDID:"}):
                for m in oral:
                    pair = self.kg.graph.pair(row["id"], m["name"], m.get("route") or "unknown")
                    if pair["status"] in ("HUMAN_STUDY_EVIDENCE_FOUND", "QUALITY_REVIEW_REQUIRED"):
                        found.append({**pair, "label": names[row["key"]]})
            return found

        out, trace = self.kg.traced(run)
        return list(out), trace
