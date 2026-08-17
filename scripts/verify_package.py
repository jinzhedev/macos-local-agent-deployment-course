from __future__ import annotations

import re
from pathlib import Path

import yaml
from pptx import Presentation

ROOT = Path(__file__).parents[1]
EXCLUDED_NAMES = {".DS_Store", ".env", "AGENTS.md"}
EXCLUDED_PARTS = {
    ".git",
    ".langgraph_api",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    "__pycache__",
    "build",
    "episodes-archived",
    "private",
    "runtime",
}
REQUIRED = [
    "README.md",
    "COURSE-PLAN.md",
    "LOCAL-DEPLOYMENT-PLAN.md",
    ".env.example",
    "trainer/COURSE-MAP.md",
    "MANIFEST.txt",
    "trainer/PPT-CATALOG.md",
    "trainer/REFERENCES.md",
    "trainer/TEST-REPORT.md",
    "trainer/TRAINER-GUIDE.md",
    "pyproject.toml",
    "uv.lock",
    "data/eval/cases.json",
    "data/eval/real-model-cases.json",
    "data/sample-audio/demo.wav",
    "dify/workflow.dsl.yml",
    "dify/workflow.code-only.dsl.yml",
    "dify/workflow.supply-research.dsl.yml",
    "dify/workflow-contract.yaml",
    "dify/smoke-test.md",
    "LOCAL-MODEL-GUIDE.md",
    "langgraph.json",
    "scripts/agent_server_smoke.py",
    "scripts/build_supply_bundle.py",
    "scripts/run_supply_research.py",
    "scripts/supply_research_agent_server_smoke.py",
    "episodes/episode-00-local-model-deployment/README.md",
    "episodes/episode-00-local-model-deployment/ARCHITECTURE.md",
    "episodes/episode-00-local-model-deployment/ppt/episode-00-macOS私有Agent稳定运行-学员版.pptx",
    "episodes/episode-00-local-model-deployment/run_demo.py",
    "episodes/episode-01-agent-patterns/README.md",
    "episodes/episode-01-agent-patterns/ARCHITECTURE.md",
    "episodes/episode-01-agent-patterns/安装与执行手册.md",
    "src/local_secretary/agent_server.py",
    "src/local_secretary/supply_research_server.py",
    "src/local_secretary/research/workflow.py",
    "src/local_secretary/briefs/model_contract.py",
    "scripts/provider_workflow_smoke.py",
    "src/local_secretary/providers/base.py",
    "src/local_secretary/providers/routing.py",
    "tests/test_provider_adapters.py",
    "tests/test_provider_routing.py",
    "tests/test_supply_research.py",
    "tests/test_episode_01_dual_runtime.py",
]
TEXT_SUFFIXES = {".md", ".py", ".toml", ".yaml", ".yml", ".json", ".html", ".css", ".sh"}


def main() -> None:
    missing = [relative for relative in REQUIRED if not (ROOT / relative).is_file()]
    if missing:
        raise RuntimeError(f"missing required files: {missing}")
    verify_yaml()
    verify_langgraph_config()
    verify_pptx()
    verify_recording_assets()
    verify_public_text()
    print("package verification passed")


def files() -> list[Path]:
    return [
        path
        for path in ROOT.rglob("*")
        if path.is_file()
        and path.name not in EXCLUDED_NAMES
        and not any(part in EXCLUDED_PARTS for part in path.relative_to(ROOT).parts)
    ]


def verify_yaml() -> None:
    for path in files():
        if path.suffix in {".yaml", ".yml"}:
            yaml.safe_load(path.read_text(encoding="utf-8"))


def verify_langgraph_config() -> None:
    config = yaml.safe_load((ROOT / "langgraph.json").read_text(encoding="utf-8"))
    graphs = config.get("graphs", {})
    if graphs.get("local_secretary") != "./src/local_secretary/agent_server.py:graph":
        raise RuntimeError("unexpected Agent Server graph entry")
    if graphs.get("supply_research") != (
        "./src/local_secretary/supply_research_server.py:graph"
    ):
        raise RuntimeError("unexpected Supply Research graph entry")


def verify_pptx() -> None:
    expected = {
        (
            "episodes/episode-00-local-model-deployment/ppt/"
            "episode-00-macOS私有Agent稳定运行-学员版.pptx"
        ): 20,
    }
    for relative, count in expected.items():
        deck = Presentation(ROOT / relative)
        if len(deck.slides) != count:
            raise RuntimeError(f"unexpected slide count: {relative}")
        if deck.core_properties.author != "Wang Hao":
            raise RuntimeError(f"unexpected deck author: {relative}")
        if deck.core_properties.last_modified_by != "Wang Hao":
            raise RuntimeError(f"unexpected deck lastModifiedBy: {relative}")


def verify_recording_assets() -> None:
    for episode in ROOT.glob("episodes/episode-*"):
        recording = episode / "recording"
        required = {
            "run-of-show.md",
            "key-script.md",
            "screen-plan.md",
            "live-validation.md",
            "reading-map.md",
            "opening-diagram.mmd",
            "opening-diagram.svg",
            "opening-diagram.png",
            "flow-diagram.mmd",
            "flow-diagram.svg",
            "flow-diagram.png",
        }
        if (episode / "ppt").is_dir():
            required.add("slides-contact-sheet.png")
        missing = sorted(name for name in required if not (recording / name).is_file())
        if missing:
            raise RuntimeError(f"missing recording assets in {episode.name}: {missing}")


def verify_public_text() -> None:
    home_pattern = re.compile(r"/Users/[A-Za-z0-9._-]+/")
    secret_pattern = re.compile(r"\b(?:sk|ak)-[A-Za-z0-9_-]{16,}\b")
    teacher_start = re.compile(r"(^|[\n。！？；])\s*(?:[-•]\s*|\d+[、.]\s*)?讲师")
    problems: list[str] = []
    for path in files():
        if path.suffix not in TEXT_SUFFIXES:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        relative = str(path.relative_to(ROOT))
        if home_pattern.search(text):
            problems.append(f"absolute home path: {relative}")
        if secret_pattern.search(text):
            problems.append(f"possible secret: {relative}")
        if teacher_start.search(text):
            problems.append(f"sentence starts with 讲师: {relative}")
    if problems:
        raise RuntimeError("; ".join(problems))


if __name__ == "__main__":
    main()
