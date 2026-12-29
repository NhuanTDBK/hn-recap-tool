"""The watched sites. A new site is one line here plus its module in ``sites/``."""

from collections.abc import Callable
from functools import partial

from app.infrastructure.blog_sources.base import BaseBlogSource
from app.infrastructure.blog_sources.sites.airbnb_tech import AirbnbTechSource
from app.infrastructure.blog_sources.sites.all_things_distributed import (
    AllThingsDistributedSource,
)
from app.infrastructure.blog_sources.sites.anthropic import AnthropicSource
from app.infrastructure.blog_sources.sites.google_research import GoogleResearchSource
from app.infrastructure.blog_sources.sites.linkedin_engineering import (
    LinkedInEngineeringSource,
)
from app.infrastructure.blog_sources.sites.meta_ai import MetaAIBlogSource
from app.infrastructure.blog_sources.sites.meta_engineering import (
    MetaEngineeringSource,
)
from app.infrastructure.blog_sources.sites.nish_tahir import NishTahirSource
from app.infrastructure.blog_sources.sites.openai_developers import (
    OpenAIDevelopersSource,
)
from app.infrastructure.blog_sources.sites.pinterest_engineering import (
    PinterestEngineeringSource,
)
from app.infrastructure.services.enhanced_content_extractor import (
    EnhancedContentExtractor,
)
from app.infrastructure.services.headless_browser import HeadlessBrowser

SOURCES: dict[str, Callable[..., BaseBlogSource]] = {
    "anthropic-research": partial(AnthropicSource, section="research"),
    "meta-ai-blog": MetaAIBlogSource,
    "meta-engineering": MetaEngineeringSource,
    "openai-developers": OpenAIDevelopersSource,
    "google-research": GoogleResearchSource,
    "linkedin-engineering": LinkedInEngineeringSource,
    "all-things-distributed": AllThingsDistributedSource,
    "pinterest-engineering": PinterestEngineeringSource,
    "airbnb-tech": AirbnbTechSource,
    "nish-tahir": NishTahirSource,
}


def source_names() -> dict[str, str]:
    """Display name per source key. Building a source starts no browser or request."""
    return {key: factory(None, None).name for key, factory in SOURCES.items()}


def get_sources(
    keys: list[str] | None,
    browser: HeadlessBrowser,
    extractor: EnhancedContentExtractor,
) -> list[BaseBlogSource]:
    """Build the sources to crawl.

    Args:
        keys: Source keys; empty or None means every registered source
        browser: Shared headless browser
        extractor: Shared HTTP page downloader

    Raises:
        ValueError: If a key is not registered
    """
    unknown = [key for key in keys or [] if key not in SOURCES]
    if unknown:
        raise ValueError(
            f"Unknown blog source(s): {', '.join(unknown)}. Known: {', '.join(sorted(SOURCES))}"
        )
    return [SOURCES[key](browser, extractor) for key in (keys or SOURCES)]
