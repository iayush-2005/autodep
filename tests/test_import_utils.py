from autodep.import_utils import filter_and_normalize_imports

def test_filter_and_normalize():
    # Input: Mix of stdlib (os, sys, collections) and 3rd party (numpy)
    raw = ["os", "sys", "numpy.linalg", "collections.defaultdict"]

    cleaned = filter_and_normalize_imports(raw)

    # Expectation:
    # - 'os', 'sys', 'collections' are removed (stdlib).
    # - 'numpy.linalg' is normalized to 'numpy'.
    assert set(cleaned) == {"numpy"}