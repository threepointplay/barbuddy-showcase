"""Original synthetic fixtures used by the atomic commitment tests.

Planner-dependent integration cases are withheld.
"""

from datetime import UTC, datetime, timedelta

from barbuddy.catalog import sample_catalog
from barbuddy.domain import (
    BarState,
    Bartender,
    Drink,
    Equipment,
    EquipmentJob,
    Instruction,
    InstructionType,
    Ticket,
    Zone,
)
from barbuddy.execution import ExecutionController

NOW = datetime(2026, 11, 25, tzinfo=UTC)
CATALOG = sample_catalog()


def equipment_bar(capacity: int = 1, count: int = 2) -> ExecutionController:
    duration = CATALOG.get("pina-colada").preparation.estimated_unattended_seconds
    ctl = ExecutionController(
        BarState(
            tickets=tuple(
                Ticket(f"t{n}", NOW, (Drink(f"d{n}", f"t{n}", "pina-colada"),))
                for n in range(count)
            ),
            bartenders=(Bartender("a", True), Bartender("b", True)),
            zones=tuple(Zone(f"z{n}") for n in range(count)),
            equipment=(Equipment("blender", "blender", capacity),),
            equipment_jobs=tuple(
                EquipmentJob(f"j{n}", "blender", (f"d{n}",), timedelta(seconds=duration))
                for n in range(count)
            ),
        )
    )
    ctl.reserve_zone("t0", "z0")
    return ctl


def start(n: int) -> Instruction:
    return Instruction(
        f"start{n}",
        InstructionType.START_EQUIPMENT,
        (f"d{n}",),
        "Start",
        equipment_job_id=f"j{n}",
    )
