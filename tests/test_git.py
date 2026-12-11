from pathlib import Path

import pytest

from kireku.git import origin_repo_name
from tests.fakes import FakeRunner, failed, ok


@pytest.mark.parametrize(
    "url",
    [
        b"git@github.com:Org/shop.git\n",
        b"https://github.com/Org/shop.git\n",
        b"https://github.com/Org/shop\n",
        b"git@host:shop.git\n",
    ],
)
def test_the_origin_repo_name_is_the_last_part_of_its_url(url: bytes) -> None:
    runner = FakeRunner(lambda argv, data: ok(url))

    assert origin_repo_name(runner, Path("/work/shop")) == "shop"
    assert runner.calls == [(("git", "-C", "/work/shop", "remote", "get-url", "origin"), None)]


def test_without_an_origin_there_is_no_name() -> None:
    assert origin_repo_name(FakeRunner(lambda argv, data: failed()), Path("/w")) is None
