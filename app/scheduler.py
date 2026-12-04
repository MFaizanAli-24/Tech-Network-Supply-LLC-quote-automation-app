import logging
import os
import sys
import warnings

from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

from integrations.google.gsheets import get_sheet_values
from integrations.outlook.mail import send_email
from services.broker_bin.matcher_service import get_pending_parts_requests_matches, aggregate_matches_by_email, aggregate_matches_by_company
from templates.quote_email import get_reconciltion_report_template, get_quote_email_template
from repository.parts_repository import update_parts_request_status

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger(__name__)

# -------------
# CONFIG SOURCE
# -------------

GOOGLE_CONFIG_SHEET_ID = os.environ.get("GOOGLE_CONFIG_SHEET_ID", "")
GOOGLE_CONFIG_SHEET_NAME = os.environ.get("GOOGLE_CONFIG_SHEET_NAME", "Sheet1")

PARTS_LOOKBACK_HOURS = int(os.environ.get("PARTS_LOOKBACK_HOURS", "24"))


def send_quote_email(matches: list[dict[str, str]]) -> None:
    """
    Sends a single quote email for all matched BrokerBin hit belonging to the same contact. 

    Args:
        matches: A list of match dicts as produced by `match_broker_bin_records` and aggregated by `aggregate_matches_by_email`,
        with keys part_number, brand_name, company_name, contact_name, contact_number,
        part_price, part_condition, email_sent_to, email_type.

    Returns:
        None

    Raises:
        requests.HTTPError: If the underlying Graph API call to send the email fails.
    """

    part_numbers = [match["part_number"] for match in matches]
    part_prices = [match["part_price"] for match in matches]
    part_conditions = [match["part_condition"] for match in matches]
    part_manufacturers = [match["brand_name"] for match in matches]
    recipient_name = list(set([match["contact_name"] for match in matches]))[0]
    recipient_email = list(set([match["email_sent_to"] for match in matches]))[0]
    recipient_email_type = list(set([match["email_type"] for match in matches]))[0]

    subject = f"Quote for Part Number: {', '.join(part_numbers)}"
    body = get_quote_email_template(
        part_names=part_numbers, part_prices=part_prices, part_conditions=part_conditions, part_manufacturers=part_manufacturers, to=recipient_name
    )
    send_email(to_address=recipient_email, subject=subject, body=body, body_type="HTML")
    logger.info(
        "Sent quote email to %s contact %s for part(s) %s (price(s) %s, condition(s) %s)",
        recipient_email_type, recipient_email, ','.join(part_numbers), ','.join(part_prices), ','.join(part_conditions)
    )


def send_reconciliation_report(matches: list[dict[str, str]], matches_agg_by_company: dict[str, list[dict[str, str]]],  recipient_email: str) -> None:
    """
    Sends a summary report of every quote email sent during this run.

    Args:
        matches: The full list of match dicts that quote emails were sent for.
        recipient_email: Address the reconciliation report should be sent to.

    Returns:
        None

    Raises:
        requests.HTTPError: If the underlying Graph API call to send the email fails.
    """
    subject = f"Reconciliation Report: {len(matches)} Quotes Sent"
    body = get_reconciltion_report_template(matches,matches_agg_by_company)
    send_email(
        to_address=recipient_email, subject=subject, body=body, body_type="HTML"
    )
    logger.info("Reconciliation report sent to %s", recipient_email)


def get_reconciliation_report_recipient_email(configuration_records: list[list[str]]) -> str:
    """
    Looks up the reconciliation report recipient email from the configuration sheet.

    Args:
        configuration_records: Raw rows from the config Google Sheet, header row first.

    Returns:
        The configured "Reconciliation Report Recipient Email" value.

    Raises:
        ValueError: If no row's first column matches "reconciliation report recipient email".
    """
    for row in configuration_records[1:]:  # skip header row
        if row[0].lower() == "reconciliation report recipient email":
            return row[1]
    raise ValueError("Could not find 'Reconciliation Report Recipient Email' in configuration sheet")


def main() -> None:
    """
    Runs the scheduler to find pending part requests, send quote emails, and send a reconciliation report.

    Returns:
        None

    Raises:
        requests.HTTPError: If the underlying Graph API call to send an email fails.
    """
    configuration_records = get_sheet_values(GOOGLE_CONFIG_SHEET_ID, GOOGLE_CONFIG_SHEET_NAME)
    reconciliation_report_recipient_email = get_reconciliation_report_recipient_email(configuration_records)

    
    logger.info("==================== FIND PENDING PART REQUESTS ====================")
    pending_matches, pending_ids = get_pending_parts_requests_matches(n_hours=48)
    logger.info("Pending matches count: %d", len(pending_matches))

    aggregated_matches_by_email = aggregate_matches_by_email(pending_matches)
    aggregated_matches_by_company = aggregate_matches_by_company(pending_matches)

    logger.info("Aggregated matches by email: %s", aggregated_matches_by_email)
    logger.info("Aggregated matches by company: %s", aggregated_matches_by_company)
    

    logger.info("==================== INDIVIDUAL QUOTE EMAILS ====================")
    for _,match in aggregated_matches_by_email.items():
        logger.info("--"*30)
        send_quote_email(match)
        logger.info("--"*30)

    logger.info("==================== RECONCILIATION REPORT ====================")
    logger.info("--"*30)
    send_reconciliation_report(pending_matches, aggregated_matches_by_company, reconciliation_report_recipient_email)
    logger.info("--"*30)

    logger.info("==================== UPDATE PART REQUESTS STATUS - SUPABASE ====================")
    logger.info("--"*30)
    update_parts_request_status(pending_ids,"EMAIL_SENT")
    logger.info("Updating part requests status for id count: %d", len(pending_ids))
    logger.info("Updated part requests status for IDs: %s", pending_ids)
    logger.info("--"*30)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger.exception("Quote automation run failed")
        sys.exit(1)
