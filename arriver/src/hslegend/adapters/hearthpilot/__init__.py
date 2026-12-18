"""Bundled HearthPilot decision-engine adapter package."""


__all__ = [
    "HearthPilotPlanner",
    "list_checkpoints",
    "list_strategy_labels",
    "probe_hearthpilot_environment",
    "resolve_hearthpilot_paths",
]


def __getattr__(name):
    # Offline diagnostics and training run without the desktop or Power.log.
    if name in __all__:
        from . import planner
        return getattr(planner, name)
    raise AttributeError(name)
