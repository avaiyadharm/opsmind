"""Compare process ranking on identical synthetic process rows."""
import heapq
import json
import random
import statistics
import timeit
from operator import itemgetter


def main() -> None:
    rng = random.Random(42)
    rows = [{"cpu_percent": rng.randrange(100), "memory_percent": rng.randrange(100), "pid": i} for i in range(4000)]
    metrics = ("cpu_percent", "memory_percent")

    def full_sort():
        return [sorted(rows, key=itemgetter(metric), reverse=True)[:10] for metric in metrics]

    def heap_select():
        return [heapq.nlargest(10, rows, key=itemgetter(metric)) for metric in metrics]

    assert full_sort() == heap_select()
    elapsed = {fn.__name__: statistics.median(timeit.repeat(fn, repeat=7, number=100)) * 10
               for fn in (full_sort, heap_select)}
    print(json.dumps({"median_ms_per_run": elapsed, "processes": len(rows), "top_per_metric": 10, "seed": 42}, indent=2))


if __name__ == "__main__":
    main()
