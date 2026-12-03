"""Same BrowseComp case with active intermediate-delegation guidance."""
from .scratch_run import isolated_module


def main():
    module = isolated_module('browse_run.py', '_browse_active_delegation')
    module.RUN_NAME = 'browsecomp-74-native-dag-active-delegation-01'
    module.main()


if __name__ == '__main__':
    main()
