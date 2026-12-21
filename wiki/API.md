# API

Префикс `/api`, JSON UTF-8. Интерактивная документация: `/docs`.

| Метод | Маршрут | Назначение |
|---|---|---|
| GET | `/api/health` | состояние сервера и базы |
| POST | `/api/ask` | вопрос агенту |
| POST | `/api/session/reset` | очистить диалог |
| GET | `/api/tips`, `/api/tips/{id}` | советы |
| GET | `/api/recipes/suggest`, `/api/recipes/{id}` | подбор и карточка рецепта |
| GET/POST/DELETE | `/api/inventory` | «Мои запасы» |
| GET/POST/DELETE | `/api/favorites` | избранное |
| GET | `/api/history` | история вопросов |
| GET | `/api/stats` | статистика |
| GET | `/api/reports/session.csv` | CSV-отчёт |

## POST /api/ask

```json
{"question": "а без яиц?", "session_id": "demo"}
```

`question` до 500 символов; `session_id` 1–64 символа (по умолчанию `default`).

Ответ (сокращённо):

```json
{
  "source": "base",
  "text": "Блины на молоке. Вместо яйца используем банан (#SUB-003). …",
  "cards": [{"id": "RCP-002", "title": "Блины на молоке"}],
  "intent": "recipes",
  "confidence": 0.77,
  "warnings": [],
  "entities": [],
  "constraints": {"exclude": ["egg"], "allergens": [], "missing": [], "terms": []},
  "substitutions": [{"id": "SUB-003", "from_name": "Яйцо", "to_name": "Банан"}],
  "conflicts": [],
  "explain": {"followup": true, "via": "context", "filters": {"exclude": ["Яйцо"]}, "reasons": ["…"]},
  "session_id": "demo"
}
```

| `source` | Когда |
|---|---|
| `base` | найдена карточка |
| `unknown` | нет карточки, ловушка или нужно уточнение |
| `refusal_danger` / `refusal_medical` | отказ |

Без загруженной базы — `503`. Полное описание и остальные маршруты: `api.md` в репозитории.
