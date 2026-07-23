import pathlib
import sys

_here = pathlib.Path(__file__).resolve()
sys.path.insert(0, str(_here.parents[1]))  # service root, for `import guest_experience_app`
sys.path.insert(0, str(_here.parent))  # this tests/ dir, for `import ge_fakes` (helper modules
# are given a globally-unique name across services precisely so this pattern
# never collides when the whole monorepo's tests run in one pytest process).
