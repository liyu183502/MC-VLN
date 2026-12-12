"""Seeded selection with explicit keyword quotas ahead of theme preferences."""

from collections import defaultdict
from dataclasses import dataclass

from .spec import STYLES, THEMES, LEGACY_TOPOLOGIES


@dataclass
class Pick:
    record: dict
    palette_index: int

    @property
    def prop(self):
        return self.record["worldgen_tier"] == "prop"


def sample(spec, records, rng):
    records = sorted(records, key=lambda r: r["template_id"])
    topology = spec.topology
    if topology == "auto":
        # Keep existing auto requests reproducible, including their random draw order.
        topology = rng.choice(LEGACY_TOPOLOGIES[:2] if spec.building_count < 6 else LEGACY_TOPOLOGIES)
    theme = spec.theme
    if theme == "auto":
        theme = rng.choices(THEMES, weights=(35, 30, 15, 20))[0]
    style = spec.style or rng.choice(STYLES)
    styles = [style]
    if theme == "mixed_style":
        styles.append(rng.choice([s for s in STYLES if s != style]))
    picks = []
    used = defaultdict(list)

    def choose(pool):
        if not pool:
            raise ValueError("template library lacks candidates for requested theme/style")
        def priority(r):
            return (len(used[r["template_id"]]), r["style"] not in styles,
                    r["abandoned"] and theme != "frontier_abandoned")
        best = min(map(priority, pool))
        r = rng.choice([r for r in pool if priority(r) == best])
        history = used[r["template_id"]]
        variants = list(range(r["palette_count"]))
        least = min(history.count(i) for i in variants)
        index = rng.choice([i for i in variants if history.count(i) == least]) if len(variants) > 1 else 0
        history.append(index)
        picks.append(Pick(r, index))
        return r

    quotas = []
    for key, count in sorted(spec.quota.items()):
        if count:
            pool = [r for r in records if key in r["keywords"]]
            if not pool:
                raise ValueError(f"no templates match quota keyword {key!r}")
            quotas.append((len(pool), key, count, pool))
    for _, _, count, pool in sorted(quotas):
        for _ in range(count):
            choose(pool)

    slots = spec.building_count - sum(not p.prop for p in picks)
    core = [r for r in records if r["worldgen_tier"] == "core_building" and r["style"] in styles]
    if slots and theme == "single_style" and topology in ("plaza_hub", "plaza_grid") and not any(
        p.record["subcategory"] == "town_center" for p in picks
    ):
        choose([r for r in core if r["subcategory"] == "town_center"])
        slots -= 1
    if slots and theme == "landmark_expedition":
        landmarks = [r for r in records if r["worldgen_tier"] == "special_landmark"]
        existing = [p for p in picks if p.record in landmarks]
        for _ in range(min(slots, max(0, rng.randint(1, 2) - len(existing)))):
            choose([r for r in landmarks if r["structure_kind"] != "camp_component"])
            slots -= 1
        if any("watchtower" in p.record["keywords"] for p in picks):
            for _ in range(min(slots, rng.randint(1, 2))):
                choose([r for r in landmarks if r["structure_kind"] == "camp_component"])
                slots -= 1
    if theme == "mixed_style":
        present = {p.record["style"] for p in picks if not p.prop}
        for missing in [s for s in styles if s not in present][:slots]:
            choose([r for r in core if r["style"] == missing])
            slots -= 1
    abandoned = [r for r in records if r["worldgen_tier"] == "abandoned_building" and r["style"] == style]
    for _ in range(slots):
        choose(abandoned if theme == "frontier_abandoned" and rng.random() < 0.3 else core)
    props = [r for r in records if r["worldgen_tier"] == "prop" and r["style"] == style]
    for _ in range(min(8, max(2, spec.building_count // 3))):
        choose(props)
    return topology, theme, picks
