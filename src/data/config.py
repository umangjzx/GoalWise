"""Configuration loading and path helpers."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    """Load ``config.yaml`` (default: project root) and remember its folder as ``_root``."""
    p = Path(path) if path else PROJECT_ROOT / "config.yaml"
    with open(p, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    cfg["_root"] = str(p.resolve().parent)
    return cfg


def resolve(cfg: dict[str, Any], rel: str | Path) -> Path:
    """Resolve a config path relative to the config file's folder."""
    p = Path(rel)
    return p if p.is_absolute() else Path(cfg["_root"]) / p


def raw_dir(cfg: dict[str, Any]) -> Path:
    return resolve(cfg, cfg["paths"]["raw"])


def processed_dir(cfg: dict[str, Any]) -> Path:
    return resolve(cfg, cfg["paths"]["processed"])


def results_dir(cfg: dict[str, Any]) -> Path:
    return resolve(cfg, cfg["paths"]["results"])


def fund_code(cfg: dict[str, Any], asset: str, plan_type: str | None = None) -> int:
    """Scheme code of the configured fund for ``asset`` under the active plan type."""
    plan = plan_type or cfg.get("plan_type", "regular")
    return int(cfg["funds"][asset][plan]["code"])
