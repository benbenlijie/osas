"""Source-file mode checks for local mounts; no browser or provider dependencies."""

import pytest

import repository86
import restructure87
import targets6
import workspace8


@pytest.mark.parametrize("mode", [0o600, 0o640, 0o644, 0o700, 0o740, 0o744, 0o750, 0o754, 0o755])
def test_source_modes_allow_mount_execute_bits(mode):
    assert targets6.source_mode_ok(mode)


@pytest.mark.parametrize("mode", [0o500, 0o664, 0o775, 0o1755, 0o2755, 0o4755])
def test_source_modes_reject_shared_writes_and_special_bits(mode):
    assert not targets6.source_mode_ok(mode)


def test_repository_accepts_mount_file_mode_but_rejects_shared_write(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir(mode=0o700)
    source = repo / "README.md"
    source.write_text("example\n", encoding="utf-8")
    source.chmod(0o600)
    targets6.git(repo, "init", "-q", "--template=", "-b", "codex/mount")
    targets6.git(repo, "add", "--", "README.md")
    targets6.git(
        repo,
        "-c",
        "user.name=Local",
        "-c",
        "user.email=test@localhost",
        "commit",
        "-qm",
        "initial",
    )
    head = targets6.git(repo, "rev-parse", "HEAD").decode().strip()

    source.chmod(0o755)
    assert repository86.read_sources(repo) == {"README.md": "example\n"}
    assert workspace8.sources(repo) == {"README.md": "example\n"}
    assert targets6.tracked_text(repo, head, "README.md") == "example\n"
    assert restructure87._read_once(repo, "README.md")[0] == b"example\n"

    source.chmod(0o775)
    with pytest.raises(ValueError, match="文件类型、数量、权限或大小不支持"):
        repository86.read_sources(repo)
