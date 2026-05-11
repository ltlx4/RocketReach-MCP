#!/usr/bin/env python3
"""
RocketReach MCP Server - Core Tools Implementation
Provides: search_people, lookup_person, lookup_company

Endpoints (per https://docs.rocketreach.co/reference):
  POST /api/v2/person/search    - body: {"query": {...}, "start": N, "page_size": M}
  GET  /api/v2/person/lookup    - query params: id | linkedin_url | email | name+current_employer | npi
  GET  /api/v2/company/lookup   - query params: domain | name | linkedin_url | ticker | id
"""

import os
import logging
from typing import Optional, Dict, Any, List, Union

import requests
from mcp.server.fastmcp import FastMCP
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

# Initialize MCP Server
mcp = FastMCP("RocketReach API")

# Configuration
ROCKETREACH_API_KEY = os.environ.get("ROCKETREACH_API_KEY")
BASE_URL = "https://api.rocketreach.co/api/v2"


class RocketReachClient:
    """Thin wrapper around the RocketReach v2 REST API."""

    def __init__(self, api_key: str):
        self.api_key = api_key
        # Note: Content-Type is only attached when we actually send a JSON body.
        self.base_headers = {"Api-Key": api_key, "Accept": "application/json"}

    # ------------------------------------------------------------------ #
    # HTTP plumbing
    # ------------------------------------------------------------------ #
    def _make_request(
        self,
        method: str,
        endpoint: str,
        params: Optional[Dict[str, Any]] = None,
        json_body: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Make an authenticated request and normalize errors to {"error": str}."""
        url = f"{BASE_URL}/{endpoint.lstrip('/')}"
        headers = dict(self.base_headers)
        if json_body is not None:
            headers["Content-Type"] = "application/json"

        try:
            resp = requests.request(
                method.upper(),
                url,
                headers=headers,
                params=params,
                json=json_body,
                timeout=30,
            )
            resp.raise_for_status()
            # Some endpoints (202 polled lookups) may return empty body
            if not resp.content:
                return {}
            return resp.json()

        except requests.exceptions.Timeout:
            logger.error("Timeout on %s", endpoint)
            return {"error": "Request timeout - API took too long to respond"}

        except requests.exceptions.HTTPError as e:
            status = e.response.status_code if e.response is not None else None
            body = None
            try:
                body = e.response.json() if e.response is not None else None
            except ValueError:
                body = e.response.text if e.response is not None else None

            mapped = {
                400: "Bad request - check parameters",
                401: "Invalid API key - check your RocketReach credentials",
                402: "Insufficient credits - please check your account balance",
                403: "Forbidden - your plan may not allow this endpoint",
                404: "Not found",
                429: "Rate limit exceeded - please wait and try again",
            }.get(status, f"HTTP {status} error")
            logger.error("API error on %s: %s body=%s", endpoint, mapped, body)
            return {"error": mapped, "details": body}

        except requests.exceptions.RequestException as e:
            # Connection / DNS / etc. -- `response` is not defined here.
            logger.error("Network error on %s: %s", endpoint, e)
            return {"error": f"Network error: {e}"}

    # ------------------------------------------------------------------ #
    # People search
    # ------------------------------------------------------------------ #
    def search_people(
        self,
        query: Dict[str, List[str]],
        start: int = 1,
        page_size: int = 20,
    ) -> Dict[str, Any]:
        """POST /person/search with the canonical {"query": {...}} shape."""
        payload: Dict[str, Any] = {
            "query": query,
            "start": start,
            "page_size": page_size,
        }
        return self._make_request("POST", "/person/search", json_body=payload)

    # ------------------------------------------------------------------ #
    # Person lookup
    # ------------------------------------------------------------------ #
    def lookup_person(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """GET /person/lookup with query params (id, linkedin_url, email, name+current_employer, npi_id)."""
        return self._make_request("GET", "/person/lookup", params=params)

    # ------------------------------------------------------------------ #
    # Company lookup
    # ------------------------------------------------------------------ #
    def lookup_company(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """GET /company/lookup with query params (domain, name, linkedin_url, ticker, id)."""
        return self._make_request("GET", "/company/lookup", params=params)


# Initialize client (None if no key configured - tools surface a friendly error)
client = RocketReachClient(ROCKETREACH_API_KEY) if ROCKETREACH_API_KEY else None


# ---------------------------------------------------------------------- #
# Helpers
# ---------------------------------------------------------------------- #
def _as_list(value: Optional[Union[str, List[str]]]) -> Optional[List[str]]:
    """RocketReach search filters expect list values. Accept str or list."""
    if value is None:
        return None
    if isinstance(value, list):
        return value
    return [value]


# ---------------------------------------------------------------------- #
# MCP Tools
# ---------------------------------------------------------------------- #
@mcp.tool()
def search_people(
    name: Optional[Union[str, List[str]]] = None,
    current_employer: Optional[Union[str, List[str]]] = None,
    title: Optional[Union[str, List[str]]] = None,
    location: Optional[Union[str, List[str]]] = None,
    radius_miles: Optional[int] = None,
    start: int = 1,
    page_size: int = 20,
) -> Dict[str, Any]:
    """
    Search for people in RocketReach (returns basic info, no contact details).

    Args:
        name: Person full name or list of names (e.g. "Elon Musk")
        current_employer: Current company name or list (e.g. "Tesla")
        title: Job title or list (e.g. "CEO")
        location: City or region, or list of locations (e.g. "San Francisco")
        radius_miles: Optional radius around `location` (only used if location is set)
        start: 1-based offset for pagination (default 1)
        page_size: Results per page, max 100 (default 20)

    Returns:
        {"total_results": int, "start": int, "profiles": [...]} or {"error": str}
    """
    if not client:
        return {"error": "RocketReach API key not configured. Set ROCKETREACH_API_KEY."}

    # Apply radius to the location string per RocketReach's "City, ST::~25mi" format
    location_list = _as_list(location)
    if location_list and radius_miles:
        location_list = [f"{loc}::~{radius_miles}mi" for loc in location_list]

    # Build the nested `query` object, dropping any None/empty filters.
    query: Dict[str, List[str]] = {}
    candidates = {
        "name": _as_list(name),
        "current_employer": _as_list(current_employer),
        "current_title": _as_list(title),
        "location": location_list,
    }
    for key, val in candidates.items():
        if val:
            query[key] = val

    if not query:
        return {"error": "Provide at least one search filter (name, employer, title, or location)."}

    logger.info("Searching people: %s", query)
    result = client.search_people(
        query=query,
        start=max(1, start),
        page_size=min(max(1, page_size), 100),
    )
    if "error" in result:
        return result

    profiles = result.get("profiles", [])
    pagination = result.get("pagination", {}) or {}
    logger.info("Found %d profiles (total=%s)", len(profiles), pagination.get("total"))

    return {
        "total_results": pagination.get("total", len(profiles)),
        "start": pagination.get("start", start),
        "next": pagination.get("next"),
        "profiles": [
            {
                "id": p.get("id"),
                "name": p.get("name"),
                "current_employer": p.get("current_employer"),
                "current_title": p.get("current_title"),
                "location": p.get("location"),
                "linkedin_url": p.get("linkedin_url"),
            }
            for p in profiles
        ],
    }


@mcp.tool()
def lookup_person(
    identifier: str,
    lookup_type: str = "id",
) -> Dict[str, Any]:
    """
    Get a full person profile including verified contact information.

    Args:
        identifier: Identifier value matching `lookup_type`.
        lookup_type: One of:
            - "id"            : RocketReach profile ID (most reliable, fastest)
            - "linkedin_url"  : LinkedIn profile URL
            - "email"         : Email address
            - "name_employer" : `identifier` must be "Full Name|Company Name"
            - "npi"           : NPI number for healthcare providers

    Returns:
        The full profile dict from RocketReach (top-level fields, not wrapped),
        or {"error": str}.
    """
    if not client:
        return {"error": "RocketReach API key not configured."}

    if lookup_type == "id":
        params: Dict[str, Any] = {"id": identifier}
    elif lookup_type == "linkedin_url":
        params = {"linkedin_url": identifier}
    elif lookup_type == "email":
        params = {"email": identifier}
    elif lookup_type == "npi":
        params = {"npi_id": identifier}
    elif lookup_type == "name_employer":
        if "|" not in identifier:
            return {"error": "name_employer lookup requires format: 'Full Name|Company Name'"}
        name, employer = identifier.split("|", 1)
        name, employer = name.strip(), employer.strip()
        if not name or not employer:
            return {"error": "Both name and employer are required for name_employer lookup."}
        params = {"name": name, "current_employer": employer}
    else:
        return {"error": f"Unsupported lookup_type: {lookup_type}"}

    logger.info("Looking up person via %s: %s", lookup_type, identifier)
    result = client.lookup_person(params)
    if "error" in result:
        return result

    # The lookup endpoint returns profile fields at the top level (no `profile` wrapper).
    # `status` is "complete" when the contact info is available; "searching"/"waiting"
    # means the caller should poll the status endpoint (out of scope here).
    if not result or "id" not in result:
        return {"error": "No profile found", "raw": result}

    formatted: Dict[str, Any] = {
        "id": result.get("id"),
        "status": result.get("status"),
        "name": result.get("name"),
        "current_employer": result.get("current_employer"),
        "current_title": result.get("current_title"),
        "location": result.get("location"),
        "linkedin_url": result.get("linkedin_url"),
        "contact_info": {
            "emails": result.get("emails", []),
            "phones": result.get("phones", []),
            "current_work_email": result.get("current_work_email"),
            "recommended_email": result.get("recommended_email"),
            "recommended_personal_email": result.get("recommended_personal_email"),
        },
        "job_history": result.get("job_history", []),
        "education": result.get("education", []),
        "skills": result.get("skills", []),
        "social_profiles": {
            "twitter_url": result.get("twitter_url"),
            "github_url": result.get("github_url"),
            "facebook_url": result.get("facebook_url"),
        },
    }
    # Strip empty top-level fields for cleaner output, but keep `status`.
    return {k: v for k, v in formatted.items() if v not in (None, [], {})}


@mcp.tool()
def lookup_company(
    identifier: str,
    lookup_type: str = "domain",
) -> Dict[str, Any]:
    """
    Get detailed company information including size, revenue, and industry.

    Args:
        identifier: Identifier value matching `lookup_type`.
        lookup_type: One of:
            - "domain"       : Company website domain (preferred, e.g. "rocketreach.co")
            - "name"         : Company legal name
            - "linkedin_url" : LinkedIn company page URL
            - "ticker"       : Stock ticker (e.g. "AAPL")
            - "id"           : RocketReach internal company ID

    Returns:
        Company dict from RocketReach (top-level fields, not wrapped), or {"error": str}.
    """
    if not client:
        return {"error": "RocketReach API key not configured."}

    valid = {"domain", "name", "linkedin_url", "ticker", "id"}
    if lookup_type not in valid:
        return {"error": f"Unsupported lookup_type: {lookup_type}. Use one of {sorted(valid)}."}

    params = {lookup_type: identifier}
    logger.info("Looking up company via %s: %s", lookup_type, identifier)
    result = client.lookup_company(params)
    if "error" in result:
        return result

    if not result or "id" not in result:
        return {"error": "No company found", "raw": result}

    # Company lookup also returns fields at the top level.
    return {
        "id": result.get("id"),
        "name": result.get("name"),
        "domain": result.get("domain"),
        "website": result.get("website"),
        "linkedin_url": result.get("linkedin_url"),
        "description": result.get("description"),
        "industry": result.get("industry"),
        "employees": result.get("employees"),
        "employee_range": result.get("employee_range"),
        "revenue": result.get("revenue"),
        "revenue_range": result.get("revenue_range"),
        "city": result.get("city"),
        "state": result.get("state"),
        "country": result.get("country"),
        "address": result.get("address"),
        "founded_year": result.get("founded"),
        "company_type": result.get("type"),
        "ticker": result.get("ticker"),
        "logo_url": result.get("logo_url"),
    }


# ---------------------------------------------------------------------- #
# Entrypoint
# ---------------------------------------------------------------------- #
if __name__ == "__main__":
    if not ROCKETREACH_API_KEY:
        logger.warning("ROCKETREACH_API_KEY not set. Tools will return errors until configured.")
    logger.info("Starting RocketReach MCP Server...")
    mcp.run(transport="stdio")