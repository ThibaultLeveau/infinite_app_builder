import pytest
from pydantic import ValidationError

from devloop.agents.development import Partition
from devloop.workflow.development import advance, digest, model_context
from devloop.workflow.project_guidance import project_guidance

BASE = {
    "index.html": "<main><button>Play</button></main>",
    "game.test.mjs": "test",
}
GUIDES = {
    "docs/architecture.md": (
        "## Technologies\nStatic JavaScript.\n## File structure\ngame.mjs: gameplay."
    ),
    "AGENTS.md": "Read docs/architecture.md; run node --test *.test.mjs.",
}


def test_existing_architecture_and_scoped_agent_guidance_reaches_every_role():
    source = {
        **BASE,
        "ARCHITECTURE_PLAN.md": "Established module boundaries and technologies",
        "AGENTS.md": "Follow ARCHITECTURE_PLAN.md",
        "ui/AGENTS.md": "Keep keyboard controls",
    }
    for stage in ("plan", "analyse", "partition", "develop", "review"):
        model = model_context(
            {
                "stage": stage,
                "objective": "Improve the game",
                "instruction": "",
                "template_id": "continuous_improvement",
                "context": {
                    "source": source,
                    "parallel_developers": 5,
                    "project_guidance_version": 1,
                },
            }
        )
        assert model["parallel_developers"] == 3
        assert model["project_guidance"]["initialization_required"] is True
        assert model["project_guidance"]["architecture_paths"] == ["ARCHITECTURE_PLAN.md"]
        assert model["project_guidance"]["agent_instructions"] == [
            {"path": "AGENTS.md", "scope": "."},
            {"path": "ui/AGENTS.md", "scope": "ui"},
        ]
        assert model["project_guidance"]["missing_paths"] == []
        assert model["source"] == source


@pytest.mark.parametrize("source", [{}, {**BASE, "AGENTS.md": " "}, {**BASE, **GUIDES}])
def test_analysis_cannot_idle_while_project_guidance_is_missing(source):
    context = {"source": source, "project_guidance_version": 1}
    result = advance(
        "analyse",
        {
            "needs_change": False,
            "title": "Nothing pending",
            "evidence": "Analyzed source",
            "objective_progress": "Complete",
            "acceptance_criteria": [],
        },
        context,
        iteration=1,
        max_iterations=2,
    )
    if project_guidance(source)["missing_paths"]:
        assert result.next_step == "issue"
        assert context["analyse"]["needs_change"]
        assert "technologies, file structure" in context["analyse"]["acceptance_criteria"][0]
    else:
        assert result.outcome == "idle"


def test_guidance_priority_preserves_selected_visible_outcome():
    context = {"source": BASE, "project_guidance_version": 1}
    advance(
        "analyse",
        {
            "needs_change": True,
            "title": "Explore the second garden",
            "evidence": "Only one garden",
            "objective_progress": "Choose a new garden",
            "acceptance_criteria": ["Choose Next garden"],
        },
        context,
        iteration=1,
        max_iterations=2,
    )
    assert context["analyse"]["title"] == "Explore the second garden"
    assert "Choose Next garden" in context["analyse"]["acceptance_criteria"][0]


@pytest.mark.parametrize("stage", ["verify", "review"])
def test_missing_or_deleted_guidance_blocks_release_then_accepts_repaired_candidate(stage):
    source = {**BASE, **GUIDES, "ui/AGENTS.md": "Keyboard first"}
    candidate = {**source, "index.html": "Changed app"}
    del candidate["ui/AGENTS.md"]
    context = {"source": source, "candidate": candidate, "project_guidance_version": 1}

    def run():
        context["candidate_digest"] = digest(context["candidate"])
        verification = {
            "source_digest": context["candidate_digest"],
            "passed": True,
            "checks": [{"exit_code": 0}],
            "tests_passed": 3,
            "browser_passed": True,
        }
        context["verify"] = verification
        result = (
            verification
            if stage == "verify"
            else {
                "passed": True,
                "summary": "Looks good",
                "findings": [],
            }
        )
        return advance(stage, result, context, iteration=1, max_iterations=2)

    assert run().next_step == "develop"
    assert context["correction"]["stage"] == stage
    assert "ui/AGENTS.md" in context["correction"]["findings"][0]
    if stage == "verify":
        assert "ui/AGENTS.md" in context["guidance_findings"][0]
    context["candidate"]["ui/AGENTS.md"] = source["ui/AGENTS.md"]
    assert run().next_step == ("review" if stage == "verify" else "publish")


def test_new_projects_require_both_guides_without_retroactive_legacy_gate():
    assert project_guidance(BASE)["initialization_paths"] == ["AGENTS.md", "docs/architecture.md"]
    assert project_guidance(BASE, {**BASE, **GUIDES})["missing_paths"] == []
    assert project_guidance({"docs/architecture/README.md": "Existing plan", "AGENTS.md": "Guide"})[
        "architecture_paths"
    ] == ["docs/architecture/README.md"]
    legacy = {"candidate_digest": "x", "verify": {"source_digest": "x"}}
    assert (
        advance(
            "review",
            {"passed": True, "summary": "Legacy", "findings": []},
            legacy,
            iteration=1,
            max_iterations=2,
        ).next_step
        == "publish"
    )


def test_partition_ceiling_rejects_four_even_with_disjoint_files():
    tasks = [
        {"title": str(i), "instruction": "Complete outcome", "paths": [f"file{i}.mjs"]}
        for i in range(4)
    ]
    with pytest.raises(ValidationError):
        Partition(interfaces="Independent", tasks=tasks)
    assert len(Partition(interfaces="One complete outcome", tasks=tasks[:1]).tasks) == 1


def test_legacy_assignment_defers_missing_guidance_without_losing_existing_instructions():
    cycle = {
        "stage": "develop",
        "objective": "Game",
        "instruction": "",
        "template_id": "continuous_improvement",
        "context": {"source": BASE},
    }
    model = model_context(cycle, {"paths": ["index.html"]})
    assert model["project_guidance"]["initialization_required"] is False
    assert model["project_guidance"]["missing_paths"] == ["AGENTS.md", "docs/architecture.md"]
    assert model["developer_task"]["paths"] == ["index.html"]
