"""Turn a project's saved allocation rules into policy objects.

The rules use the same format as the allocator's settings, so the allocator and
the policies always check the same things.
"""

from decimal import Decimal

from allocations.policies.attainment import (
    AttainmentBandsPolicy,
    AttainmentSpreadPolicy,
)
from allocations.policies.category_rule import CategoryRulePolicy
from allocations.policies.gender import GenderPolicy
from allocations.policies.team_size import TeamSizePolicy

ATTRIBUTES = {"gender": "gender", "ethnicity": "ethnicity", "workload": "workload", "commitment": "committed"}
LABELS = {"gender": "Gender", "ethnicity": "Ethnicity", "workload": "Workload", "commitment": "Commitment"}


def priority_for(key, order):
    """Return a rule's priority: the first rule in the order gets the highest number."""
    if key not in order:
        return 1
    return len(order) - order.index(key)


def policy_for_rule(key, rule, priority):
    """Return the policy that checks one rule."""
    is_hard = rule["mode"] == "hard"
    aim = rule["aim"]
    if key == "c_score":
        if aim == "similarity":
            return AttainmentSpreadPolicy(
                max_spread=Decimal(str(rule["max_spread"])), is_hard=is_hard, priority=priority,
            )
        return AttainmentBandsPolicy(bands=rule["bands"], is_hard=is_hard, priority=priority)
    if key == "gender" and aim == "pairing":
        return GenderPolicy(is_hard=is_hard, priority=priority)
    return CategoryRulePolicy(
        ATTRIBUTES[key],
        LABELS[key],
        aim,
        min_categories=rule.get("min_categories", 2),
        max_categories=rule.get("max_categories", 1),
        max_per_category=rule.get("max_per_category"),
        is_hard=is_hard,
        priority=priority,
    )


def policies_for_rules(config):
    """Return the policies for a project's allocation rules, team size first.

    Rules set to "ignore" get no policy. The others follow the priority order.
    """
    policies = [TeamSizePolicy(min_size=config["min_team_size"], max_size=config["max_team_size"])]
    order = config.get("order", [])
    keys = sorted(config["rules"], key=lambda key: order.index(key) if key in order else len(order))
    for key in keys:
        rule = config["rules"][key]
        if rule["mode"] != "ignore":
            policies.append(policy_for_rule(key, rule, priority_for(key, order)))
    return policies