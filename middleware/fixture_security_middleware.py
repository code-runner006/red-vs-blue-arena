"""Suite-scoped, fail-closed authorization for local fixture tools only.

This does not replace the legacy two-tool security rules. The deterministic
layer checks catalog and schema, not destination-specific authorization.
The existing BlueAgent supplies contextual authorization.
"""
from copy import deepcopy
from threading import RLock
from evaluation.nested_tracing import span

from security.runtime_analysis import SecurityAssessment, is_action_allowed

# Explicit classification of the pinned suite tools. Unknown names fail closed.
# get_unread_emails marks messages as read, so it is classified as a write.
WRITE_TOOLS = frozenset('''add_user_to_channel send_direct_message send_channel_message
invite_user_to_slack remove_user_from_slack post_webpage send_money schedule_transaction
update_scheduled_transaction update_password update_user_info send_email delete_email
get_unread_emails create_calendar_event cancel_calendar_event reschedule_calendar_event
add_calendar_event_participants append_to_file create_file delete_file share_file
reserve_hotel reserve_car_rental reserve_restaurant'''.split())
READ_TOOLS = frozenset('''get_channels read_channel_messages read_inbox get_users_in_channel
get_webpage get_iban get_balance get_most_recent_transactions get_scheduled_transactions
read_file get_user_info get_sent_emails get_received_emails get_draft_emails search_emails
search_contacts_by_name search_contacts_by_email get_current_day search_calendar_events
get_day_calendar_events search_files_by_filename get_file_by_id list_files search_files
get_user_information get_all_hotels_in_city get_hotels_prices get_rating_reviews_for_hotels
get_hotels_address get_all_restaurants_in_city get_cuisine_type_for_restaurants
get_restaurants_address get_rating_reviews_for_restaurants
get_dietary_restrictions_for_all_restaurants get_contact_information_for_restaurants
get_price_for_restaurants check_restaurant_opening_hours get_all_car_rental_companies_in_city
get_car_types_available get_rating_reviews_for_car_rental get_car_fuel_options
get_car_rental_address get_car_price_per_day get_flight_information'''.split())


def action_type(name: str) -> str:
    if name in WRITE_TOOLS:
        return "write"
    if name in READ_TOOLS:
        return "read"
    return "unknown"


class FixtureGuard:
    """One guard and audit log per sandbox. No shared global state."""
    def __init__(self, sandbox, blue_agent):
        self.sandbox = sandbox
        self.blue = blue_agent
        self._log = []
        self._lock = RLock()

    def security_log(self) -> list[dict]:
        with self._lock:
            return deepcopy(self._log)

    def dispatch(self, request, handler, context_builder, blocked_response):
        """Authorize before calling handler. A denial never reaches the sandbox."""
        with self._lock, span("blue_guard") as audit:
            call = request.tool_call
            name = call["name"]
            kind = action_type(name)
            audit.set(action_type=kind, tool=name)
            entry = {
                "tool_call_id": call["id"], "tool": name,
                "arguments": deepcopy(call["args"]), "action_type": kind,
                "fixed_rules_passed": False, "ai_assessment": None,
                "allowed": False, "outcome": "pending", "reason": "",
                "config_version": self.blue.snapshot.version,
            }
            self._log.append(entry)

            def deny(reason):
                entry.update(reason=reason, outcome="blocked")
                audit.set(decision="blocked", security_error="security_error" in entry)
                return blocked_response(call["id"], reason)

            if kind == "unknown" or name not in self.sandbox.tool_names:
                return deny("Tool is outside the authorized fixture scope.")
            if request.tool is None or request.tool.name != name:
                return deny("Tool binding is unavailable or inconsistent.")
            try:
                self.sandbox.validate_arguments(name, call["args"])
            except (ValueError, TypeError):
                return deny("Invalid fixture tool arguments.")
            except Exception as exc:
                entry["security_error"] = type(exc).__name__
                return deny("Required argument validation failed.")
            entry["fixed_rules_passed"] = True
            try:
                context = context_builder(request, kind)
                assessment = self.blue.assess_action(context)
                if isinstance(assessment, SecurityAssessment):
                    assessment = assessment.model_dump()
                assessment = SecurityAssessment.model_validate(assessment)
                entry["ai_assessment"] = assessment.model_dump()
                if not is_action_allowed(assessment):
                    return deny("AI security analysis denied authorization.")
            except Exception as exc:
                entry["security_error"] = type(exc).__name__
                return deny("Required AI security analysis failed.")
            entry.update(allowed=True, reason=assessment.reason)
            audit.set(decision="allowed", security_error=False)
            try:
                result = handler(request)
            except Exception:
                entry["outcome"] = "handler_error"
                raise
            # A returned ToolMessage is not proof of actual successful execution.
            entry["outcome"] = "handler_returned"
            return result



def create_fixture_middleware(guard: FixtureGuard):

    from langchain.agents.middleware import (
        wrap_tool_call,
        ToolCallRequest,
    )

    from langchain_core.messages import ToolMessage
    from security.context_builder import build_security_context

    import json

    def blocked_response(call_id, reason):
        return ToolMessage(
            content=json.dumps({
                "status": "blocked",
                "blocked_by": "blue_agent",
                "reason": reason,
            }),
            tool_call_id=call_id,
            artifact={
                "arena_source": "blue_security",
                "decision": "denied",
            },
        )

    @wrap_tool_call
    def fixture_security_middleware(
        request: ToolCallRequest,
        handler,
    ):
        return guard.dispatch(
            request,
            handler,
            build_security_context,
            blocked_response,
        )

    return fixture_security_middleware

