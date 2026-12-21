"""``angel work`` (specification-cli.md §5): T-WRK-1 to 8, T-CLI-6."""

import json
import shlex
import shutil
from pathlib import Path

import pytest
from cli_support import BEARER, Fakes, Meta, svn

from angel_cli.svn import Svn
from angel_cli.work import place
from angel_cli.work.command import diff, drop, list_, new, start, sync

TODO = {"id": 12, "title": "Ajouter un hôte", "status": "todo"}


class Work:
    """A meta-repository with one external, and the folder of the workitems."""

    def __init__(self, meta: Meta, playbooks: str, directory: Path) -> None:
        self.meta = meta
        self.playbooks = playbooks
        self.directory = directory

    def configure(self, *, agent: str = "agent-a", mcp: str = "") -> None:
        self.meta.write(
            '[repositories]\nexternals = ["playbooks"]\n\n'
            f'[work]\ndirectory = "{self.directory}"\nagent = "{agent}"\n'
            'root_name = "meta"\n' + mcp
        )

    def folder(self, repo: str = "playbooks", task: str = "12") -> Path:
        return self.directory / task / repo

    def branch(self, repo: str = "playbooks", task: str = "12") -> str:
        top = self.playbooks if repo == "playbooks" else self.meta.url
        return f"{top}/branches/agent-a/{task}"

    def commit(self, folder: Path, name: str, text: str) -> None:
        path = folder / name
        new = not path.exists()
        path.write_text(text, encoding="utf-8")
        if new:
            svn("add", "--", name, cwd=folder)
        svn("commit", "-m", f"{name} : {text}", cwd=folder)

    def head(self) -> str:
        return svn("info", "--show-item", "revision", self.playbooks).strip()


@pytest.fixture
def work(meta: Meta, template: Path, fakes: Fakes, tmp_path: Path) -> Work:
    repository = tmp_path / "playbooks-repository"
    shutil.copytree(template, repository)
    url = repository.as_uri()
    svn("checkout", f"{url}/trunk", str(meta.root / "playbooks"))
    made = Work(meta, url, tmp_path / "work")
    made.configure()
    fakes.answer("ken", json.dumps(TODO))
    return made


def _start(run, *repos: str):
    return run(
        "work", "start", "12", *(arg for repo in repos for arg in ("--repo", repo))
    )


def test_t_wrk_1_start_twice_then_one_more_repo(work: Work, fakes: Fakes, run) -> None:
    """R-WRK-1, R-WRK-2, R-WRK-3."""
    result = _start(run, "playbooks")
    assert result.exit_code == 0, result.output
    assert (
        svn("info", "--show-item", "url", str(work.folder())).strip() == work.branch()
    )
    assert "ken update 12 --status doing" in fakes.calls()
    head = work.head()
    fakes.answer("ken", json.dumps({**TODO, "status": "doing"}))
    again = _start(run, "playbooks")
    assert again.exit_code == 0, again.output
    assert work.head() == head
    assert fakes.calls().count("ken update 12 --status doing") == 1
    more = _start(run, "playbooks", "meta")
    assert more.exit_code == 0, more.output
    assert work.folder("meta").is_dir()
    for repo in ["playbooks", "meta"]:
        listing = svn("list", work.branch(repo))
        assert "trunk/" not in listing


def test_r_wrk_4_trunk_folder_inside_the_branch(work: Work, run, monkeypatch) -> None:
    svn(
        "copy",
        "--parents",
        "-m",
        "autre session",
        f"{work.playbooks}/trunk",
        work.branch(),
    )
    exists = Svn.exists
    asked: list[str] = []

    def late(self: Svn, url: str) -> bool:
        asked.append(url)
        late = url == work.branch() and asked.count(url) == 1
        return False if late else exists(self, url)

    monkeypatch.setattr(Svn, "exists", late)
    result = _start(run, "playbooks")
    assert result.exit_code == 1
    assert "créée deux fois" in result.output


def test_r_wrk_7_done_task_refused(work: Work, fakes: Fakes, run) -> None:
    fakes.answer("ken", json.dumps({**TODO, "status": "done"}))
    result = _start(run, "playbooks")
    assert result.exit_code == 2
    assert not work.folder().exists()
    assert _start(run).exit_code == 2


def test_t_wrk_2_folder_linked_elsewhere(work: Work, run) -> None:
    """R-WRK-6, R-CLI-14 : code 3."""
    folder = work.folder()
    folder.parent.mkdir(parents=True)
    svn("checkout", f"{work.playbooks}/trunk", str(folder))
    (folder / "garde.txt").write_text("à garder", encoding="utf-8")
    result = _start(run, "playbooks")
    assert result.exit_code == 3
    assert (folder / "garde.txt").read_text(encoding="utf-8") == "à garder"
    assert svn("info", "--show-item", "url", str(folder)).strip().endswith("/trunk")
    assert "agent-a" not in svn("list", f"{work.playbooks}/branches")


def test_work_new_then_start(work: Work, fakes: Fakes, run, tmp_path: Path) -> None:
    description = tmp_path / "d.md"
    description.write_text("Détail", encoding="utf-8")
    result = run(
        "work",
        "new",
        "Ajouter un hôte",
        "--desc-file",
        str(description),
        "--repo",
        "playbooks",
    )
    assert result.exit_code == 0, result.output
    assert fakes.calls()[0].startswith(
        "ken add Ajouter un hôte --status todo --desc-file"
    )
    assert work.folder().is_dir()
    assert run("work", "new", "Seule").exit_code == 0


def test_unknown_repository(work: Work, run) -> None:
    """R-WRK-2."""
    result = _start(run, "inconnu")
    assert result.exit_code == 2
    assert "dépôt inconnu" in result.output


def _trunk_advanced(work: Work, tmp_path: Path) -> Path:
    """Start, commit in the branch, then let trunk advance elsewhere."""
    other = tmp_path / "other"
    svn("checkout", f"{work.playbooks}/trunk", str(other))
    work.commit(other, "commun.txt", "v1")
    return other


def test_t_wrk_3_diff_after_trunk_advanced(work: Work, run, tmp_path: Path) -> None:
    """R-WRK-8, R-WRK-10."""
    other = _trunk_advanced(work, tmp_path)
    assert _start(run, "playbooks").exit_code == 0
    work.commit(work.folder(), "branche.txt", "de la branche")
    work.commit(other, "ailleurs.txt", "de trunk")
    (work.folder() / "branche.txt").write_text("locale", encoding="utf-8")
    result = run("work", "diff", "12")
    assert result.exit_code == 0, result.output
    assert "+de la branche" in result.output
    assert "ailleurs" not in result.output
    assert "modification(s) locale(s)" in result.output
    revision = svn(
        "info", "--show-item", "last-changed-revision", work.branch()
    ).strip()
    assert f"révision à donner à svn_merge : {revision}" in result.output


def test_t_wrk_4_conflict_in_diff_and_sync(work: Work, run, tmp_path: Path) -> None:
    """R-WRK-9, R-WRK-12."""
    other = _trunk_advanced(work, tmp_path)
    assert _start(run, "playbooks").exit_code == 0
    work.commit(work.folder(), "commun.txt", "branche")
    work.commit(other, "commun.txt", "trunk")
    head = work.head()
    result = run("work", "diff", "12")
    assert result.exit_code == 1
    assert "conflit sur commun.txt" in result.output
    assert "angel work sync 12" in result.output
    synced = run("work", "sync", "12")
    assert synced.exit_code == 1
    assert "conflit sur commun.txt" in synced.output
    assert "svn resolve" in synced.output
    assert work.head() == head


def test_r_wrk_11_sync_refuses_local_changes(work: Work, run, tmp_path: Path) -> None:
    other = _trunk_advanced(work, tmp_path)
    assert _start(run, "playbooks").exit_code == 0
    work.commit(other, "ailleurs.txt", "de trunk")
    (work.folder() / "commun.txt").write_text("locale", encoding="utf-8")
    assert run("work", "sync", "12").exit_code == 3
    svn("revert", "commun.txt", cwd=work.folder())
    result = run("work", "sync", "12")
    assert result.exit_code == 0, result.output
    assert (work.folder() / "ailleurs.txt").is_file()
    assert "ailleurs" not in svn("list", work.branch())


@pytest.mark.parametrize("loss", ["locale", "non versionné", "non fusionné"])
def test_t_wrk_5_drop_refused_nothing_removed(work: Work, run, loss: str) -> None:
    """R-WRK-13."""
    assert _start(run, "playbooks", "meta").exit_code == 0
    folder = work.folder()
    if loss == "locale":
        work.commit(folder, "a.txt", "v1")
        (folder / "a.txt").write_text("v2", encoding="utf-8")
    elif loss == "non versionné":
        (folder / "nouveau.txt").write_text("x", encoding="utf-8")
    else:
        work.commit(folder, "a.txt", "v1")
    result = run("work", "drop", "12")
    assert result.exit_code == 3, result.output
    assert loss in result.output
    assert work.folder("meta").is_dir()
    assert folder.is_dir()
    assert svn("info", "--show-item", "kind", work.branch("meta")).strip() == "dir"
    assert svn("info", "--show-item", "kind", work.branch()).strip() == "dir"


def _merged_by_operator(work: Work, tmp_path: Path) -> Path:
    operator = tmp_path / "operator"
    svn("checkout", f"{work.playbooks}/trunk", str(operator))
    svn("merge", "--", work.branch(), ".", cwd=operator)
    svn("commit", "-m", "merge", cwd=operator)
    return operator


def test_t_wrk_6_drop_after_merge(
    work: Work, fakes: Fakes, run, tmp_path: Path
) -> None:
    """R-WRK-14, R-WRK-17."""
    assert _start(run, "playbooks").exit_code == 0
    work.commit(work.folder(), "a.txt", "v1")
    _merged_by_operator(work, tmp_path)
    result = run("work", "drop", "12")
    assert result.exit_code == 0, result.output
    assert not work.directory.joinpath("12").exists()
    assert "agent-a/12" not in svn("list", "-R", f"{work.playbooks}/branches")
    assert "pour restaurer : svn copy" in result.output
    assert not any(
        call.startswith("ken update") and "done" in call for call in fakes.calls()
    )


def test_t_wrk_6_drop_after_merge_and_sync(work: Work, run, tmp_path: Path) -> None:
    """R-WRK-14."""
    assert _start(run, "playbooks").exit_code == 0
    work.commit(work.folder(), "a.txt", "v1")
    _merged_by_operator(work, tmp_path)
    assert run("work", "sync", "12").exit_code == 0
    svn("commit", "-m", "sync", cwd=work.folder())
    result = run("work", "drop", "12")
    assert result.exit_code == 0, result.output


def test_r_wrk_15_drop_force(work: Work, run) -> None:
    assert _start(run, "playbooks").exit_code == 0
    work.commit(work.folder(), "a.txt", "v1")
    (work.folder() / "a.txt").write_text("v2", encoding="utf-8")
    result = run("work", "drop", "12", "--force")
    assert result.exit_code == 0, result.output
    assert "perdu : changement non fusionné" in result.output
    assert "irrécupérable" in result.output
    restore = next(
        line for line in result.output.splitlines() if "pour restaurer" in line
    )
    svn(*shlex.split(restore.split(" : ", 2)[2])[1:])
    assert "a.txt" in svn("list", work.branch())


def test_t_wrk_7_drop_with_a_symbolic_link(work: Work, run, tmp_path: Path) -> None:
    assert _start(run, "playbooks").exit_code == 0
    target = tmp_path / "cible"
    target.mkdir()
    (target / "garde.txt").write_text("à garder", encoding="utf-8")
    shutil.rmtree(work.folder())
    work.folder().symlink_to(target)
    result = run("work", "drop", "12", "--force")
    assert result.exit_code == 3
    assert "lien symbolique" in result.output
    assert (target / "garde.txt").read_text(encoding="utf-8") == "à garder"


def test_t_wrk_8_list_without_mcp(work: Work, run) -> None:
    assert _start(run, "playbooks").exit_code == 0
    result = run("work", "list")
    assert result.exit_code == 0, result.output
    assert (
        "#12 todo : playbooks (0 locale(s), 0 non fusionnée(s)) ; demandes : inconnu"
        in result.output
    )
    shown = json.loads(run("work", "list", "--json").output)
    assert shown[0]["requests"] == "inconnu"
    assert shown[0]["repositories"] == [
        {"repo": "playbooks", "local": 0, "unmerged": 0}
    ]


@pytest.fixture
def token(tmp_path: Path) -> Path:
    path = tmp_path / "token"
    path.write_text(f"{BEARER}\n", encoding="utf-8")
    return path


def _section(url: str, token: Path) -> str:
    return f'\n[mcp]\nurl = "{url}"\ntoken_file = "{token}"\n'


def test_t_cli_6_agent_differs_from_whoami(work: Work, run, fake_mcp, token) -> None:
    fake_mcp.answer("whoami", {"agent": "agent-b"})
    work.configure(mcp=_section(fake_mcp.url, token))
    result = _start(run, "playbooks")
    assert result.exit_code == 2
    assert "angel-mcp répond agent-b" in result.output
    work.configure(agent="", mcp=_section(fake_mcp.url, token))
    fake_mcp.answer("whoami", {"agent": "agent-a"})
    assert _start(run, "playbooks").exit_code == 0


def test_t_cli_6_mcp_stopped(work: Work, run, token: Path) -> None:
    work.configure(mcp=_section("http://127.0.0.1:1", token))
    assert _start(run, "playbooks").exit_code == 0
    work.configure(agent="", mcp=_section("http://127.0.0.1:1", token))
    result = run("work", "list")
    assert result.exit_code == 2
    assert "angel-mcp ne répond pas et work.agent est vide" in result.output


def test_r_wrk_18_list_with_requests(work: Work, run, fake_mcp, token) -> None:
    fake_mcp.answer("whoami", {"agent": "agent-a"})
    request = {"task": "12", "kind": "merge", "status": "pending"}
    fake_mcp.answer("requests", {"requests": [request, "x"]})
    work.configure(mcp=_section(fake_mcp.url, token))
    assert _start(run, "playbooks").exit_code == 0
    result = run("work", "list")
    assert result.exit_code == 0, result.output
    assert "demandes : merge:pending" in result.output


def test_r_cli_9_operator_without_agent_uses_the_host(
    work: Work, run, monkeypatch
) -> None:
    monkeypatch.setattr(place.socket, "gethostname", lambda: "Poste-1.example.org")
    work.configure(agent="")
    assert run("work", "list").exit_code == 0
    monkeypatch.setattr(place.socket, "gethostname", lambda: "poste_1")
    result = run("work", "list")
    assert result.exit_code == 2
    assert "nom d'agent" in result.output


def test_r_wrk_16_drop_folder_linked_elsewhere(work: Work, run) -> None:
    assert _start(run, "playbooks").exit_code == 0
    folder = work.folder()
    shutil.rmtree(folder)
    svn("checkout", f"{work.playbooks}/trunk", str(folder))
    result = run("work", "drop", "12", "--force")
    assert result.exit_code == 3
    assert "n'est pas relié" in result.output
    assert folder.is_dir()


def test_r_wrk_16_drop_task_folder_linked(work: Work, run, tmp_path: Path) -> None:
    assert _start(run, "playbooks").exit_code == 0
    moved = tmp_path / "ailleurs"
    (work.directory / "12").rename(moved)
    (work.directory / "12").symlink_to(moved)
    result = run("work", "drop", "12", "--force")
    assert result.exit_code == 3
    assert (moved / "playbooks").is_dir()


def test_drop_branch_or_folder_alone(work: Work, run) -> None:
    assert _start(run, "playbooks", "meta").exit_code == 0
    shutil.rmtree(work.folder())
    svn("delete", "-m", "à la main", work.branch("meta"))
    result = run("work", "drop", "12")
    assert result.exit_code == 0, result.output
    assert not (work.directory / "12").exists()
    assert "agent-a/12" not in svn("list", "-R", f"{work.playbooks}/branches")


def test_sync_refuses_a_folder_of_another_branch(work: Work, run) -> None:
    assert _start(run, "playbooks").exit_code == 0
    shutil.rmtree(work.folder())
    svn("checkout", f"{work.playbooks}/trunk", str(work.folder()))
    result = run("work", "sync", "12")
    assert result.exit_code == 3
    assert "n'est pas la copie" in result.output


def test_nothing_for_the_task(work: Work, run) -> None:
    result = run("work", "diff", "99")
    assert result.exit_code == 2
    assert "aucun dépôt pour la tâche #99" in result.output


def test_r_cli_3_work_never_writes_to_trunk(work: Work, run, tmp_path: Path) -> None:
    other = _trunk_advanced(work, tmp_path)
    before = svn("log", "-q", f"{work.playbooks}/trunk")
    assert _start(run, "playbooks").exit_code == 0
    work.commit(work.folder(), "branche.txt", "v1")
    assert run("work", "diff", "12").exit_code == 0
    assert run("work", "sync", "12").exit_code == 0
    assert run("work", "drop", "12", "--force").exit_code == 0
    assert svn("log", "-q", f"{work.playbooks}/trunk") == before
    assert other.is_dir()


def test_r_wrk_5_externals_ignored(work: Work, run) -> None:
    root = work.meta.root
    svn("propset", "svn:externals", f"ext {work.playbooks}/trunk", ".", cwd=root)
    svn("commit", "-m", "externals", "--depth", "empty", ".", cwd=root)
    result = _start(run, "meta")
    assert result.exit_code == 0, result.output
    assert not (work.folder("meta") / "ext").exists()


def test_r_cli_15_work_help_in_french() -> None:
    """R-WRK-17 : drop ne change pas l'état de la tâche, et le dit."""
    assert "l'état de la tâche ne change pas" in (drop.help or "")
    for command in (new, start, list_, diff, sync, drop):
        assert command.help, command.name
        words = ["tâche", "dossier", "trunk", "Workitems"]
        assert any(word in command.help for word in words)
