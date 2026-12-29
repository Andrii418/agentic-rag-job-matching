import pytest
from starlette.requests import Request

from requisight.visitor import address_of, visitor_of


def request(host, forwarded=""):
    headers = [(b"x-forwarded-for", forwarded.encode())] if forwarded else []
    return Request({"type": "http", "client": (host, 1) if host else None, "headers": headers})


def test_forwarded_address_counts_only_behind_the_proxy():
    asked = request("10.0.0.1", "203.0.113.7, 10.0.0.1")
    assert address_of(asked, True) == "203.0.113.7"
    assert address_of(asked, False) == "10.0.0.1"
    assert address_of(request("10.0.0.1"), True) == "10.0.0.1"
    assert address_of(request("127.0.0.1", "203.0.113.7"), False) == "203.0.113.7"
    assert address_of(request(None), False) == ""


@pytest.mark.parametrize("address", ["127.0.0.1", "::1", "", "testclient"])
def test_own_computer_has_no_limit(address):
    assert visitor_of(address, "key") == ""


def test_address_cannot_be_read_from_the_mark():
    mark = visitor_of("203.0.113.7", "key")
    assert mark == visitor_of("203.0.113.7", "key")
    assert len({mark, visitor_of("203.0.113.8", "key"), visitor_of("203.0.113.7", "other key")}) == 3
    assert mark.isalnum()


def test_one_home_is_one_visitor():
    first, second, stranger = "2001:db8:1:2::5", "2001:db8:1:2:ffff::9", "2001:db8:1:3::5"
    assert visitor_of(first, "key") == visitor_of(second, "key") != visitor_of(stranger, "key")
