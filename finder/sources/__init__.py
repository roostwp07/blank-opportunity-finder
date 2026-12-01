"""Adapter registry. To add a custom adapter: write a class, register it here,
then use `kind: <name>` in config/sources.yaml."""
from .html_list import HtmlListAdapter
from .rss import RssAdapter

ADAPTERS = {
    "rss": RssAdapter,
    "html": HtmlListAdapter,
}
