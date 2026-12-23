from typing import Any, Optional, Set

from backend.common.datafeeds.parsers.parser_base import ParserBase


class YoutubeVideoIdsParser(ParserBase[Any, Optional[Set[str]]]):
    """
    Returns the IDs in a videos.list response, or None if the response isn't a
    complete list, so that callers can treat a missing ID as a missing video.
    """

    def parse(self, response: Any) -> Optional[Set[str]]:
        if not isinstance(response, dict) or "nextPageToken" in response:
            return None
        items = response.get("items")
        if not isinstance(items, list):
            return None
        return {item["id"] for item in items}
