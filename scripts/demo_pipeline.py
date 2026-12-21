"""Показ для защиты: как вопрос проходит конвейер агента на живом примере, и метрики классификатора.

Запуск:
    python scripts/demo_pipeline.py                      # готовый пример: диалог «Что приготовить?» → «а без яиц?»
    python scripts/demo_pipeline.py "Как убрать накипь в чайнике?" "а без уксуса?"
    python scripts/demo_pipeline.py --stock egg milk flour --metrics "Что приготовить?" "а без яиц?"

Вопросы задаются подряд в одной сессии, поэтому уточнения («а без яиц?») работают как в чате.
--stock кладёт продукты в «Мои запасы» временной копии базы (настоящая БД и журнал не трогаются).
--metrics печатает точность классификатора темы: на каждом вопросе по очереди (он убирается из учёбы),
по темам (precision, recall, F1), матрицу ошибок и результат на контрольном наборе.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from granny.config import load_settings
from granny.core.agent import DEFAULT_TRAIN_PATHS, INTENT_NAMES, Agent
from granny.core.evaluation import load_control_set, run_control_set
from granny.core.nlu.classifier import (
    KNOWLEDGE_ALPHA,
    load_knowledge_samples,
    load_samples,
)
from granny.core.nlu.normalizer import TextNormalizer
from granny.db.loader import seed_database
from granny.db.repository import Repository

DEFAULT_QUESTIONS = ("Что приготовить?", "а без яиц?", "а быстрее?")
DEFAULT_STOCK = ("egg", "milk", "flour", "sugar", "salt", "sunflower_oil")
LINE = "─" * 78


def show_question(agent: Agent, question: str, session_id: str, step: int) -> None:
    normalizer = agent.normalizer
    lemmas = normalizer.normalize(question)
    answer = agent.ask(question, session_id)
    explain = answer.explain
    print(f"\n{'═' * 78}\nВОПРОС {step}: {question}\n{'═' * 78}")

    print("\n[1] Нормализация: слова приведены к начальной форме, служебные убраны")
    print(f"    {lemmas}")

    print("\n[2] Безопасность: опасные и медицинские маркеры из config.json")
    if explain["domain"] in ("danger", "medical"):
        print(f"    СРАБОТАЛ маркер «{explain.get('matched_marker')}» → отказ, до карточек не доходим")
    else:
        print("    маркеров нет, вопрос бытовой")

    if explain["domain"] == "household":
        print("\n[3] Контекст диалога (AI-10)")
        if explain.get("clarify"):
            print("    это уточнение, а предыдущего вопроса нет → прошу задать вопрос целиком")
        elif explain["followup"]:
            print("    это уточнение к прошлому вопросу: тема и продукты взяты оттуда")
        else:
            print("    новый вопрос: тема началась заново")

        print("\n[4] Сущности и ограничения")
        print(f"    нашёл: {', '.join(explain['entities']) or '—'}")
        print(f"    фильтры диалога: {explain['filters'] or '—'}")

        if answer.intent:
            clf = agent._classifier
            print("\n[5] Тема вопроса (наивный Байес → ключевые слова → контекст диалога)")
            if clf is not None and not explain["followup"]:
                probs = clf.probabilities(lemmas)
                for label, p in sorted(probs.items(), key=lambda kv: -kv[1]):
                    print(f"    {label:<9} {p:6.1%} {'█' * round(p * 30)}")
            print(
                f"    итог: {INTENT_NAMES.get(answer.intent, answer.intent)}, "
                f"уверенность {answer.confidence:.0%}, способ: {explain['via']} "
                f"(порог {explain['thresholds']['intent_confidence']})"
            )

        print("\n[6] Поиск и решение (кандидаты, замены, совместимость)")
        if explain["candidates"]:
            for c in explain["candidates"]:
                print(f"    {c['id']:<8} {c['score']:>5}  {c['title']}")
        else:
            print(f"    кандидатов нет (порог релевантности {explain['thresholds']['relevance']})")
        for sub in answer.substitutions:
            print(f"    замена #{sub['id']}: {sub['from_name']} → {sub['to_name']}; {sub['ratio']}; {sub['conditions']}")
        for conflict in answer.conflicts:
            print(f"    совместимость #{conflict['rule_id']} ({conflict['severity']}): {conflict['reason']}")
        if answer.missing:
            print("    не хватает: " + ", ".join(m["name"] for m in answer.missing))

    print("\n[7] Почему такой ответ?")
    for reason in explain["reasons"]:
        print(f"    • {reason}")

    print(f"\n[8] Ответ (источник: {answer.source})\n{LINE}")
    print(answer.text)
    print(LINE)


def show_metrics(agent: Agent) -> None:
    from eval_intent import accuracy, leave_one_out, print_report

    normalizer = TextNormalizer()
    samples = load_samples([p for p in DEFAULT_TRAIN_PATHS if p.exists()], normalizer)
    extra = load_knowledge_samples(load_settings().knowledge_dir, normalizer)
    labels = sorted({label for _, label in samples})
    matrix = leave_one_out(samples, extra, KNOWLEDGE_ALPHA)
    print(f"\n{'═' * 78}\nМЕТРИКИ КЛАССИФИКАТОРА ТЕМЫ\n{'═' * 78}")
    print(f"Вопросов в наборе: {len(samples)}; карточек базы добавлено к учёбе: {len(extra)}")
    print(f"Accuracy (каждый вопрос предсказан моделью, которая его не видела): {accuracy(matrix):.1%}\n")
    print_report(matrix, labels)

    cases = load_control_set(ROOT / "data" / "nlu" / "control.json")
    report = run_control_set(agent, cases)
    print(f"\nКонтрольный набор (вопросы, которых нет в обучении): {report.total}")
    print(f"  тема угадана:          {report.intent_accuracy:.1%}")
    print(f"  тип ответа верный:     {report.source_accuracy:.1%}")
    print(f"  нужная карточка нашлась: {report.card_hit_rate:.1%}")
    print(f"  повторяемость:         {report.reproducibility:.1%}")
    print(f"  время ответа p95:      {report.p95_seconds:.3f} с (по ТЗ не больше 2 с)")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("questions", nargs="*", help="вопросы подряд в одной сессии")
    parser.add_argument("--stock", nargs="*", default=None, metavar="ID", help="id продуктов для «Моих запасов»")
    parser.add_argument("--metrics", action="store_true", help="после показа напечатать метрики классификатора")
    args = parser.parse_args()
    questions = args.questions or list(DEFAULT_QUESTIONS)
    stock = DEFAULT_STOCK if args.stock is None and not args.questions else (args.stock or ())

    settings = load_settings()
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "demo.db"
        seed_database(db, ROOT / "granny" / "db" / "schema.sql", settings.knowledge_dir, ROOT / "data" / "SOURCES.md")
        repo = Repository(db)
        for product in stock:
            repo.add_inventory("product", product)
        agent = Agent(replace(settings, db_path=db), repo)
        if stock:
            print(f"Мои запасы: {', '.join(stock)}")
        for step, question in enumerate(questions, 1):
            show_question(agent, question, "demo", step)
        if args.metrics:
            show_metrics(agent)
    return 0


if __name__ == "__main__":
    sys.exit(main())
