"""SaaS plan tiers & effective quota/feature resolution (invite-only)."""
from __future__ import annotations

PLANS = {
    "starter": {
        "id": "starter",
        "label": "Starter",
        "daily_limit": 2,
        "monthly_limit": 30,
        "max_pages": 20,
        "max_batch": 3,
        "bundles": True,
    },
    "pro": {
        "id": "pro",
        "label": "Pro",
        "daily_limit": 5,
        "monthly_limit": 100,
        "max_pages": 30,
        "max_batch": 5,
        "bundles": True,
    },
    "studio": {
        "id": "studio",
        "label": "Studio",
        "daily_limit": 10,
        "monthly_limit": 250,
        "max_pages": 30,
        "max_batch": 5,
        "bundles": True,
    },
    "unlimited": {
        "id": "unlimited",
        "label": "Unlimited",
        "daily_limit": -1,
        "monthly_limit": -1,
        "max_pages": 30,
        "max_batch": 5,
        "bundles": True,
    },
    "custom": {
        "id": "custom",
        "label": "Custom",
        "daily_limit": 2,
        "monthly_limit": -1,
        "max_pages": 30,
        "max_batch": 5,
        "bundles": True,
    },
}

PLAN_ORDER = ("starter", "pro", "studio", "unlimited", "custom")


def normalize_plan(name: str | None) -> str:
    key = str(name or "").strip().lower()
    return key if key in PLANS else "custom"


def get_plan(name: str | None) -> dict:
    return dict(PLANS[normalize_plan(name)])


def list_plans() -> list[dict]:
    return [dict(PLANS[k]) for k in PLAN_ORDER]


def effective_limits(user: dict | None) -> dict:
    """Resolve effective plan, daily/monthly caps, bonus credits, and page/batch caps."""
    u = user or {}
    if u.get("role") == "owner":
        p = get_plan("unlimited")
        return {
            "plan": "unlimited",
            "plan_label": "Studio Owner",
            "daily_limit": int(u.get("daily_limit")) if u.get("daily_limit") is not None else -1,
            "monthly_limit": int(u.get("monthly_limit")) if u.get("monthly_limit") is not None else -1,
            "bonus_credits": max(0, int(u.get("bonus_credits") or 0)),
            "max_pages": p["max_pages"],
            "max_batch": p["max_batch"],
            "bundles": True,
        }
    key = normalize_plan(u.get("plan"))
    p = get_plan(key)
    dlim = int(u["daily_limit"]) if u.get("daily_limit") is not None else p["daily_limit"]
    mlim = int(u["monthly_limit"]) if u.get("monthly_limit") is not None else p["monthly_limit"]
    return {
        "plan": key,
        "plan_label": p["label"],
        "daily_limit": dlim,
        "monthly_limit": mlim,
        "bonus_credits": max(0, int(u.get("bonus_credits") or 0)),
        "max_pages": p["max_pages"],
        "max_batch": p["max_batch"],
        "bundles": p["bundles"],
    }
