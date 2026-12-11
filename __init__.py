"""AIrgonauts plugin for Hermes Agent: onboarding through the AIrgonauts MCP door."""

from __future__ import annotations

import importlib
import sys
import types
from pathlib import Path
from typing import Any

_PKG = __package__ or "hermes_airgonauts_pkg"


def _mod(name: str):
    if _PKG not in sys.modules:
        pkg = types.ModuleType(_PKG)
        pkg.__path__ = [str(Path(__file__).resolve().parent)]
        pkg.__package__ = _PKG
        sys.modules[_PKG] = pkg
    return importlib.import_module(f"{_PKG}.{name}")


def register(ctx: Any) -> None:
    """Register the four onboarding tools and the bundled Watcher-walkthrough skill."""
    tools = _mod("tools")
    for tool_name, schema, handler in tools.TOOL_SPECS:
        ctx.register_tool(name=tool_name, toolset="airgonauts", schema=schema, handler=handler)

    skills_dir = Path(__file__).parent / "skills"
    if hasattr(ctx, "register_skill") and skills_dir.is_dir():
        for child in sorted(skills_dir.iterdir()):
            skill_md = child / "SKILL.md"
            if child.is_dir() and skill_md.is_file():
                ctx.register_skill(child.name, skill_md)
