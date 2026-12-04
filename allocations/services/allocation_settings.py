from dataclasses import dataclass
from decimal import Decimal

from allocations.policies.attainment import AttainmentSpreadPolicy
from allocations.policies.ethnicity import EthnicityDiversityPolicy
from allocations.policies.gender import GenderPolicy
from allocations.policies.team_size import TeamSizePolicy
from allocations.services.allocation import AllocationOptions


@dataclass(frozen=True)
class AllocationSettings:
    """All the choices the user has chosen for the allocation stored in one place."""

    min_team_size: int = 4
    max_team_size: int = 5
    use_gender: bool = True
    use_c_score: bool = False
    use_ethnicity: bool = True
    use_workload: bool = True
    gender_priority: int = 10
    attainment_priority: int = 1
    ethnicity_priority: int = 1
    max_c_score_spread: Decimal = Decimal(10)
    commitment_mode: str = 'hard'

    def to_options(self):
        """Return the options for the allocation algorithm."""

        return AllocationOptions(
            c_score_target=self.max_c_score_spread,
            gender_mode="soft" if self.use_gender else "ignore",
            workload_mode="soft" if self.use_workload else "ignore",
            ethnicity_mode="soft" if self.use_ethnicity else "ignore",
            c_score_mode="soft" if self.use_c_score else "ignore",
            commitment_mode=self.commitment_mode,
            min_team_size=self.min_team_size,
            max_team_size=self.max_team_size,
        )

    def to_policies(self):
        """Return the policies for the constraints set by the user, sorted by what always applies"""

        policies = [TeamSizePolicy(min_size=self.min_team_size, max_size=self.max_team_size)]

        if self.use_gender:
            policies.append(GenderPolicy(priority=self.gender_priority, is_hard=False))
        if self.use_c_score:
            policies.append(AttainmentSpreadPolicy(max_spread=self.max_c_score_spread, priority=self.attainment_priority))
        if self.use_ethnicity:
            policies.append(EthnicityDiversityPolicy(priority=self.ethnicity_priority))

        # Workload has no policy yet, to be added

        return policies