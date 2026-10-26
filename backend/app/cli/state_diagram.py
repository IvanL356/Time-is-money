"""Диаграмма и таблица переходов заявки для документации — из правил машины состояний:

    python -m app.cli.state_diagram            # печатает блок для docs/STATE_MACHINE.md
    python -m app.cli.state_diagram --write    # обновляет блок в docs/STATE_MACHINE.md

Блок стоит между метками BEGIN_MARK и END_MARK; тест сверяет его с кодом.
"""

import argparse
import sys
from pathlib import Path

from app.modules.applications.domain.constants import ACTION_TITLES, ACTOR_TITLES, Actor, ApplicationStatus
from app.modules.applications.domain.state_machine import mermaid_diagram, transitions
from app.modules.applications.domain.statuses import STATUS_INFO

DOC = Path(__file__).resolve().parents[2] / "docs" / "STATE_MACHINE.md"
BEGIN_MARK = "<!-- state-machine:begin (python -m app.cli.state_diagram --write) -->"
END_MARK = "<!-- state-machine:end -->"


def transitions_table() -> str:
    rows = ["| Откуда | Действие | Кто | Куда |", "|---|---|---|---|"]
    for source, target, action, actors in transitions():
        who = ", ".join(ACTOR_TITLES[actor] for actor in Actor if actor in actors)
        rows.append(
            f"| {STATUS_INFO[source].title} (`{source}`) | {ACTION_TITLES[action]} (`{action}`) "
            f"| {who} | {STATUS_INFO[target].title} (`{target}`) |"
        )
    return "\n".join(rows)


def statuses_table() -> str:
    rows = ["| Статус | Что происходит | Что делать клиенту |", "|---|---|---|"]
    for status in ApplicationStatus:
        info = STATUS_INFO[status]
        rows.append(f"| **{info.title}** (`{status}`) | {info.description} | {info.next_step} |")
    return "\n".join(rows)


def generated_block() -> str:
    return "\n".join(
        [
            BEGIN_MARK,
            "",
            "```mermaid",
            mermaid_diagram(),
            "```",
            "",
            "### Все переходы",
            "",
            transitions_table(),
            "",
            "### Статусы для клиента",
            "",
            statuses_table(),
            "",
            END_MARK,
        ]
    )


def current_block(text: str) -> str | None:
    start, end = text.find(BEGIN_MARK), text.find(END_MARK)
    if start == -1 or end == -1:
        return None
    return text[start : end + len(END_MARK)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli.state_diagram", description=__doc__.split("\n\n")[0]
    )
    parser.add_argument("--write", action="store_true", help="обновить блок в docs/STATE_MACHINE.md")
    args = parser.parse_args(argv)
    block = generated_block()
    if not args.write:
        sys.stdout.reconfigure(encoding="utf-8")
        print(block)
        return 0
    text = DOC.read_text(encoding="utf-8")
    old = current_block(text)
    if old is None:
        print(f"В {DOC} нет меток {BEGIN_MARK} … {END_MARK}", file=sys.stderr)
        return 1
    DOC.write_text(text.replace(old, block), encoding="utf-8", newline="\n")
    print(f"Обновлено: {DOC}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
