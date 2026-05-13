#!/usr/bin/env python3
"""
benchmark.py – автоматичний запуск vm_sim з різними параметрами.

Перевіряє три гіпотези:
  1. Вплив розміру робочого набору (window) на частоту промахів
  2. Вплив кількості фізичних фреймів на частоту промахів
  3. Порівняння алгоритмів Random vs NRU
"""

import subprocess
import sys
import re
from pathlib import Path

SCRIPT = Path(__file__).parent / "main.py"
PYTHON = sys.executable

# ─── кольори для термінала ──────────────────────────────────────────────────
GREEN  = "\033[92m"
YELLOW = "\033[93m"
CYAN   = "\033[96m"
BOLD   = "\033[1m"
RESET  = "\033[0m"
SEP    = "─" * 60


def run_sim(**kwargs) -> dict:
    """Запускає симулятор з переданими параметрами, повертає словник метрик."""
    cmd = [PYTHON, str(SCRIPT)]
    for key, val in kwargs.items():
        cmd += [f"--{key.replace('_', '-')}", str(val)]

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"[ERROR] {result.stderr}")
        sys.exit(1)

    out = result.stdout
    metrics = {}

    patterns = {
        "fault_rate":       r"Відмов на 1000\s+:\s+([\d.]+)",
        "faults":           r"Сторінкових відмов\s+:\s+(\d+)",
        "accesses":         r"Всього звернень\s+:\s+(\d+)",
        "clean_evictions":  r"Виштовхувань чистих\s+:\s+(\d+)",
        "dirty_evictions":  r"Виштовхувань брудних\s+:\s+(\d+)",
        "resident":         r"Резидентних сторінок\s+:\s+(\d+)/",
    }
    for name, pattern in patterns.items():
        m = re.search(pattern, out)
        metrics[name] = float(m.group(1)) if m else 0.0

    return metrics


def print_header(title: str):
    print(f"\n{BOLD}{CYAN}{SEP}{RESET}")
    print(f"{BOLD}{CYAN}  {title}{RESET}")
    print(f"{BOLD}{CYAN}{SEP}{RESET}")


def print_table_row(label: str, metrics: dict, highlight: bool = False):
    color = YELLOW if highlight else ""
    print(
        f"  {color}{label:<30}"
        f"  {metrics['fault_rate']:>10.3f}"
        f"  {int(metrics['faults']):>8}"
        f"  {int(metrics['clean_evictions']):>10}"
        f"  {int(metrics['dirty_evictions']):>10}{RESET}"
    )


def print_table_header():
    print(f"\n  {'Параметри':<30}  {'Відмов/1000':>10}  {'Відмов':>8}"
          f"  {'Чист.вишт.':>10}  {'Бруд.вишт.':>10}")
    print(f"  {'─'*30}  {'─'*10}  {'─'*8}  {'─'*10}  {'─'*10}")


# 1. Вплив розміру робочого набору

def experiment_window_size():
    print_header("Первірка 1: Вплив розміру робочого набору (window)")
    print(f"  Фіксовані параметри: frames=32, procs=4, pages=128, policy=nru")
    print(f"  Очікування: зі збільшенням window → fault_rate зростає\n")

    window_sizes = [4, 8, 16, 32]
    results = []

    for ws in window_sizes:
        print(f"  Запуск window={ws}...", end=" ", flush=True)
        m = run_sim(policy="nru", frames=32, procs=4, pages=128,
                    window=ws, shift=300, quantum=75,
                    lifetime=8000, total=80_000, scan=100,
                    write_prob=0.35, seed=42)
        results.append((ws, m))
        print(f"fault_rate={m['fault_rate']:.3f}")

    print_table_header()
    prev_rate = None
    for ws, m in results:
        trend = ""
        if prev_rate is not None:
            trend = f" ↑" if m['fault_rate'] > prev_rate else " ↓"
        print_table_row(f"window={ws}{trend}", m, highlight=(ws == 32))
        prev_rate = m['fault_rate']

    # перевірка гіпотези
    rates = [m['fault_rate'] for _, m in results]
    if rates[-1] > rates[0]:
        print(f"\n  {GREEN}✓ Гіпотеза підтверджена: fault_rate зріс"
              f" з {rates[0]:.3f} до {rates[-1]:.3f}{RESET}")
    else:
        print(f"\n  Результат: fault_rate змінився з {rates[0]:.3f} до {rates[-1]:.3f}")

    return results


# 2. Вплив кількості фізичних фреймів

def experiment_frames():
    print_header("Перевірка 2: Вплив кількості фізичних фреймів (frames)")
    print(f"  Фіксовані параметри: window=8, procs=4, pages=128, policy=nru")
    print(f"  Очікування: зі збільшенням frames → fault_rate зменшується\n")

    frame_counts = [8, 16, 32, 64]
    results = []

    for fr in frame_counts:
        print(f"  Запуск frames={fr}...", end=" ", flush=True)
        m = run_sim(policy="nru", frames=fr, procs=4, pages=128,
                    window=8, shift=300, quantum=75,
                    lifetime=8000, total=80_000, scan=100,
                    write_prob=0.35, seed=42)
        results.append((fr, m))
        print(f"fault_rate={m['fault_rate']:.3f}")

    print_table_header()
    prev_rate = None
    for fr, m in results:
        trend = ""
        if prev_rate is not None:
            trend = " ↓" if m['fault_rate'] < prev_rate else " ↑"
        print_table_row(f"frames={fr}{trend}", m, highlight=(fr == 64))
        prev_rate = m['fault_rate']

    rates = [m['fault_rate'] for _, m in results]
    if rates[-1] < rates[0]:
        print(f"\n  {GREEN}✓ Гіпотеза підтверджена: fault_rate знизився"
              f" з {rates[0]:.3f} до {rates[-1]:.3f}{RESET}")
    else:
        print(f"\n  Результат: fault_rate змінився з {rates[0]:.3f} до {rates[-1]:.3f}")

    return results


# 3. Порівняння Random vs NRU

def experiment_algorithms():
    print_header("Перевірка 3: Порівняння алгоритмів Random vs NRU")
    print(f"  Очікування: NRU має менше fault_rate та менше брудних виштовхувань\n")

    configs = [
        ("random", 16, 32),
        ("nru",    16, 32),
        ("random",  8, 64),
        ("nru",     8, 64),
    ]
    results = []

    for policy, ws, fr in configs:
        label = f"{policy.upper():>6}, window={ws}, frames={fr}"
        print(f"  Запуск {label}...", end=" ", flush=True)
        m = run_sim(policy=policy, frames=fr, procs=4, pages=128,
                    window=ws, shift=300, quantum=75,
                    lifetime=8000, total=80_000, scan=100,
                    write_prob=0.35, seed=42)
        results.append((label, policy, m))
        print(f"fault_rate={m['fault_rate']:.3f}")

    print_table_header()
    for label, policy, m in results:
        highlight = (policy == "nru")
        print_table_row(label, m, highlight=highlight)

    # порівняння попарно
    print(f"\n  Порівняння (window=16, frames=32):")
    r_rate = results[0][2]['fault_rate']
    n_rate = results[1][2]['fault_rate']
    diff = r_rate - n_rate
    winner = "NRU" if n_rate < r_rate else "Random"
    print(f"    Random: {r_rate:.3f}   NRU: {n_rate:.3f}"
          f"   різниця: {abs(diff):.3f}  → {GREEN}{winner} краще{RESET}")

    print(f"\n  Порівняння (window=8, frames=64):")
    r_rate2 = results[2][2]['fault_rate']
    n_rate2 = results[3][2]['fault_rate']
    diff2 = r_rate2 - n_rate2
    winner2 = "NRU" if n_rate2 < r_rate2 else "Random"
    print(f"    Random: {r_rate2:.3f}   NRU: {n_rate2:.3f}"
          f"   різниця: {abs(diff2):.3f}  → {GREEN}{winner2} краще{RESET}")

    return results


# Головна функція

def main():
    print(f"\n{BOLD}{'═'*60}")
    print("Тестува  ння")
    print(f"{'═'*60}{RESET}")

    experiment_window_size()
    experiment_frames()
    experiment_algorithms()

    print(f"\n{BOLD}{GREEN}{'═'*60}")
    print("  Всі перевірки завершені.")
    print(f"{'═'*60}{RESET}\n")


if __name__ == "__main__":
    main()
