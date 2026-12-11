"""Exercise explicit bartender and pickup commands on a fresh loopback demo.

Run the Uvicorn server first. The script's acknowledgments are demo actions.
"""

import json
from argparse import ArgumentParser
from time import perf_counter
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from uuid import uuid4

from barbuddy.simulation.metrics import WaitStatistics


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--cycles", type=int, default=15)
    args = parser.parse_args()
    if urlsplit(args.url).hostname not in {"127.0.0.1", "localhost", "::1"}:
        parser.error("Use a loopback demo server")
    if args.cycles < 1:
        parser.error("--cycles must be positive")
    root = args.url.rstrip("/") + "/api/v1"

    def call(path: str, *, post: bool = False, body: dict | None = None):
        headers = {"Accept": "application/json"}
        if post:
            headers.update({"X-BarBuddy-Session": session, "Idempotency-Key": uuid4().hex})
        if body is not None:
            headers["Content-Type"] = "application/json"
        request = Request(
            root + path,
            data=json.dumps(body).encode() if body is not None else None,
            headers=headers,
            method="POST" if post else "GET",
        )
        with urlopen(request, timeout=15) as response:
            return json.load(response)

    state = call("/state")
    session = state["session_id"]
    if state["tickets"] or any(b["clocked_in"] for b in state["bartenders"]):
        parser.error("Start a fresh demo server or reset a cleared demo before running this script")

    def intake(ticket_id: str, *recipes: str):
        return call(
            "/tickets",
            post=True,
            body={
                "id": ticket_id,
                "server_id": "demo-server",
                "drinks": [{"definition_id": recipe} for recipe in recipes],
            },
        )

    def active(snapshot: dict):
        return next(
            (
                i
                for i in snapshot["instructions"]
                if i["bartender_id"] == "a" and i["state"] == "STARTED"
            ),
            None,
        )

    def done(instruction: dict):
        return call(f"/bartenders/a/instructions/{instruction['id']}/done", post=True)

    call("/bartenders/a/clock-in", post=True)
    intake_ms: list[float] = []
    done_ms: list[float] = []
    first_lifecycle = {}
    for n in range(1, args.cycles + 1):
        first, second = f"demo-{n}-a", f"demo-{n}-b"
        started = perf_counter()
        issued = intake(first, "margarita")
        intake_ms.append((perf_counter() - started) * 1000)
        instruction = active(issued)
        assert instruction is not None
        intake(second, "old-fashioned", "rum-coke")
        started = perf_counter()
        completed = done(instruction)
        done_ms.append((perf_counter() - started) * 1000)
        next_instruction = active(completed)
        assert next_instruction is not None and next_instruction["id"] != instruction["id"]
        ready = call("/pickup")
        assert any(t["id"] == first and t["state"] == "READY" for t in ready)
        collected = call(f"/tickets/{first}/collect", post=True)
        assert first not in {zone["ticket_id"] for zone in collected["zones"]}
        if n == 1:
            first_lifecycle = {
                "ticket": first,
                "issue_revision": issued["revision"],
                "done_and_next_instruction_revision": completed["revision"],
                "collection_revision": collected["revision"],
            }
        snapshot = collected
        while (instruction := active(snapshot)) is not None:
            snapshot = done(instruction)
        assert second in snapshot["ready_for_pickup_ticket_ids"]
        call(f"/tickets/{second}/collect", post=True)
    call("/bartenders/a/clock-out", post=True)

    def summary(samples: list[float]) -> dict:
        stats = WaitStatistics.from_seconds(samples)
        return {
            "n": len(samples),
            "median_ms": round(stats.median, 2),
            "p95_ms": round(stats.p95, 2),
            "max_ms": round(stats.maximum, 2),
        }

    print(
        json.dumps(
            {
                "first_lifecycle": first_lifecycle,
                "intake_to_first_instruction": summary(intake_ms),
                "done_to_next_instruction": summary(done_ms),
                "realized_metrics": call("/metrics"),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
