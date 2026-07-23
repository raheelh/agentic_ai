"""Makes every service's app package (and its test-fake helper modules)
importable in one process, so the integration tests below can wire multiple
real domain-agent tool registries/consumers together against a single
shared InMemoryEventBus -- exercising the actual cross-service choreography
(order -> kitchen -> delivery) without needing docker-compose running.
"""

import pathlib
import sys

_repo_root = pathlib.Path(__file__).resolve().parents[2]
_services = _repo_root / "services"

for service_dir_name, tests_dir_name in [
    ("guest-experience-agent", "tests"),
    ("kitchen-ops-agent", "tests"),
    ("pricing-promo-agent", "tests"),
    ("logistics-agent", "tests"),
    ("guest-care-agent", "tests"),
]:
    service_dir = _services / service_dir_name
    sys.path.insert(0, str(service_dir))
    sys.path.insert(0, str(service_dir / tests_dir_name))
