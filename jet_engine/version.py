"""JET ENGINE version information."""

__version__ = "0.1.0"
__version_info__ = (0, 1, 0)
__version_suffix__ = "dev"

def get_version() -> str:
    """Get the full version string."""
    if __version_suffix__:
        return f"{__version__}-{__version_suffix__}"
    return __version__

def get_version_tuple() -> tuple:
    """Get version as a tuple of integers."""
    return __version_info__