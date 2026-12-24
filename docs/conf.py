"""Sphinx configuration for the chicago-scraper documentation site."""

from __future__ import annotations

from importlib import metadata

project = "chicago-scraper"
author = "William Rosenbloom"
copyright = "2026, William Rosenbloom"
release = metadata.version("chicago-scraper")
version = ".".join(release.split(".")[:2])

extensions = [
    "myst_parser",
    "sphinx_design",
    "sphinx.ext.autodoc",
    "sphinx.ext.napoleon",
    "sphinx.ext.viewcode",
]

myst_enable_extensions = [
    "colon_fence",
    "deflist",
    "fieldlist",
]
myst_heading_anchors = 3

autodoc_member_order = "bysource"
autodoc_typehints = "description"
autodoc_default_options = {
    "show-inheritance": True,
}

napoleon_google_docstring = True
napoleon_numpy_docstring = False
napoleon_include_init_with_doc = False
napoleon_use_param = True
napoleon_use_rtype = True
napoleon_attr_annotations = True

exclude_patterns = ["_build", "Thumbs.db", ".DS_Store"]

html_theme = "lumina"
html_title = "chicago-scraper"
html_baseurl = "https://wrosenb2.github.io/chicago-scraper/"

html_theme_options = {
    "accent_color": "#10b981",
    "code_style": "lumina",
    "dark_mode_default": "auto",
    "search_backend": "auto",
    "show_toc": True,
    "show_breadcrumbs": True,
    "show_prev_next": True,
    "show_back_to_top": True,
    "nav_links": [
        {"title": "Getting Started", "url": "getting-started"},
        {"title": "Guides", "url": "guides/index"},
        {"title": "Examples", "url": "examples/index"},
        {"title": "API Reference", "url": "api/index"},
    ],
    "source_repository": "https://github.com/wrosenb2/chicago-scraper",
    "source_branch": "main",
    "source_directory": "docs/",
    "social_links": [
        {
            "icon": "github",
            "url": "https://github.com/wrosenb2/chicago-scraper",
        },
    ],
}
