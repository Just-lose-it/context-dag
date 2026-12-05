"""Same BrowseComp case with active intermediate-delegation guidance."""
import importlib.util
from pathlib import Path


def main():
    spec = importlib.util.spec_from_file_location(__package__ + '._active_delegation', Path(__file__).with_name('run.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.RUN_NAME = 'browsecomp-74-native-dag-active-delegation-01'
    module.main()


if __name__ == '__main__':
    main()
