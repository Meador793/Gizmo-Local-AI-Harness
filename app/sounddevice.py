from types import SimpleNamespace as N
default = N(device=None)
def query_devices(kind=None): return [] if kind is None else {"hostapi": 0}
