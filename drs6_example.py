"""Расчёт для отчёта о классическом VMware DRS 6.x.

Три независимых примера с синтетическими исходными данными. Первый использует
целые ГГц. Второй считает один шаг по заранее заданным entitlement ВМ. Третий
проверяет разницу загрузки двух хостов по CPU. Запуск: python3 drs6_example.py
"""

from statistics import pstdev


def show_divvy():
    """Распределение резерва пула между двумя дочерними ВМ, шаг 1 ГГц."""
    budget = 8
    demands = (3, 7)
    shares = (1, 1)
    allocations = [2, 2]  # Начальные резервации ВМ, ГГц.
    # В этом примере суммарный спрос выше бюджета. Верхняя граница равна
    # спросу каждой ВМ, её настроенный limit не ограничивает распределение.
    while sum(allocations) < budget:
        eligible = [i for i, value in enumerate(allocations) if value < demands[i]]
        recipient = min(eligible, key=lambda i: allocations[i] / shares[i])
        allocations[recipient] += 1
    print(f"Divvy: из {budget} ГГц при спросе {demands} ВМ получили {tuple(allocations)} ГГц.")


def measure(loads, capacities, weights):
    """Возвращает N по хостам, σ популяции для каждого ресурса и взвешенную I."""
    cpu = tuple(load[0] / cap[0] for load, cap in zip(loads, capacities))
    ram = tuple(load[1] / cap[1] for load, cap in zip(loads, capacities))
    cpu_sigma, ram_sigma = pstdev(cpu), pstdev(ram)
    imbalance = weights[0] * cpu_sigma + weights[1] * ram_sigma
    return cpu, ram, cpu_sigma, ram_sigma, imbalance


def simulate_move(loads, source, target, vm):
    """Перенос CPU и RAM entitlement одной ВМ в копии исходного размещения."""
    projected = list(loads)
    projected[source] = tuple(a - b for a, b in zip(loads[source], vm))
    projected[target] = tuple(a + b for a, b in zip(loads[target], vm))
    return projected


def migration_economics(cycle_s, copy_s, stable_s, during_copy, after_copy):
    """Интеграл эффекта в CPU·с. Пары скоростей заданы для текущего и худшего спроса."""
    horizon = max(cycle_s, copy_s, stable_s)
    phases = (
        (min(copy_s, stable_s), during_copy[0]),
        (max(copy_s - stable_s, 0), during_copy[1]),
        (max(stable_s - copy_s, 0), after_copy[0]),
        (horizon - max(copy_s, stable_s), after_copy[1]),
    )
    gains = [seconds * cores for seconds, cores in phases]
    return sum(max(gain, 0) for gain in gains), sum(max(-gain, 0) for gain in gains)


def show_balancing_step():
    hosts = ("A", "B", "C")
    capacities = [(100, 100), (100, 100), (100, 100)]  # ГГц CPU, ГиБ RAM.
    loads = [(120, 60), (50, 50), (80, 55)]  # Суммы entitlement хостов.
    vms = {"X": (35, 5), "Y": (20, 10)}  # Обе ВМ включены в нагрузку A.
    # Остальные ВМ закреплены. Для X совместим только B, для Y — B и C.
    # Для каждой допустимой пары заданы времена и изменение обслуженного CPU
    # в долях ядра во время и после копирования. После утраты стабильности
    # в примере исчезает выигрыш, а стоимость продолжающегося копирования остаётся.
    alternatives = {
        ("X", 1): migration_economics(300, 20, 60, (-0.6, -0.6), (0.2, 0)),
        ("Y", 1): migration_economics(300, 10, 55, (-0.3, -0.3), (0.2, 0)),
        ("Y", 2): migration_economics(300, 10, 35, (-0.2, -0.2), (0.2, 0)),
    }
    source = 0
    # На A значение N_CPU=1.20, а N_RAM <= 1 на всех хостах.
    # Нормируем отношение 3:1 и сохраняем веса исходного снимка для сравнения.
    weights = (0.75, 0.25)
    target_imbalance = 0.12
    cpu, ram, cpu_sigma, ram_sigma, initial = measure(loads, capacities, weights)
    print("\nКлассический баланс. Порядок хостов A, B, C. Ёмкость каждого 100 ГГц / 100 ГиБ.")
    print(f"Исходные N_CPU={cpu}, N_RAM={ram}. Веса CPU/RAM={weights}.")
    print(f"σ_CPU={cpu_sigma:.6f}, σ_RAM={ram_sigma:.6f}, I={initial:.6f}, T={target_imbalance:.2f}.")
    print("Ход       σ_CPU     σ_RAM        I'        ΔI   Польза  Цена  Решение")
    candidates = []
    for (name, destination), (benefit, cost) in alternatives.items():
        projected = simulate_move(loads, source, destination, vms[name])
        score = measure(projected, capacities, weights)
        delta = initial - score[-1]
        candidates.append((delta, name, destination, benefit, cost, score))

    best = None
    for delta, name, destination, benefit, cost, score in sorted(candidates, reverse=True):
        if benefit <= cost:
            decision = "польза ≤ цены"
        elif delta <= 0:
            decision = "нет улучшения"
        elif best is None:
            best = score
            decision = "выбран"
        else:
            decision = "меньший ΔI"
        _, _, cpu_sigma, ram_sigma, resulting = score
        move = f"{name} A→{hosts[destination]}"
        print(f"{move:<7} {cpu_sigma:8.6f}  {ram_sigma:8.6f}  {resulting:8.6f}  "
              f"{delta:8.6f}  {benefit:6.1f}  {cost:4.1f}  {decision}")
    if best is not None:
        cpu, ram, _, _, resulting = best
        print(f"Итог шага: N_CPU={cpu}, N_RAM={ram}, I={resulting:.6f} (T={target_imbalance:.2f}).")


def show_pairwise():
    # Здесь околопороговые сравнения выполняются в целых процентных пунктах.
    # Условный перенос разгружает первый хост и нагружает второй ровно на 5 п.п.
    threshold_pp, target_sigma = 20, 0.10
    before = (66, 45, 55, 55)
    after = (before[0] - 5, before[1] + 5, *before[2:])
    print(f"\nПопарная проверка CPU при T_σ={target_sigma:.2f} и пороге {threshold_pp} п.п.")
    for label, usage in (("До", before), ("После", after), ("Граница", (65, 45, 55, 55))):
        gap = max(usage) - min(usage)
        sigma = pstdev(usage) / 100
        triggered = "да" if gap > threshold_pp else "нет"
        print(f"{label:<7} {usage} %: σ={sigma:.6f}, размах {gap} п.п., размах > {threshold_pp}: {triggered}.")


if __name__ == "__main__":
    show_divvy()
    show_balancing_step()
    show_pairwise()
