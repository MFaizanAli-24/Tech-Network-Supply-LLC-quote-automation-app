"""
Persists BrokerBin quote matches to Supabase and reads back recent part
requests for reporting.
"""

import logging
from datetime import datetime, timedelta, timezone

from postgrest.exceptions import APIError

from repository.supabase_client import supabase_client

logger = logging.getLogger(__name__)


def save_part_request(
    part_number: str,
    brand_name: str,
    company_name: str,
    contact_name: str,
    contact_number: str,
    part_price: str,
    to_email: str,
    to_email_type: str,
    status: str,
    part_condition: str,
) -> dict:
    """
    Inserts a single matched BrokerBin hit into the parts_requests table.

    Args:
        part_number: The quoted part number.
        brand_name: The part's brand/manufacturer.
        company_name: Name of the company that searched for the part.
        contact_name: Name of the contact at that company.
        contact_number: Phone number of the contact.
        part_price: The quoted price, as displayed text.
        to_email: Email address the quote was sent to.
        to_email_type: "primary" or "secondary", per the matched contact column.
        status: The status of the part request.

    Returns:
        The inserted row, as returned by Supabase.

    Raises:
        RuntimeError: If the insert fails (e.g. missing table, bad credentials).
    """
    data = {
        "part_number": part_number,
        "brand_name": brand_name,
        "company_name": company_name,
        "contact_name": contact_name,
        "contact_number": contact_number,
        "part_price": part_price,
        "email_sent_to": to_email,
        "email_type": to_email_type,
        "status": status,
        "part_condition": part_condition,
    }

    try:
        response = supabase_client.table("parts_requests").insert(data).execute()
    except APIError as exc:
        raise RuntimeError(f"Failed to save part request for part {part_number}: {exc}") from exc

    logger.info("Saved part request for part %s / %s", part_number, company_name)
    return response.data


def get_last_n_hours_parts_requests(n_hours:int=24) -> list[dict]:
    """
    Fetches all part requests recorded in the last n hours, most recent first.

    Args:
        n_hours: The number of hours to look back for part requests.

    Returns:
        A list of parts_requests rows.

    Raises:
        RuntimeError: If the query fails (e.g. missing table, bad credentials).
    """
    cutoff = datetime.now(timezone.utc) - timedelta(hours=n_hours)

    try:
        response = (
            supabase_client
            .table("parts_requests")
            .select("*")
            .gte("created_at", cutoff.isoformat())
            .order("created_at", desc=True)
            .execute()
        )
    except APIError as exc:
        raise RuntimeError(f"Failed to fetch parts requests from the last {n_hours} hours: {exc}") from exc

    return response.data


def get_last_n_hours_parts_requests_by_status(n_hours:int=24, status:str="EMAIL_HOLD") -> list[dict]:
    """
    Fetches all part requests recorded in the last n hours with the specified status, most recent first.

    Args:
        n_hours: The number of hours to look back for part requests.
        status: The status to filter part requests by.

    Returns:
        A list of parts_requests rows matching the status.

    Raises:
        RuntimeError: If the query fails (e.g. missing table, bad credentials).
    """
    cutoff = datetime.now(timezone.utc) - timedelta(hours=n_hours)

    try:
        response = (
            supabase_client
            .table("parts_requests")
            .select("*")
            .gte("created_at", cutoff.isoformat())
            .eq("status", status)
            .order("created_at", desc=True)
            .execute()
        )
    except APIError as exc:
        raise RuntimeError(f"Failed to fetch parts requests with status {status} from the last {n_hours} hours: {exc}") from exc

    return response.data


def update_parts_request_status(part_request_ids: list[int], status: str) -> dict:
    """
    Updates the status of the specified parts requests.

    Args:
        part_request_ids: List of part request IDs to update.
        status: The new status to set for the specified part requests.

    Returns:
        The response data from the update operation.

    Raises:
        RuntimeError: If the update query fails.
    """
    try:
        response = (
            supabase_client
            .table("parts_requests")
            .update({"status": status})
            .in_("id", part_request_ids)
            .execute()
        )
    except APIError as exc:
        raise RuntimeError(f"Failed to update parts requests {part_request_ids} to status {status}: {exc}") from exc

    return response.data

