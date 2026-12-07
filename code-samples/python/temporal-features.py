# BarBuddy proprietary source excerpt. For evaluation only. See NOTICE.md.
# ObservationHistory method excerpt. Domain records, history validation, UTC conversion,
# and downstream feature construction are omitted.
from __future__ import annotations

from datetime import datetime


class ObservationHistory:
    def snapshot_at(self, cutoff: datetime) -> ObservationSnapshot:
        cutoff = utc(cutoff)
        return ObservationSnapshot(
            self.window,
            cutoff,
            tuple(o for o in self.orders if o.observed_at <= cutoff),
            tuple(r for r in self.reservation_updates if r.observed_at <= cutoff),
            None
            if self.seatings is None
            else tuple(s for s in self.seatings if s.observed_at <= cutoff),
            tuple(gap for gap in self.pos_gaps if gap.observed_at <= cutoff),
        )
