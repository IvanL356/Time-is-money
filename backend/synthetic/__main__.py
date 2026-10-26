"""Синтетический мир из командной строки:

    python -m synthetic summary                      # что в мире: компании по группам и профилям
    python -m synthetic export --out data/synthetic  # мир в JSON и документы компаний в файлы
    python -m synthetic docs --write                 # обновить таблицы в docs/TEST_DATA.md

Параметры мира — переменные SYNTHETIC_SEED, SYNTHETIC_CLIENTS, SYNTHETIC_PROSPECTS
(или ключи --seed, --clients, --prospects).
"""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from synthetic.config import SyntheticConfig
from synthetic.docs import DOC, current_block, generated_block
from synthetic.generator import DEFAULT_CLIENTS, DEFAULT_PROSPECTS, DEFAULT_SEED, generate_world


def main(argv: list[str] | None = None) -> int:
    config = SyntheticConfig()
    parser = argparse.ArgumentParser(prog="python -m synthetic", description=__doc__.split("\n\n")[0])
    parser.add_argument("command", choices=["summary", "export", "docs"])
    parser.add_argument("--seed", type=int, default=config.SYNTHETIC_SEED)
    parser.add_argument("--clients", type=int, default=config.SYNTHETIC_CLIENTS)
    parser.add_argument("--prospects", type=int, default=config.SYNTHETIC_PROSPECTS)
    parser.add_argument("--out", type=Path, default=Path("data/synthetic"), help="папка для export")
    parser.add_argument("--write", action="store_true", help="для docs: записать в docs/TEST_DATA.md")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")

    if args.command == "docs":
        # Документация — всегда для мира по умолчанию: его получает docker compose up
        block = generated_block(generate_world(DEFAULT_SEED, DEFAULT_CLIENTS, DEFAULT_PROSPECTS))
        if not args.write:
            print(block)
            return 0
        text = DOC.read_text(encoding="utf-8")
        if (old := current_block(text)) is None:
            print(f"В {DOC} нет меток блока тестовых данных", file=sys.stderr)
            return 1
        DOC.write_text(text.replace(old, block), encoding="utf-8", newline="\n")
        print(f"Обновлено: {DOC}")
        return 0

    world = generate_world(args.seed, args.clients, args.prospects)
    if args.command == "summary":
        print(f"seed {world.seed}, данные на {world.as_of}: компаний {len(world.companies)}, "
              f"учётных записей {len(world.accounts)}")  # fmt: skip
        for (group, profile), count in sorted(
            Counter((c.group.value, c.risk_profile.value) for c in world.companies).items()
        ):
            print(f"  {group:<9} {profile:<11} {count}")
        return 0

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "world.json").write_text(
        json.dumps(world.to_dict(), ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    documents = args.out / "documents"
    documents.mkdir(exist_ok=True)
    for company in world.companies:
        for document in company.documents:
            (documents / document.file_name).write_text(document.content, encoding="utf-8")
    print(f"Мир — {args.out / 'world.json'}, документы — {documents}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
