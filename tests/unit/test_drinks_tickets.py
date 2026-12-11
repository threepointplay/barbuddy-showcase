"""Core invariants for drink and ticket progression."""

from datetime import UTC, datetime

import pytest

from barbuddy.domain import Drink, DrinkState, Ticket, TicketState


def make_ticket() -> Ticket:
    drinks = tuple(
        Drink(id=f"d{i}", ticket_id="t1", definition_id="margarita") for i in range(1, 4)
    )
    return Ticket(id="t1", arrived_at=datetime(2026, 11, 17, tzinfo=UTC), drinks=drinks)


def test_ticket_starts_not_started() -> None:
    ticket = make_ticket()
    assert ticket.state is TicketState.NOT_STARTED


def test_first_display_starts_ticket_without_mutating_original() -> None:
    original = make_ticket()
    updated = original.with_drink(original.drinks[0].start())
    assert original.state is TicketState.NOT_STARTED
    assert updated.state is TicketState.STARTED
    assert updated.drinks[0].state is DrinkState.STARTED


def test_ticket_ready_only_when_every_drink_ready() -> None:
    ticket = make_ticket()
    for index in range(3):
        drink = ticket.drinks[index]
        ticket = ticket.with_drink(drink.start())
        ticket = ticket.with_drink(ticket.drinks[index].mark_ready())
        expected = TicketState.READY if index == 2 else TicketState.STARTED
        assert ticket.state is expected


def test_drink_cannot_be_ready_before_started() -> None:
    with pytest.raises(ValueError, match="Cannot mark drink ready"):
        make_ticket().drinks[0].mark_ready()


def test_drink_cannot_start_twice() -> None:
    with pytest.raises(ValueError, match="Cannot start drink"):
        make_ticket().drinks[0].start().start()


def test_duplicate_drink_id_rejected() -> None:
    ticket = make_ticket()
    with pytest.raises(ValueError, match="Duplicate drink IDs"):
        Ticket(id="t1", arrived_at=ticket.arrived_at, drinks=(ticket.drinks[0], ticket.drinks[0]))


def test_drink_from_another_ticket_rejected() -> None:
    ticket = make_ticket()
    foreign = Drink(id="foreign", ticket_id="t2", definition_id="beer")
    with pytest.raises(ValueError, match="containing ticket"):
        Ticket(id="t1", arrived_at=ticket.arrived_at, drinks=(foreign,))
    with pytest.raises(ValueError, match="does not belong"):
        ticket.with_drink(foreign)


def test_cannot_change_drink_definition_during_status_update() -> None:
    ticket = make_ticket()
    changed = Drink(id="d1", ticket_id="t1", definition_id="beer", state=DrinkState.STARTED)
    with pytest.raises(ValueError, match="identity or modifiers"):
        ticket.with_drink(changed)


def test_cannot_skip_drink_started_state() -> None:
    ticket = make_ticket()
    changed = Drink(id="d1", ticket_id="t1", definition_id="margarita", state=DrinkState.READY)
    with pytest.raises(ValueError, match="skip STARTED"):
        ticket.with_drink(changed)


def test_all_ready_is_distinct_from_collected() -> None:
    ticket = make_ticket()
    for drink in ticket.drinks:
        ticket = ticket.with_drink(drink.start())
        ticket = ticket.with_drink(ticket.drinks[int(drink.id[1:]) - 1].mark_ready())
    assert ticket.state is TicketState.READY
    assert not hasattr(ticket, "collected_at")
