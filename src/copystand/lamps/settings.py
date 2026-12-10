"""Two light bank detents sharing one trim allowance."""

from dataclasses import dataclass

from ..cards import integer


@dataclass(frozen=True)
class Detents:
    left: int
    right: int

    @classmethod
    def validate(cls, survey, left, right):
        left = integer(left, "left detents", 0, survey.budget)
        right = integer(right, "right detents", 0, survey.budget)
        if left + right > survey.budget:
            raise ValueError("detents exceed shared allowance")
        return cls(left, right)

    def offsets(self, survey):
        return self.left * survey.step, self.right * survey.step

    def public(self):
        return {"left": self.left, "right": self.right}

    @property
    def spent(self):
        return self.left + self.right

    @property
    def difference(self):
        return self.left - self.right


def commands(survey):
    """Visit each attainable pair within the physical allowance once."""
    for left in range(survey.budget + 1):
        for right in range(survey.budget - left + 1):
            yield Detents(left, right)


def envelope(survey):
    allowance = survey.budget * survey.step
    return {"survey": survey.key, "station": survey.station,
            "shared_detents": survey.budget, "max_added_milli_lux": allowance,
            "milli_lux_per_detent": survey.step,
            "attainable_pairs": (survey.budget + 1) * (survey.budget + 2) // 2,
            "neutral": Detents(0, 0).public(), "max_bank_difference_milli_lux": allowance}


def adjacent(survey, detents):
    steps = ((1, 0), (-1, 0), (0, 1), (0, -1), (1, -1), (-1, 1))
    for left, right in steps:
        l_next, r_next = detents.left + left, detents.right + right
        if l_next >= 0 and r_next >= 0 and l_next + r_next <= survey.budget:
            yield Detents(l_next, r_next)
