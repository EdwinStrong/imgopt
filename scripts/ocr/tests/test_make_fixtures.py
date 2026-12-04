from __future__ import annotations

from make_fixtures import natural_key, repeat_to


def test_natural_key_orders_numeric_suffixes() -> None:
    names = ["page-10.png", "page-2.png", "page-1.png"]
    assert sorted(names, key=natural_key) == ["page-1.png", "page-2.png", "page-10.png"]


def test_repeat_to_cycles_the_source_pages() -> None:
    assert repeat_to(["a", "b", "c"], 7) == ["a", "b", "c", "a", "b", "c", "a"]


def test_repeat_to_rejects_an_empty_source() -> None:
    assert repeat_to([], 3) == []
