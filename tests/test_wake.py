import pytest

from jack.wake import parse_wake


@pytest.mark.parametrize(
    "heard, expected",
    [
        ("Hey Jack", ""),
        ("jack", ""),
        ("Arey jack, open Spotify", "open Spotify"),
        ("Hey Jack please check git status", "check git status"),
        ("open Spotify", None),
        ("hello there", None),
    ],
)
def test_parse_wake(heard, expected):
    assert parse_wake(heard) == expected
