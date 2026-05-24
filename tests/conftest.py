import sys
import os

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_CORE = os.path.join(_ROOT, "core")
_SIN  = os.path.join(_ROOT, "agents", "sin")
_COS  = os.path.join(_ROOT, "agents", "cos")
_VIZ        = os.path.join(_ROOT, "agents", "viz")
_RELWORK    = os.path.join(_ROOT, "agents", "relwork")
_HYPOTHESIS = os.path.join(_ROOT, "agents", "hypothesis")
_UI         = os.path.join(_ROOT, "ui")

for _p in (_ROOT, _CORE, _SIN, _COS, _VIZ, _RELWORK, _HYPOTHESIS, _UI):
    if _p not in sys.path:
        sys.path.insert(0, _p)
