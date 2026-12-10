"""Test helper: reset module-level caches between app instances."""


def reset_state() -> None:
    from app.services import analysis_service

    analysis_service._warm.clear()
