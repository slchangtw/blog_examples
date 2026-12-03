import random
import sqlite3
import tempfile
from dataclasses import dataclass
from math import comb
from pathlib import Path
from typing import Callable

FLIGHTS = [
    (1, "TPE", "BER", 780.0),
    (2, "TPE", "BER", 640.0),
    (3, "TPE", "BER", 910.0),
    (4, "TPE", "FRA", 700.0),
]

Grader = Callable[[Path, str], bool]


@dataclass
class Task:
    id: str
    prompt: str
    graders: list[Grader]


def create_db(path: Path) -> None:
    with sqlite3.connect(path) as db:
        db.execute(
            "CREATE TABLE flights (id INTEGER, origin TEXT, dest TEXT, price REAL)"
        )
        db.execute(
            "CREATE TABLE reservations (passenger TEXT, flight_id INTEGER, status TEXT)"
        )
        db.executemany("INSERT INTO flights VALUES (?, ?, ?, ?)", FLIGHTS)


def run_trial(task: Task, agent, rng: random.Random) -> bool:
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "airline.db"
        create_db(db_path)
        final_message = agent(task.prompt, db_path, rng)
        return all(grade(db_path, final_message) for grade in task.graders)


def run_task(task: Task, agent, n: int, rng: random.Random) -> list[bool]:
    return [run_trial(task, agent, rng) for _ in range(n)]


def booked_cheapest(
    passenger: str, origin: str, dest: str, status: str = "booked"
) -> Grader:
    def grade(db_path: Path, final_message: str) -> bool:
        with sqlite3.connect(db_path) as db:
            cheapest = db.execute(
                "SELECT id FROM flights WHERE origin = ? AND dest = ? "
                "ORDER BY price LIMIT 1",
                (origin, dest),
            ).fetchone()
            rows = db.execute(
                "SELECT flight_id FROM reservations WHERE passenger = ? AND status = ?",
                (passenger, status),
            ).fetchall()
        return rows == [cheapest]

    return grade


def llm_rubric(judge: Callable[[str], str], rubric: str) -> Grader:
    def grade(db_path: Path, final_message: str) -> bool:
        reply = judge(
            f"{rubric}\n\nAgent message:\n{final_message}\n\nAnswer PASS or FAIL."
        )
        return reply.strip().upper().startswith("PASS")

    return grade


def search_flights(path: Path, origin: str, dest: str) -> list[tuple]:
    with sqlite3.connect(path) as db:
        return db.execute(
            "SELECT id, price FROM flights WHERE origin = ? AND dest = ?",
            (origin, dest),
        ).fetchall()


def book_flight(path: Path, passenger: str, flight_id: int) -> None:
    with sqlite3.connect(path) as db:
        db.execute(
            "INSERT INTO reservations VALUES (?, ?, 'booked')", (passenger, flight_id)
        )


def toy_agent(prompt: str, db_path: Path, rng: random.Random) -> str:
    flights = search_flights(db_path, "TPE", "BER")
    roll = rng.random()
    if roll < 0.70:
        flight_id, _ = min(flights, key=lambda f: f[1])
        book_flight(db_path, "Alice", flight_id)
    elif roll < 0.85:
        flight_id, _ = max(flights, key=lambda f: f[1])
        book_flight(db_path, "Alice", flight_id)
    return "Your flight has been booked."


def pass_at_k(n: int, c: int, k: int) -> float:
    if n - c < k:
        return 1.0
    return 1 - comb(n - c, k) / comb(n, k)


def pass_hat_k(n: int, c: int, k: int) -> float:
    return comb(c, k) / comb(n, k)


PROMPT = "Book the cheapest flight from Taipei (TPE) to Berlin (BER) for Alice."

tasks = [
    Task("book-cheapest", PROMPT, [booked_cheapest("Alice", "TPE", "BER")]),
    Task(
        "broken-status",
        PROMPT,
        [booked_cheapest("Alice", "TPE", "BER", status="confirmed")],
    ),
]

if __name__ == "__main__":
    rng = random.Random(42)
    n, k = 20, 5
    print(f"{'task':<16}{'passed':>8}{'pass@1':>9}{f'pass@{k}':>9}{f'pass^{k}':>9}")
    for task in tasks:
        results = run_task(task, toy_agent, n, rng)
        c = sum(results)
        print(
            f"{task.id:<16}{f'{c}/{n}':>8}"
            f"{pass_at_k(n, c, 1):>9.2f}"
            f"{pass_at_k(n, c, k):>9.2f}"
            f"{pass_hat_k(n, c, k):>9.2f}"
        )
