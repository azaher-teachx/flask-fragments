"""Server-rendered HTML fragments for Flask.

``flask-fragments`` pairs a Flask extension with a small vanilla JavaScript
client (``fx.js``) so one view can return a full page or an HTML fragment.
"""

__version__ = "0.1.0"

from flask_fragments.extension import Fragments
from flask_fragments.request import fx

__all__ = ["Fragments", "fx", "__version__"]
