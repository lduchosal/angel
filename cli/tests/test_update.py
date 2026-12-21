"""``angel update`` (specification-cli.md §6): T-UPD-1 to 3, T-CLI-5 for update."""

import hashlib
import json
from pathlib import Path

import pytest
from cli_support import Fakes, Meta, svn

from angel_cli import vsix
from angel_cli.config import Extension
from angel_cli.errors import StepError
from angel_cli.vsix import Asset, GitHub, latest_asset

CONFIG = """
[repositories]
externals = ["playbooks", "absent"]

[update]
self_update = ["ken", "semacli"]
vsix_dir = "vscode"
editors = ["missing-editor", "code-server"]

[[update.extensions]]
id = "example.semacli-vscode"
github = "example/semacli"
"""
VSIX = b"PK contenu de l'extension"
SHA = hashlib.sha256(VSIX).hexdigest()
EXTENSION = Extension("example.semacli-vscode", "example/semacli")


class _Response:
    def __init__(self, status: int, body: bytes, location: str | None) -> None:
        self.status = status
        self.body = body
        self.location = location

    def getheader(self, name: str) -> str | None:
        return self.location if name == "Location" else None

    def read(self, size: int) -> bytes:
        chunk, self.body = self.body[:size], self.body[size:]
        return chunk


class Web:
    """A fake GitHub, reached over HTTPS only."""

    def __init__(self) -> None:
        self.routes: dict[str, tuple[int, bytes, str | None]] = {}
        self.requests: list[tuple[str, dict[str, str]]] = []

    def release(
        self, *assets: dict[str, object], **fields: object
    ) -> dict[str, object]:
        return {"draft": False, "prerelease": False, "assets": list(assets), **fields}

    def publish(self, *releases: dict[str, object]) -> None:
        body = json.dumps(list(releases)).encode()
        self.routes[
            "https://api.github.com/repos/example/semacli/releases?per_page=30"
        ] = (
            200,
            body,
            None,
        )

    def connect(self, host: str) -> object:
        web = self

        class Connection:
            def request(self, method: str, path: str, headers: dict[str, str]) -> None:
                self.url = f"https://{host}{path}"
                web.requests.append((self.url, headers))

            def getresponse(self) -> _Response:
                status, body, location = web.routes.get(self.url, (404, b"", None))
                return _Response(status, body, location)

            def close(self) -> None:
                pass

        return Connection()


def asset(name: str = "semacli-vscode-1.2.0.vsix", digest: object = None) -> dict:
    return {
        "name": name,
        "browser_download_url": f"https://github.com/example/semacli/{name}",
        "digest": f"sha256:{SHA}" if digest is None else digest,
    }


@pytest.fixture
def web(monkeypatch: pytest.MonkeyPatch) -> Web:
    fake = Web()
    monkeypatch.setattr(vsix, "_connect", fake.connect)
    return fake


@pytest.fixture
def ready(meta: Meta, fakes: Fakes, web: Web) -> Meta:
    """A meta-repository with one external and a release with a .vsix."""
    meta.write(CONFIG)
    (meta.root / "playbooks").mkdir()
    svn("add", "--", "playbooks", "angel.toml", cwd=meta.root)
    svn("commit", "-m", "base", cwd=meta.root)
    web.publish(web.release(asset()))
    web.routes["https://github.com/example/semacli/semacli-vscode-1.2.0.vsix"] = (
        302,
        b"",
        "https://objects.example.org/v.vsix",
    )
    web.routes["https://objects.example.org/v.vsix"] = (200, VSIX, None)
    fakes.answer("code-server", "example.semacli-vscode@1.1.0\n")
    return meta


def test_update_complete(ready: Meta, fakes: Fakes, web: Web, run) -> None:
    """R-UPD-6 : angel ne se met pas à jour lui-même."""
    result = run("update")
    assert result.exit_code == 0, result.output
    assert "absent : absent, sauté" in result.output
    kept = ready.root / "vscode" / "semacli-vscode-1.2.0.vsix"
    assert kept.read_bytes() == VSIX
    assert fakes.calls() == [
        "ken self-update",
        "semacli self-update",
        "code-server --list-extensions --show-versions",
        f"code-server --install-extension {kept}",
    ]
    assert ready.status() == ""
    log = svn("log", "-l", "1", ready.url)
    assert "angel update : semacli-vscode-1.2.0.vsix" in log
    assert all("Authorization" not in headers for _, headers in web.requests)


def test_update_replaces_the_old_vsix(ready: Meta, fakes: Fakes, run) -> None:
    folder = ready.root / "vscode"
    folder.mkdir()
    (folder / "semacli-vscode-1.1.0.vsix").write_bytes(b"ancien")
    (folder / "autre-1.0.vsix").write_bytes(b"autre")
    svn("add", "--", "vscode", cwd=ready.root)
    svn("commit", "-m", "ancien", cwd=ready.root)
    fakes.answer("code-server", "example.semacli-vscode@1.2.0\n")
    result = run("update")
    assert result.exit_code == 0, result.output
    assert sorted(p.name for p in folder.iterdir()) == [
        "autre-1.0.vsix",
        "semacli-vscode-1.2.0.vsix",
    ]
    assert ready.status() == ""
    assert not any("--install-extension" in c for c in fakes.calls())


def test_update_token_only_to_the_api(ready: Meta, web: Web, run, monkeypatch) -> None:
    """R-UPD-4."""
    monkeypatch.setenv("GITHUB_TOKEN", "jeton-github-secret")
    result = run("update")
    assert result.exit_code == 0, result.output
    sent = {url.split("/")[2]: "Authorization" in h for url, h in web.requests}
    assert sent == {
        "api.github.com": True,
        "github.com": False,
        "objects.example.org": False,
    }
    assert "jeton-github-secret" not in result.output


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (
            lambda w: w.publish(w.release(asset(digest="sha256:" + "0" * 64))),
            "empreinte",
        ),
        (
            lambda w: w.publish(
                w.release(asset(digest="")),
            ),
            "empreinte absente",
        ),
        (
            lambda w: w.publish(w.release(asset(name="../semacli-vscode-1.2.0.vsix"))),
            "aucune",
        ),
        (
            lambda w: w.routes.update(
                {
                    "https://objects.example.org/v.vsix": (
                        200,
                        b"x" * (vsix.MAX_BYTES + 1),
                        None,
                    )
                }
            ),
            "50 Mio",
        ),
        (
            lambda w: w.routes.update(
                {
                    "https://github.com/example/semacli/semacli-vscode-1.2.0.vsix": (
                        302,
                        b"",
                        "http://objects.example.org/v.vsix",
                    )
                }
            ),
            "HTTPS seulement",
        ),
    ],
)
def test_t_upd_1_nothing_installed_nor_committed(
    ready: Meta, fakes: Fakes, web: Web, run, change, *, reason
) -> None:
    """R-UPD-1, R-UPD-2, R-UPD-3."""
    change(web)
    result = run("update")
    assert result.exit_code == 1
    assert reason in result.output
    assert not any("--install-extension" in c for c in fakes.calls())
    assert not (ready.root / "vscode").exists() or not any(
        (ready.root / "vscode").iterdir()
    )
    assert ready.status() in {"", "?       vscode\n"}
    assert "angel update" not in svn("log", "-l", "1", ready.url)


def test_t_upd_2_newest_release_without_vsix(web: Web) -> None:
    releases = [
        web.release(
            name="brouillon", draft=True, assets=[asset("semacli-vscode-2.0.0.vsix")]
        ),
        web.release(
            name="essai", prerelease=True, assets=[asset("semacli-vscode-1.9.0.vsix")]
        ),
        web.release({"name": "SHA256SUMS"}),
        web.release(asset("semacli-vscode-1.2.0.vsix")),
        web.release(asset("semacli-vscode-1.1.0.vsix")),
    ]
    found = latest_asset(releases, EXTENSION)
    assert found == Asset(
        "semacli-vscode-1.2.0.vsix",
        "https://github.com/example/semacli/semacli-vscode-1.2.0.vsix",
        SHA,
    )
    assert latest_asset(["x", web.release()], EXTENSION) is None


def test_t_upd_3_a_failure_does_not_stop_the_next_steps(
    ready: Meta, fakes: Fakes, run
) -> None:
    fakes.answer("ken", "", code=1)
    fakes.answer("semacli", "", code=1)
    result = run("update")
    assert result.exit_code == 1
    assert "échec : outils" in result.output
    assert any("--install-extension" in c for c in fakes.calls())


def test_t_cli_5_agent_account_installs_without_commit(
    ready: Meta, fakes: Fakes, run, tmp_path: Path
) -> None:
    """R-CLI-19, R-CLI-20."""
    token = tmp_path / "token"
    token.write_text("jeton", encoding="utf-8")
    with (ready.root / "angel.toml").open("a", encoding="utf-8") as config:
        config.write(f'\n[mcp]\ntoken_file = "{token}"\n')
    before = ready.status()
    result = run("update")
    assert result.exit_code == 0, result.output
    assert "--no-commit appliqué" in result.output
    assert any("--install-extension" in c for c in fakes.calls())
    assert not (ready.root / "vscode").exists()
    assert ready.status() == before


def test_r_upd_5_no_commit_uses_a_checked_copy(ready: Meta, fakes: Fakes, run) -> None:
    folder = ready.root / "vscode"
    folder.mkdir()
    (folder / "semacli-vscode-1.2.0.vsix").write_bytes(VSIX)
    result = run("update", "--no-commit")
    assert result.exit_code == 0, result.output
    assert (
        f"--install-extension {folder / 'semacli-vscode-1.2.0.vsix'}"
        in fakes.calls()[-1]
    )


def test_update_present_file_differs(ready: Meta, run) -> None:
    folder = ready.root / "vscode"
    folder.mkdir()
    (folder / "semacli-vscode-1.2.0.vsix").write_bytes(b"autre")
    result = run("update")
    assert result.exit_code == 1
    assert "différent du fichier de GitHub" in result.output


def test_update_no_editor_and_no_release(
    ready: Meta, fakes: Fakes, web: Web, run
) -> None:
    (fakes.folder / "code-server").unlink()
    result = run("update")
    assert result.exit_code == 1
    assert "aucun éditeur" in result.output
    web.publish()
    result = run("update")
    assert "aucune release publiée" in result.output


def test_github_errors(web: Web) -> None:
    github = GitHub()
    web.routes["https://api.github.com/repos/example/semacli/releases?per_page=30"] = (
        200,
        b"{",
        None,
    )
    with pytest.raises(StepError, match="illisibles"):
        github.releases("example/semacli")
    web.routes["https://api.github.com/repos/example/semacli/releases?per_page=30"] = (
        500,
        b"",
        None,
    )
    with pytest.raises(StepError, match="HTTP 500"):
        github.releases("example/semacli")
    loop = "https://api.github.com/repos/example/semacli/releases?per_page=30"
    web.routes[loop] = (302, b"", loop)
    with pytest.raises(StepError, match="trop de redirections"):
        github.releases("example/semacli")


def test_github_network_error(monkeypatch) -> None:
    class Broken:
        def request(self, *_args: object, **_kwargs: object) -> None:
            raise OSError

        def close(self) -> None:
            pass

    monkeypatch.setattr(vsix, "_connect", lambda _host: Broken())
    with pytest.raises(StepError, match="réseau"):
        GitHub().releases("example/semacli")
