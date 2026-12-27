"""Optional offline benchmark. It does not read game memory or access network."""
from pathlib import Path
import tempfile
import time
from engine import Event, PartyConfig, PartyStats


def benchmark(n=100_000):
    cfg=PartyConfig('Tu', [], {})
    with tempfile.TemporaryDirectory() as temp:
        s=PartyStats(cfg, Path(temp)/'events.sqlite3')
        t=time.perf_counter()
        for k in range(0, n, 2000):
            s.add_many([Event(100+j,'Tu','damage',10,'Pierce','bat')
                        for j in range(k,min(k+2000,n))])
        write=time.perf_counter()-t
        s.report(now=100+n)
        start=time.perf_counter()
        for _ in range(1000): s.report(now=100+n+2)
        ms=1000*(time.perf_counter()-start)/1000
        print(f'{n:,} eventos; entrada+SQLite={write:.2f}s; report() médio={ms:.4f} ms; total={s.report(100+n)["totals"]["Tu"]["damage"]:,}')
        s.close()


if __name__=='__main__': benchmark()
