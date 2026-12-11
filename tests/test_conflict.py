from kireku.conflict import render_conflict


def test_far_apart_unchanged_lines_are_folded() -> None:
    local = b"A=1\nB=1\nC=1\nD=1\nE=1\nF=1\nG=local\n"
    remote = b"A=1\nB=1\nC=1\nD=1\nE=1\nF=1\nG=remote\n"

    assert render_conflict(local, remote, ".env") == (
        "  ... 4 unchanged lines\nE=1\nF=1\n"
        "<<<<<<< local .env\nG=local\n=======\nG=remote\n>>>>>>> Secret Manager\n"
    )
