import csearch


def test_package_imports_and_has_version():
    assert csearch.__version__ == "0.1.0"
