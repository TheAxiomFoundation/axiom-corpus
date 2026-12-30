"""CI-only pytest plugin. Partition the normal collection by repository path."""

import os
from zlib import crc32

from xdist.scheduler.loadfile import LoadFileScheduling

SIGNING = "tests/test_sign_release_scopes_script.py"


def group_for(path: str) -> str:
    # Signing accounts for about a quarter of all worker time. Give that
    # runner about a third of the remaining files, stable across additions.
    return "signing" if path == SIGNING or crc32(path.encode()) % 3 == 1 else "other"


def pytest_collection_modifyitems(config, items):
    group = os.environ["CI_TEST_GROUP"]
    selected, rest = [], []
    for item in items:
        path = item.nodeid.partition("::")[0]
        (selected if group_for(path) == group else rest).append(item)
    config.hook.pytest_deselected(items=rest)
    items[:] = selected


class SigningScheduler(LoadFileScheduling):
    def _split_scope(self, nodeid: str) -> str:
        # Each signing case owns its repo, keys, hooks and subprocesses.
        # Spread only these cases across workers on the same machine.
        path = super()._split_scope(nodeid)
        return nodeid if path == SIGNING else path


def pytest_xdist_make_scheduler(config, log):
    return SigningScheduler(config, log)
