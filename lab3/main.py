#!/usr/bin/env python3
"""
vm_sim – симулятор підкачки сторінок.

Підтримувані алгоритми заміщення:
  random  – випадковий вибір жертви
  nru     – Not Recently Used (4 класи за бітами accessed/dirty)

Запуск з парсером параметрів:
  python main.py [--policy nru] [--frames 32] [--procs 4] ...
  python main.py --help
"""

import argparse
import random
import sys

from scheduler import MemoryManager

# ─── Значення за замовчуванням ─────────────────────────────────────────────
DEFAULT = dict(
    policy       = "nru",
    frames       = 48,
    procs        = 8,
    pages        = 128,
    window       = 8,
    shift        = 300,
    quantum      = 50,
    lifetime     = 5000,
    total        = 50_000,
    scan         = 100,
    write_prob   = 0.3,
    seed         = 1,
)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Симулятор заміщення сторінок: Random / NRU",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--policy",     choices=["random", "nru"], default=DEFAULT["policy"],
                   help="алгоритм заміщення")
    p.add_argument("--frames",     type=int,   default=DEFAULT["frames"],
                   help="кількість фізичних фреймів")
    p.add_argument("--procs",      type=int,   default=DEFAULT["procs"],
                   help="максимальна кількість одночасних процесів")
    p.add_argument("--pages",      type=int,   default=DEFAULT["pages"],
                   help="кількість віртуальних сторінок на процес")
    p.add_argument("--window",     type=int,   default=DEFAULT["window"],
                   help="розмір «гарячого» вікна локальності")
    p.add_argument("--shift",      type=int,   default=DEFAULT["shift"],
                   help="звернень між зсувами вікна локальності")
    p.add_argument("--quantum",    type=int,   default=DEFAULT["quantum"],
                   help="квант часу (звернень) для round-robin")
    p.add_argument("--lifetime",   type=int,   default=DEFAULT["lifetime"],
                   help="бюджет звернень одного процесу")
    p.add_argument("--total",      type=int,   default=DEFAULT["total"],
                   help="загальна кількість звернень симуляції")
    p.add_argument("--scan",       type=int,   default=DEFAULT["scan"],
                   help="інтервал фонового скану (0 = вимкн.)")
    p.add_argument("--write-prob", type=float, default=DEFAULT["write_prob"],
                   dest="write_prob", help="частка записів (0.0–1.0)")
    p.add_argument("--seed",       type=int,   default=DEFAULT["seed"],
                   help="зерно генератора псевдовипадкових чисел")
    p.add_argument("--verbose",    action="store_true",
                   help="докладний журнал подій")
    return p


def print_report(args, mgr: MemoryManager,
                 completed: list[tuple[int, int, int]]):
    """Виводить підсумковий звіт симуляції."""
    c = mgr.counters
    SEP = "─" * 55

    print(SEP)
    print("  ЗВІТ СИМУЛЯТОРА ПІДКАЧКИ СТОРІНОК")
    print(SEP)
    print(f"  Алгоритм              : {args.policy.upper()}")
    print(f"  Фізичних фреймів      : {args.frames}")
    print(f"  Макс. процесів        : {args.procs}")
    print(f"  Сторінок / процес     : {args.pages}")
    print(f"  Вікно локальності     : {args.window}")
    print(f"  Інтервал зсуву вікна  : {args.shift}")
    print(f"  Квант                 : {args.quantum}")
    print(f"  Бюджет процесу        : {args.lifetime}")
    print(f"  Інтервал сканування   : {args.scan}")
    print(f"  Частка записів        : {args.write_prob:.0%}")
    print(f"  Зерно RNG             : {args.seed}")
    print(SEP)
    print(f"  Всього звернень       : {c.accesses}")
    print(f"    читань              : {c.reads}")
    print(f"    записів             : {c.writes}")
    print(f"  Сторінкових відмов    : {c.faults}")
    print(f"  Відмов на 1000        : {c.fault_rate():.3f}")
    print(f"  Виштовхувань чистих   : {c.clean_evictions}")
    print(f"  Виштовхувань брудних  : {c.dirty_evictions}")
    print(f"  Фонових сканувань     : {c.clock_ticks}")
    print(f"  Резидентних сторінок  : {mgr.resident_pages()}/{args.frames}")
    print(f"  Сторінок на диску     : {mgr.swapped_pages()}")
    print(SEP)
    print(f"  {'PID':>4}  {'Звернень':>10}  {'Відмов':>8}  {'Відмов/1000':>12}")
    print(f"  {'───':>4}  {'────────':>10}  {'──────':>8}  {'───────────':>12}")
    for pid, steps, faults in sorted(completed):
        rate = 1000.0 * faults / max(steps, 1)
        print(f"  {pid:>4}  {steps:>10}  {faults:>8}  {rate:>12.3f}")
    print(SEP)


def main():
    parser = build_parser()
    args = parser.parse_args()

    if args.write_prob < 0.0 or args.write_prob > 1.0:
        parser.error("--write-prob must be between 0.0 and 1.0")

    rng = random.Random(args.seed)

    mgr = MemoryManager(
        num_frames  = args.frames,
        policy      = args.policy,
        scan_period = args.scan,
        rng         = rng,
        verbose     = args.verbose,
    )

    mgr.simulate(
        max_tasks      = args.procs,
        num_pages      = args.pages,
        window         = args.window,
        shift_interval = args.shift,
        lifetime       = args.lifetime,
        quantum        = args.quantum,
        write_prob     = args.write_prob,
        total_accesses = args.total,
    )

    completed = [
        (t.pid, t.step_count, t.fault_count)
        for t in mgr.tasks
    ]
    print_report(args, mgr, completed)


if __name__ == "__main__":
    main()
