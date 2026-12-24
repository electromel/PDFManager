"""PDF Manager — application de bureau autonome."""

__version__ = "1.1.0"
__app_name__ = "PDF Manager"

try:
    from ._build_info import BUILD_DATE
except ImportError:  # lancement depuis les sources : pas de date de build
    BUILD_DATE = ""
