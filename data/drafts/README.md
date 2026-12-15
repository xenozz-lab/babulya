# Черновые справочники (AN-05)

`products.json` (60), `cleaning_agents.json` (20) и `surfaces.json` (10) — первичные перечни.
Все записи имеют `verification_status: draft` и пустой `source_id`, поэтому **не загружаются**
в БД и не проверяются `check_base.py`: они лежат отдельно от `data/knowledge/`.

## Что нужно, чтобы перенести в `data/knowledge/`

| Черновик | Требование загрузчика |
|---|---|
| все файлы | заполнить `source_id` по `SOURCES.md` |
| `cleaning_agents.json` | переименовать в `agents.json`; `agent_type` → `type` из списка: chlorine, acid, ammonia, alcohol, peroxide, alkali, abrasive, enzyme, solvent, drain_cleaner, neutral; `hazards` → `hazard_notes` (строка) |
| `products.json` | добавить `category`; `storage_conditions` → `storage_place`, `shelf_life`, `storage_notes`; подтвердить `allergens` |
| `surfaces.json` | `care_constraints` → `sensitive_to` (типы средств); `source_id` для поверхностей загрузчик не требует |

Замечания:

- «Уксус столовый 9%» есть и в продуктах (`PR-043`), и в средствах (`AG-002`). Поиск сущностей
  в вопросе сопоставляет такую фразу с обеими записями.
- Аллергены у всех продуктов пока пустые: ограничение «аллергия на X» исключает сам продукт,
  но не родственные аллергены.

## Исходное описание от автора

Аллергены, условия хранения, типы и опасности средств и ограничения поверхностей должны быть
подтверждены источниками и этикетками производителей. Не придумывать совместимость.
Вопросы для классификатора лежат в `data/nlu/`; всего нужно ≥300 размеченных и ≥30 контрольных.
