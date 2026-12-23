from decimal import Decimal
from typing import Any

from sqlalchemy import String
from sqlalchemy.engine import Dialect
from sqlalchemy.types import TypeDecorator


class DecimalString(TypeDecorator[Decimal]):
    impl = String(64)
    cache_ok = True

    def process_bind_param(
        self, value: Decimal | None, dialect: Dialect
    ) -> str | None:
        if value is None:
            return None
        return str(value)

    def process_result_value(
        self, value: Any, dialect: Dialect
    ) -> Decimal | None:
        if value is None:
            return None
        return Decimal(value)
