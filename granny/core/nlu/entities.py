"""Поиск сущностей в вопросе и ограничений («без X», «аллергия на X», «нет X»).

Синонимы приводятся к id справочников (products, cleaning_agents, surfaces).
Ограничения живут только в памяти сессии и не сохраняются на диск.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

HAVE_RE = re.compile(r"(?:у меня есть|есть только|у меня только|имеется|в наличии)\s+([^.?!;]+)")
NOT_EAT_RE = re.compile(r"\bне (?:ем|ела|ем|ест|употребляю|люблю)\s+([^.?!;]+)")

# лемма-триггер -> вид ограничения
TRIGGERS: dict[str, str] = {
    "без": "exclude", "кроме": "exclude", "исключить": "exclude", "исключая": "exclude",
    "аллергия": "allergy", "аллергик": "allergy", "аллергический": "allergy",
    "непереносимость": "allergy",
    "нет": "missing", "закончиться": "missing", "кончиться": "missing",
}


@dataclass(frozen=True)
class Entity:
    id: str
    kind: str  # product, agent, surface
    name: str
    allergens: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, str]:
        return {"id": self.id, "kind": self.kind, "name": self.name}


@dataclass
class Constraints:
    """Ограничения пользователя в рамках сессии."""

    exclude: set[str] = field(default_factory=set)    # id продуктов и средств
    allergens: set[str] = field(default_factory=set)  # коды аллергенов
    missing: set[str] = field(default_factory=set)    # чего нет дома (id)
    have: set[str] = field(default_factory=set)       # что есть дома по словам пользователя (id)
    terms: set[str] = field(default_factory=set)      # неизвестные слова: «без глютен»

    def is_empty(self) -> bool:
        return not (self.exclude or self.allergens or self.missing or self.have or self.terms)

    def merge(self, other: Constraints) -> None:
        self.exclude |= other.exclude
        self.allergens |= other.allergens
        self.missing |= other.missing
        self.have |= other.have
        self.terms |= other.terms

    def as_dict(self) -> dict[str, list[str]]:
        return {
            "exclude": sorted(self.exclude), "allergens": sorted(self.allergens),
            "missing": sorted(self.missing), "have": sorted(self.have), "terms": sorted(self.terms),
        }


@dataclass
class Extraction:
    entities: list[Entity]   # упомянутые сущности, не попавшие под ограничение
    constraints: Constraints
    health: bool = False     # в вопросе сказано про аллергию: на диск текст не пишем


class EntityExtractor:
    """Ищет в лемматизированном вопросе названия и синонимы из справочников."""

    def __init__(self, entities: list[dict[str, Any]], normalizer: Any) -> None:
        self._normalizer = normalizer
        self._index: dict[tuple[str, ...], list[Entity]] = {}
        self.by_id: dict[str, Entity] = {}
        for raw in entities:
            entity = Entity(raw["id"], raw["kind"], raw["name"], tuple(raw.get("allergens", ())))
            self.by_id[entity.id] = entity
            for phrase in [raw["name"], *raw.get("synonyms", [])]:
                key = tuple(normalizer.normalize(phrase))
                if key and entity not in self._index.setdefault(key, []):
                    self._index[key].append(entity)
        self._max_len = max((len(k) for k in self._index), default=1)
        self.known_lemmas: frozenset[str] = frozenset(w for key in self._index for w in key)

    def _split(self, lemmas: list[str]) -> list[Entity | str]:
        """Заменяет самые длинные совпадения со справочником на Entity."""
        items: list[Entity | str] = []
        i = 0
        while i < len(lemmas):
            for size in range(min(self._max_len, len(lemmas) - i), 0, -1):
                matched = self._index.get(tuple(lemmas[i : i + size]))
                if matched:
                    items.extend(matched)  # «уксус» может быть и продуктом, и средством
                    i += size
                    break
            else:
                items.append(lemmas[i])
                i += 1
        return items

    def lemmas_of(self, entity_ids: set[str]) -> set[str]:
        """Леммы названий и синонимов сущностей (чтобы не искать карточки по исключённому слову)."""
        result: set[str] = set()
        for key, entities in self._index.items():
            if any(e.id in entity_ids for e in entities):
                result.update(key)
        return result

    def _ids_in(self, fragment: str) -> list[str]:
        """id всех сущностей из куска текста (для «у меня есть …» и «не ем …»)."""
        ids: list[str] = []
        for item in self._split(self._normalizer.normalize(fragment)):
            if isinstance(item, Entity) and item.id not in ids:
                ids.append(item.id)
        return ids

    def extract(self, text: str) -> Extraction:
        items = self._split(self._normalizer.normalize(text))
        constraints = Constraints()
        lowered = text.lower().replace("ё", "е")
        for match in HAVE_RE.finditer(lowered):
            constraints.have.update(self._ids_in(match.group(1)))
        for match in NOT_EAT_RE.finditer(lowered):
            for entity_id in self._ids_in(match.group(1)):
                constraints.exclude.add(entity_id)
                constraints.allergens.update(self.by_id[entity_id].allergens)
        wanted: list[Entity] = []
        consumed: set[int] = set()
        health = False
        i = 0
        while i < len(items):
            item = items[i]
            kind = TRIGGERS.get(item) if isinstance(item, str) else None
            if kind is None:
                i += 1
                continue
            health = health or kind == "allergy"
            j = i + 1
            taken: list[Entity] = []
            while j < len(items) and isinstance(items[j], Entity):
                taken.append(items[j])  # type: ignore[arg-type]
                consumed.add(j)
                j += 1
            if taken:
                for entity in taken:
                    if kind == "missing":
                        constraints.missing.add(entity.id)
                    else:
                        constraints.exclude.add(entity.id)
                    if kind == "allergy":
                        constraints.allergens.update(entity.allergens)
            elif kind != "missing" and j < len(items):
                word = items[j]
                if isinstance(word, str) and word not in TRIGGERS and not word.isdigit():
                    constraints.terms.add(word)
                    j += 1
            i = j
        seen: set[str] = set()
        for index, item in enumerate(items):
            if isinstance(item, Entity) and index not in consumed and item.id not in seen:
                seen.add(item.id)
                wanted.append(item)
        return Extraction(wanted, constraints, health)
