from typing import Annotated

from fastapi import Depends, Header

from app.modules.applications.domain.errors import VersionMismatch


def expected_version(
    if_match: Annotated[
        str | None,
        Header(
            alias="If-Match",
            description="Версия заявки из ETag ответа: так изменение не затрёт чужую правку",
            examples=['"3"'],
        ),
    ] = None,
) -> int | None:
    """If-Match: "3" (или W/"3", или 3) → 3. Без заголовка — проверки версии нет."""
    if if_match is None:
        return None
    value = if_match.strip().removeprefix("W/").strip('"')
    if not value.isdigit():
        raise VersionMismatch('Заголовок If-Match — номер версии заявки, например "3"')
    return int(value)


ExpectedVersion = Annotated[int | None, Depends(expected_version)]
