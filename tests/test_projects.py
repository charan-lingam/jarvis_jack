from jack.projects import load_projects, render_registry


def test_load_and_render_projects(tmp_path):
    f = tmp_path / "projects.yaml"
    f.write_text(
        "projects:\n"
        "  - name: AI_OS\n"
        "    path: D:/AI_OS\n"
        "    aliases: [ai os]\n"
        "    about: Second brain\n",
        encoding="utf-8",
    )
    projs = load_projects(f)
    assert len(projs) == 1
    rendered = render_registry(projs)
    assert "AI_OS (ai os): D:/AI_OS — Second brain" in rendered
