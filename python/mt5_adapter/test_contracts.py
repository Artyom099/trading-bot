import json
import unittest
from functools import cached_property
from pathlib import Path
from types import UnionType
from typing import (
    TYPE_CHECKING,
    ClassVar,
    Literal,
    NotRequired,
    Protocol,
    TypeGuard,
    cast,
    get_args,
    get_origin,
    get_type_hints,
    is_typeddict,
)

if TYPE_CHECKING:
    from python.mt5_adapter import contracts
else:
    import contracts


class _TypedDictClass(Protocol):
    __required_keys__: ClassVar[frozenset[str]]


def _is_typed_dict(annotation: object) -> TypeGuard[type[_TypedDictClass]]:
    return is_typeddict(annotation)


class ContractTests(unittest.TestCase):
    @cached_property
    def examples(self) -> dict[str, dict[str, object]]:
        root = Path(__file__).resolve().parents[2]
        return cast(
            dict[str, dict[str, object]],
            json.loads((root / "docs/features/1-breakeven-after-tp1/examples.json").read_text()),
        )

    def assert_shape(self, value: object, annotation: object) -> None:
        """Проверяет типовую модель на согласованных примерах, не валидатор API."""
        origin = get_origin(annotation)
        arguments = get_args(annotation)
        if origin is NotRequired:
            self.assert_shape(value, arguments[0])
        elif origin is Literal:
            self.assertIn(value, arguments)
        elif origin is UnionType:
            for candidate in arguments:
                try:
                    self.assert_shape(value, candidate)
                    return
                except AssertionError:
                    continue
            self.fail(f"{value!r} does not match {annotation}")
        elif _is_typed_dict(annotation):
            assert isinstance(value, dict)
            mapping = cast(dict[str, object], value)
            self.assertTrue(annotation.__required_keys__ <= mapping.keys())
            hints = get_type_hints(annotation, include_extras=True)
            self.assertTrue(mapping.keys() <= hints.keys())
            for key, item in mapping.items():
                self.assert_shape(item, hints[key])
        elif origin is list:
            assert isinstance(value, list)
            for item in cast(list[object], value):
                self.assert_shape(item, arguments[0])
        elif annotation is float:
            self.assertIn(type(value), (int, float))
        else:
            self.assertIs(type(value), annotation)

    def test_shared_contract_examples(self) -> None:
        models = {
            "health": contracts.HealthResponse,
            "open_order": contracts.OrderResponse,
            "positions": contracts.PositionsResponse,
            "period_deals": contracts.DealsResponse,
            "position_deals": contracts.PositionDealsResponse,
            "change_sl": contracts.ChangeSLRequest,
            "change_sl_error": contracts.ErrorResponse,
            "operation_pending": contracts.OperationResponse,
            "operation_succeeded": contracts.OperationResponse,
            "operation_failed": contracts.OperationResponse,
            "operation_unknown": contracts.OperationResponse,
            "operation_not_found": contracts.ErrorResponse,
        }
        self.assertEqual(self.examples.keys(), models.keys())
        for name, model in models.items():
            with self.subTest(name=name):
                self.assert_shape(self.examples[name], model)

    def test_opening_complete_is_required_only_for_position_history(self) -> None:
        self.assertNotIn("opening_complete", contracts.DealsResponse.__required_keys__)
        self.assertNotIn("opening_complete", self.examples["period_deals"])
        for value in (True, False, None):
            with self.subTest(value=value):
                response = dict[str, object](self.examples["position_deals"], opening_complete=value)
                self.assert_shape(response, contracts.PositionDealsResponse)
                self.assertIs(json.loads(json.dumps(response))["opening_complete"], value)

    def test_shared_examples_match_specification(self) -> None:
        import re

        root = Path(__file__).resolve().parents[2]
        specification = (root / "docs/features/1-breakeven-after-tp1/task-description.md").read_text()
        blocks = re.findall(r"```json\n([\s\S]*?)\n```", specification)
        self.assertEqual(list(self.examples.values()), [json.loads(block) for block in blocks])


if __name__ == "__main__":
    unittest.main()
