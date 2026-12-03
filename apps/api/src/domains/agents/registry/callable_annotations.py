"""Conservative Python argument compatibility after a Pydantic model validates.

JSON schema describes the wire value, not the Python object delivered to a
callable. This proof handles declared nominal types, unions and usual containers;
unknown substitutions refuse rather than infer what a function body will do.
"""

from types import UnionType
from typing import Annotated, Any, Literal, Union, get_args, get_origin


def _plain(annotation: object) -> object:
    while get_origin(annotation) is Annotated:
        annotation = get_args(annotation)[0]
    return annotation


def _literal_types(annotation: object) -> tuple[object, ...]:
    return tuple(type(value) for value in get_args(annotation))


def annotation_accepts(actual: object, expected: object, *, depth: int = 0) -> bool:
    """Prove the model's declared Python values fit the function's annotation."""
    actual, expected = _plain(actual), _plain(expected)
    # Any is an inspected annotation sentinel, not a type assigned to guard data.
    if actual == expected or expected is Any:
        return True
    if actual is Any or depth > 64:
        return False
    origin = get_origin(actual)
    if origin in {UnionType, Union}:
        return all(
            annotation_accepts(value, expected, depth=depth + 1) for value in get_args(actual)
        )
    if get_origin(expected) in {UnionType, Union}:
        return any(
            annotation_accepts(actual, value, depth=depth + 1) for value in get_args(expected)
        )
    if origin is Literal:
        return all(
            annotation_accepts(value, expected, depth=depth + 1) for value in _literal_types(actual)
        )
    if get_origin(expected) is Literal:
        return any(
            annotation_accepts(actual, value, depth=depth + 1) for value in _literal_types(expected)
        )
    return _nominal_accepts(actual, expected, depth)


def _nominal_accepts(actual: object, expected: object, depth: int) -> bool:
    actual_type, expected_type = get_origin(actual) or actual, get_origin(expected) or expected
    if not isinstance(actual_type, type) or not isinstance(expected_type, type):
        return False
    try:
        if not issubclass(actual_type, expected_type):
            return False
    except TypeError:
        return False
    offered, required = get_args(actual), get_args(expected)
    if not required:
        return True
    if actual_type is tuple:
        return _tuple_accepts(offered, required, depth)
    return len(offered) == len(required) and all(
        annotation_accepts(source, target, depth=depth + 1)
        for source, target in zip(offered, required, strict=True)
    )


def _tuple_accepts(actual: tuple[object, ...], expected: tuple[object, ...], depth: int) -> bool:
    offered = actual[:1] if len(actual) == 2 and actual[1] is Ellipsis else actual
    if len(expected) == 1 or (len(expected) == 2 and expected[1] is Ellipsis):
        return bool(offered) and all(
            annotation_accepts(value, expected[0], depth=depth + 1) for value in offered
        )
    return len(actual) == len(expected) and all(
        annotation_accepts(source, target, depth=depth + 1)
        for source, target in zip(actual, expected, strict=True)
    )
