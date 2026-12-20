"""The run asked by an agent (§6.1): R-RUN-1, R-RUN-2, T-RUN-2, T-RUN-3."""

import pytest

from angel_service.refusal import Refusal
from angel_service.run.entry import read_entry


def _refused(entry: object) -> Refusal:
    with pytest.raises(Refusal) as caught:
        read_entry(entry)
    return caught.value


def test_entry_defaults() -> None:
    entry = read_entry({"template": "deploy-web"})
    assert (entry.limit, entry.tags, entry.skip_tags) == ([], [], [])
    assert (entry.check, entry.diff, entry.extra_vars) == (False, False, {})


def test_entry_complete() -> None:
    entry = read_entry(
        {
            "template": "deploy-web",
            "limit": ["!web2", "&db", "web*.example.org"],
            "tags": ["vhost", "a.b-c"],
            "skip_tags": ["_x"],
            "check": True,
            "diff": True,
            "extra_vars": {"motd": "été", "_n": [1, {"a": None}]},
        }
    )
    assert entry.limit == ["!web2", "&db", "web*.example.org"]
    assert (entry.check, entry.diff) == (True, True)


@pytest.mark.parametrize("field", ["playbook", "inventory", "arguments", "debug"])
def test_r_run_1_unknown_field(field: str) -> None:
    refusal = _refused({"template": "deploy-web", field: "x"})
    assert (refusal.code, refusal.message) == (
        "invalid_request",
        f"run : champ inconnu {field!r}",
    )


@pytest.mark.parametrize(
    "entry",
    [
        None,
        [],
        {},
        {"template": ""},
        {"template": 42},
        {"template": "x" * 256},
        {"template": "t", "limit": "web"},
        {"template": "t", "limit": ["web"] * 51},
        {"template": "t", "tags": ["-x"]},
        {"template": "t", "tags": ["été"]},
        {"template": "t", "skip_tags": ["x\u0661"]},
        {"template": "t", "skip_tags": [1]},
        {"template": "t", "check": "true"},
        {"template": "t", "diff": 1},
    ],
)
def test_r_run_1_malformed(entry: object) -> None:
    """R-ARC-1: the service checks what it receives, as from an agent."""
    assert _refused(entry).code == "invalid_request"


@pytest.mark.parametrize(
    "limit", ["@fichier", "~regex", "web 1", "web1,web2", "", "-web", "web:1", "é"]
)
def test_t_run_3_limit_refused(limit: str) -> None:
    refusal = _refused({"template": "t", "limit": [limit]})
    assert (refusal.code, refusal.message) == ("invalid_request", "limit : nom refusé")


def _nested(value: object, levels: int) -> object:
    for _ in range(levels):
        value = {"n": value}
    return value


@pytest.mark.parametrize(
    "extra_vars",
    [
        {"motd": "{{ lookup('pipe', 'id') }}"},
        {"motd": "{% raw %}"},
        {"motd": "{# x #}"},
        {"a": {"b": ["ok", {"c": "x{{y"}]}},
        {"a": {"{{x}}": 1}},
        {"a": [[["{%"]]]},
        {"ansible_host": "evil.example.org"},
        {"ANSIBLE_ssh_common_args": "-o ProxyCommand=x"},
        {"ansible_become": True},
        {"1x": 1},
        {"motdé": 1},
        {"a-b": 1},
        {"x" * 65: 1},
        {f"k{i}": i for i in range(51)},
        _nested(1, 6),
        {"a": [[[[[1]]]]]},
        {"big": "x" * (16 * 1024)},
        {"pi": 3.14},
        {"a": {"clé": 1}},
        {"n": 2**53},
        [],
        "x",
    ],
)
def test_t_run_2_extra_vars_refused(extra_vars: object) -> None:
    refusal = _refused({"template": "t", "extra_vars": extra_vars})
    assert refusal.code == "invalid_extra_vars"


def test_r_run_2_limits_reached_accepted() -> None:
    entry = read_entry(
        {
            "template": "t",
            "extra_vars": {
                **{f"k{i}": i for i in range(48)},
                "deep": _nested("{ x }", 4),
                "ansiblex": "{x} %} #}",
            },
        }
    )
    assert len(entry.extra_vars) == 50
