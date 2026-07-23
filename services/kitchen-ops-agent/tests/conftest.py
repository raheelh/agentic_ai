import pathlib
import sys

_here = pathlib.Path(__file__).resolve()
sys.path.insert(0, str(_here.parents[1]))  # service root, for `import kitchen_ops_app`
sys.path.insert(0, str(_here.parent))  # this tests/ dir, for `import ko_fakes`
