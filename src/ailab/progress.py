"""Progress summary: what the learner has done, as plain exportable data.

WHY a separate module: the home page, ``ailab export-progress`` and (later) the
certificate-style summary all need the same facts. Computing them in one pure
function keeps those views consistent with each other.
"""

from __future__ import annotations

from datetime import UTC, datetime

from pydantic import BaseModel

from ailab import __version__
from ailab.labs.loader import LabCatalog
from ailab.store import Store


class ChallengeSummary(BaseModel):
    id: str
    title: str
    solved_at: str | None
    fix_verified_at: str | None
    hints_revealed: int
    engine: str | None


class LabSummary(BaseModel):
    id: str
    title: str
    track: int
    challenges: list[ChallengeSummary]
    quiz_score: int | None
    quiz_total: int | None

    @property
    def solved(self) -> int:
        return sum(1 for challenge in self.challenges if challenge.solved_at)


class ProgressSummary(BaseModel):
    """The exported document. Deliberately free of anything machine-identifying."""

    app_version: str
    exported_at: str
    challenges_total: int
    challenges_solved: int
    fixes_verified: int
    labs: list[LabSummary]


def build_progress_summary(store: Store, catalog: LabCatalog) -> ProgressSummary:
    """Join stored progress with the catalog so unsolved challenges are listed too."""
    progress = {(entry.lab_id, entry.challenge_id): entry for entry in store.progress()}
    quizzes = {result.lab_id: result for result in store.quiz_results()}
    labs: list[LabSummary] = []
    for lab in catalog.labs.values():
        manifest = lab.manifest
        challenges = []
        for challenge in manifest.challenges:
            entry = progress.get((manifest.id, challenge.id))
            challenges.append(
                ChallengeSummary(
                    id=challenge.id,
                    title=challenge.title,
                    solved_at=entry.solved_at if entry else None,
                    fix_verified_at=entry.fix_verified_at if entry else None,
                    hints_revealed=entry.hints_revealed if entry else 0,
                    engine=entry.engine if entry else None,
                )
            )
        quiz = quizzes.get(manifest.id)
        labs.append(
            LabSummary(
                id=manifest.id,
                title=manifest.title,
                track=manifest.track,
                challenges=challenges,
                quiz_score=quiz.score if quiz else None,
                quiz_total=quiz.total if quiz else None,
            )
        )
    all_challenges = [challenge for lab in labs for challenge in lab.challenges]
    return ProgressSummary(
        app_version=__version__,
        exported_at=datetime.now(UTC).isoformat(timespec="seconds"),
        challenges_total=len(all_challenges),
        challenges_solved=sum(1 for c in all_challenges if c.solved_at),
        fixes_verified=sum(1 for c in all_challenges if c.fix_verified_at),
        labs=labs,
    )
