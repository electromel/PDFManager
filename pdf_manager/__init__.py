"""PDF Manager — application de bureau autonome."""

__version__ = "1.8.0"

try:
    from ._build_info import BUILD_DATE
except ImportError:  # lancement depuis les sources : pas de date de build
    BUILD_DATE = ""
