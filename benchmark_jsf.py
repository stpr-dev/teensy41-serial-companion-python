import time
from jsf import Jsf32


def main():
    num_samples: int = 1000000
    seed: int = 42
    jsf = Jsf32(seed=seed)

    deltas = []
    cache_buster = 0
    for _ in range(num_samples):
        start_time = time.perf_counter_ns()
        val = jsf()
        end_time = time.perf_counter_ns()
        cache_buster += val
        cache_buster &= 0xFFFFFFFF
        deltas.append(end_time - start_time)

    avg_time_ns = sum(deltas) / num_samples
    print(f"Average time per sample: {avg_time_ns} ns")
    min_time_ns = min(deltas)
    max_time_ns = max(deltas)
    print(f"Minimum time per sample: {min_time_ns} ns")
    print(f"Maximum time per sample: {max_time_ns} ns")


if __name__ == "__main__":
    main()