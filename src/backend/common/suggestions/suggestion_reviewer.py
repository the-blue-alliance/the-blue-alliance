import datetime
import enum
import json
from typing import (
    AbstractSet,
    Any,
    Dict,
    FrozenSet,
    List,
    Mapping,
    NamedTuple,
    Optional,
    Set,
    Tuple,
)

from google.appengine.ext import ndb
from pyre_extensions import none_throws

from backend.common.consts.account_permission import AccountPermission
from backend.common.consts.auth_type import AuthType, WRITE_TYPE_NAMES
from backend.common.consts.event_type import EventType
from backend.common.consts.media_type import IMAGE_TYPES
from backend.common.consts.string_enum import StrEnum
from backend.common.consts.suggestion_state import SuggestionState
from backend.common.consts.suggestion_type import SuggestionType
from backend.common.consts.webcast_type import WebcastType
from backend.common.helpers.event_webcast_adder import EventWebcastAdder
from backend.common.helpers.match_suggestion_accepter import MatchSuggestionAccepter
from backend.common.manipulators.event_manipulator import EventManipulator
from backend.common.manipulators.media_manipulator import MediaManipulator
from backend.common.models.api_auth_access import ApiAuthAccess
from backend.common.models.audit_log_entry import AuditLogEntry
from backend.common.models.event import Event
from backend.common.models.match import Match
from backend.common.models.media import Media
from backend.common.models.suggestion import Suggestion
from backend.common.models.team_admin_access import TeamAdminAccess
from backend.common.models.user import User
from backend.common.models.webcast import Webcast
from backend.common.suggestions.media_creator import MediaCreator
from backend.common.suggestions.suggestion_notifier import SuggestionNotifier

# The AccountPermission required to review each type of suggestion.
REQUIRED_REVIEW_PERMISSIONS: Dict[SuggestionType, AccountPermission] = {
    SuggestionType.EVENT: AccountPermission.REVIEW_MEDIA,
    SuggestionType.MATCH: AccountPermission.REVIEW_MEDIA,
    SuggestionType.MEDIA: AccountPermission.REVIEW_MEDIA,
    SuggestionType.SOCIAL_MEDIA: AccountPermission.REVIEW_MEDIA,
    SuggestionType.OFFSEASON_EVENT: AccountPermission.REVIEW_OFFSEASON_EVENTS,
    SuggestionType.API_AUTH_ACCESS: AccountPermission.REVIEW_APIWRITE,
    SuggestionType.ROBOT: AccountPermission.REVIEW_DESIGNS,
    SuggestionType.EVENT_MEDIA: AccountPermission.REVIEW_EVENT_MEDIA,
}

# Suggestion types that a team admin (someone holding a TeamAdminAccess for
# the team, see /mod) may review for their own team without holding the
# site-wide AccountPermission above.
TEAM_ADMIN_REVIEWABLE_TYPES: FrozenSet[SuggestionType] = frozenset(
    {
        SuggestionType.MEDIA,
        SuggestionType.SOCIAL_MEDIA,
        SuggestionType.ROBOT,
    }
)

# The NDB model kind name for the entity targeted by each suggestion type,
# used when writing AuditLogEntry records. None means the target key is only
# known after the model is created (offseason events).
AUDIT_TARGET_KINDS: Dict[SuggestionType, Optional[str]] = {
    SuggestionType.EVENT: "Event",
    SuggestionType.MATCH: "Match",
    SuggestionType.MEDIA: "Team",
    SuggestionType.SOCIAL_MEDIA: "Team",
    SuggestionType.OFFSEASON_EVENT: None,
    SuggestionType.API_AUTH_ACCESS: "Event",
    SuggestionType.ROBOT: "Team",
    SuggestionType.EVENT_MEDIA: "Team",
}


@enum.unique
class SuggestionReviewResult(StrEnum):
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    NOT_FOUND = "not_found"
    ALREADY_REVIEWED = "already_reviewed"
    INVALID = "invalid"
    FORBIDDEN = "forbidden"


class ReviewOutcome(NamedTuple):
    result: SuggestionReviewResult
    suggestion_key: str
    created_target_key: Optional[str] = None
    message: Optional[str] = None


def _reviewed_text(
    overrides: Dict[str, Any],
    contents: Mapping[str, Any],
    override_key: str,
    contents_key: Optional[str] = None,
) -> Optional[str]:
    """
    Resolve an optional offseason-event field the reviewer may have cleared.

    The review UI sends "" for a cleared field, so a present override key
    wins even when blank; only an absent key falls back to the suggestion.
    Values that are blank after stripping become None.
    """
    key = contents_key if contents_key is not None else override_key
    raw = overrides[override_key] if override_key in overrides else contents.get(key)
    if raw is None:
        return None
    return str(raw).strip() or None


class SuggestionReviewer:
    """
    Shared accept/reject logic for Suggestions, decoupled from any request
    context so it can back both the moderation API and the team admin
    dashboard (/mod).

    Accepts run one at a time in an XG transaction with a REVIEW_PENDING
    re-check so that concurrent reviews of the same suggestion no-op safely.
    Type-specific reviewer inputs (year overrides, webcast fields, etc.) are
    passed as an explicit `overrides` dict; see _create_target_model for the
    keys each suggestion type understands.
    """

    @classmethod
    def user_can_review(cls, user: User, suggestion_type: SuggestionType) -> bool:
        """Whether the user holds the site-wide permission for a suggestion type."""
        if user.is_admin:
            return True
        required = REQUIRED_REVIEW_PERMISSIONS[suggestion_type]
        return required in (user.permissions or [])

    @classmethod
    def delegated_team_keys(cls, user: User) -> Set[str]:
        """Team keys (e.g. "frc254") the user holds unexpired TeamAdminAccess for."""
        access = TeamAdminAccess.query(
            TeamAdminAccess.account == user.account_key,
            TeamAdminAccess.expiration > datetime.datetime.now(),
        ).fetch()
        return {f"frc{a.team_number}" for a in access}

    @classmethod
    def user_can_review_suggestion(
        cls,
        user: User,
        suggestion: Suggestion,
        delegated_team_keys: Optional[AbstractSet[str]] = None,
    ) -> bool:
        """
        Whether the user may review this specific suggestion: either they hold
        the site-wide permission for its type, or they are a team admin for
        the team it targets and it is a type team admins may review.

        Team admin access is looked up when needed; callers checking many
        suggestions can pass `delegated_team_keys` from delegated_team_keys()
        to do that lookup once.
        """
        suggestion_type = SuggestionType(suggestion.target_model)
        if cls.user_can_review(user, suggestion_type):
            return True
        if (
            suggestion_type not in TEAM_ADMIN_REVIEWABLE_TYPES
            or not suggestion.target_key
        ):
            return False
        if delegated_team_keys is None:
            delegated_team_keys = cls.delegated_team_keys(user)
        return suggestion.target_key in delegated_team_keys

    @classmethod
    def accept_suggestion(
        cls,
        suggestion_key: str,
        user: User,
        overrides: Optional[Dict[str, Any]] = None,
        endpoint: str = "",
        delegated_team_keys: Optional[AbstractSet[str]] = None,
    ) -> ReviewOutcome:
        """Accept a single pending Suggestion, creating its target model."""
        suggestion = cls._get_suggestion(suggestion_key)
        if suggestion is None:
            return ReviewOutcome(SuggestionReviewResult.NOT_FOUND, suggestion_key)

        if not cls.user_can_review_suggestion(user, suggestion, delegated_team_keys):
            return ReviewOutcome(SuggestionReviewResult.FORBIDDEN, suggestion_key)

        overrides = overrides or {}
        outcome = cls._accept_in_transaction(
            none_throws(suggestion.key), user, overrides, endpoint
        )
        cls._notify_reviewed(suggestion, outcome, overrides.get("user_message"))
        return outcome

    @classmethod
    def _notify_reviewed(
        cls,
        suggestion: Suggestion,
        outcome: ReviewOutcome,
        user_message: Optional[str],
    ) -> None:
        """
        Enqueue whatever the suggester and moderators should hear about this
        review. Runs after the transaction commits so a notification can
        never roll back (or be rolled back by) the review itself.
        """
        suggestion_type = SuggestionType(suggestion.target_model)
        if suggestion_type == SuggestionType.API_AUTH_ACCESS and outcome.result in (
            SuggestionReviewResult.ACCEPTED,
            SuggestionReviewResult.REJECTED,
        ):
            SuggestionNotifier.apiwrite_reviewed(
                outcome.suggestion_key,
                accepted=outcome.result == SuggestionReviewResult.ACCEPTED,
                user_message=user_message,
                auth_id=outcome.created_target_key,
            )
        elif (
            suggestion_type == SuggestionType.OFFSEASON_EVENT
            and outcome.result == SuggestionReviewResult.ACCEPTED
        ):
            SuggestionNotifier.offseason_event_accepted(
                outcome.suggestion_key, none_throws(outcome.created_target_key)
            )

    @classmethod
    @ndb.transactional(xg=True)
    def _accept_in_transaction(
        cls,
        suggestion_ndb_key: ndb.Key,
        user: User,
        overrides: Dict[str, Any],
        endpoint: str,
    ) -> ReviewOutcome:
        suggestion: Optional[Suggestion] = suggestion_ndb_key.get()
        suggestion_key = str(suggestion_ndb_key.id())
        if suggestion is None:
            return ReviewOutcome(SuggestionReviewResult.NOT_FOUND, suggestion_key)

        # Make sure the Suggestion hasn't been processed (by another thread)
        if suggestion.review_state != SuggestionState.REVIEW_PENDING:
            return ReviewOutcome(
                SuggestionReviewResult.ALREADY_REVIEWED, suggestion_key
            )

        try:
            created_key, error = cls._create_target_model(suggestion, overrides)
        except (KeyError, TypeError, ValueError) as e:
            return ReviewOutcome(
                SuggestionReviewResult.INVALID,
                suggestion_key,
                message=f"Invalid accept payload: {e}",
            )
        if created_key is None:
            return ReviewOutcome(
                SuggestionReviewResult.INVALID, suggestion_key, message=error
            )

        suggestion.review_state = SuggestionState.REVIEW_ACCEPTED
        suggestion.reviewer = user.account_key
        suggestion.reviewed_at = datetime.datetime.now()
        suggestion.put()

        cls._write_audit_log(suggestion, user, endpoint, overrides, created_key)
        return ReviewOutcome(
            SuggestionReviewResult.ACCEPTED,
            suggestion_key,
            created_target_key=created_key,
        )

    @classmethod
    def reject_suggestions(
        cls,
        suggestion_keys: List[str],
        user: User,
        endpoint: str = "",
        delegated_team_keys: Optional[AbstractSet[str]] = None,
        user_message: Optional[str] = None,
    ) -> List[ReviewOutcome]:
        """
        Reject a batch of pending Suggestions. Each rejection runs in its own
        transaction; rejects create/delete no domain entities. `user_message`
        is audited and passed along to suggesters who get told about the
        outcome (API key requests).
        """
        outcomes = []
        for suggestion_key in suggestion_keys:
            suggestion = cls._get_suggestion(suggestion_key)
            if suggestion is None:
                outcomes.append(
                    ReviewOutcome(SuggestionReviewResult.NOT_FOUND, suggestion_key)
                )
                continue

            if not cls.user_can_review_suggestion(
                user, suggestion, delegated_team_keys
            ):
                outcomes.append(
                    ReviewOutcome(SuggestionReviewResult.FORBIDDEN, suggestion_key)
                )
                continue

            # Only API key requesters are told anything, so only their audit
            # entries record a message
            tells_requester = (
                SuggestionType(suggestion.target_model)
                == SuggestionType.API_AUTH_ACCESS
            )
            outcome = cls._reject_in_transaction(
                none_throws(suggestion.key),
                user,
                endpoint,
                user_message if tells_requester else None,
            )
            outcomes.append(outcome)
            cls._notify_reviewed(suggestion, outcome, user_message)
        return outcomes

    @classmethod
    @ndb.transactional(xg=True)
    def _reject_in_transaction(
        cls,
        suggestion_ndb_key: ndb.Key,
        user: User,
        endpoint: str,
        user_message: Optional[str] = None,
    ) -> ReviewOutcome:
        suggestion: Optional[Suggestion] = suggestion_ndb_key.get()
        suggestion_key = str(suggestion_ndb_key.id())
        if suggestion is None:
            return ReviewOutcome(SuggestionReviewResult.NOT_FOUND, suggestion_key)

        if suggestion.review_state != SuggestionState.REVIEW_PENDING:
            return ReviewOutcome(
                SuggestionReviewResult.ALREADY_REVIEWED, suggestion_key
            )

        suggestion.review_state = SuggestionState.REVIEW_REJECTED
        suggestion.reviewer = user.account_key
        suggestion.reviewed_at = datetime.datetime.now()
        suggestion.put()

        # The message is what the requester gets told, so it belongs in the
        # audit trail just as accept overrides do
        form_params = {"user_message": user_message} if user_message else {}
        cls._write_audit_log(suggestion, user, endpoint, form_params, None)
        return ReviewOutcome(SuggestionReviewResult.REJECTED, suggestion_key)

    @classmethod
    def _create_target_model(
        cls, suggestion: Suggestion, overrides: Dict[str, Any]
    ) -> Tuple[Optional[str], Optional[str]]:
        """
        Create the domain entity for an accepted suggestion.
        Returns (created_target_key, error_message).
        """
        suggestion_type = SuggestionType(suggestion.target_model)

        if suggestion_type == SuggestionType.MATCH:
            return cls._accept_match_video(suggestion, overrides)
        if suggestion_type == SuggestionType.MEDIA:
            return cls._accept_team_media(suggestion, overrides)
        if suggestion_type in (SuggestionType.SOCIAL_MEDIA, SuggestionType.ROBOT):
            media = MediaCreator.from_suggestion(suggestion)
            return str(none_throws(media.key.id())), None
        if suggestion_type == SuggestionType.EVENT_MEDIA:
            event_reference = Media.create_reference(
                suggestion.contents["reference_type"],
                suggestion.contents["reference_key"],
            )
            media = MediaCreator.create_media_model(suggestion, event_reference, [])
            media = MediaManipulator.createOrUpdate(media)
            return str(none_throws(media.key.id())), None
        if suggestion_type == SuggestionType.EVENT:
            return cls._accept_event_webcast(suggestion, overrides)
        if suggestion_type == SuggestionType.OFFSEASON_EVENT:
            return cls._accept_offseason_event(suggestion, overrides)
        if suggestion_type == SuggestionType.API_AUTH_ACCESS:
            return cls._accept_api_write(suggestion, overrides)

        return None, f"Unsupported suggestion type {suggestion_type}"

    @classmethod
    def _accept_match_video(
        cls, suggestion: Suggestion, overrides: Dict[str, Any]
    ) -> Tuple[Optional[str], Optional[str]]:
        # The reviewer may redirect the video to a different match
        target_key = overrides.get("target_match_key") or suggestion.target_key or ""
        match = Match.get_by_id(target_key)
        if not match:
            return None, f"Match {target_key} not found"
        MatchSuggestionAccepter.accept_suggestion(match, suggestion)
        return target_key, None

    @classmethod
    def _accept_team_media(
        cls, suggestion: Suggestion, overrides: Dict[str, Any]
    ) -> Tuple[Optional[str], Optional[str]]:
        # Reviewer inputs: year (int), set_preferred (bool),
        # replace_preferred_media_key (an existing Media key id to demote)
        to_replace_id: Optional[str] = overrides.get("replace_preferred_media_key")
        year = int(overrides.get("year") or none_throws(suggestion.contents["year"]))

        # Override year if necessary
        suggestion.contents["year"] = year
        suggestion.contents_json = json.dumps(suggestion.contents)
        suggestion._contents = None

        # Remove preferred reference from another Media if specified
        team_reference = Media.create_reference(
            suggestion.contents["reference_type"],
            suggestion.contents["reference_key"],
        )
        to_replace: Optional[Media] = None
        if to_replace_id:
            to_replace = Media.get_by_id(to_replace_id)
            if to_replace is None:
                return None, f"Media {to_replace_id} not found"
            if team_reference not in to_replace.preferred_references:
                # Preferred reference must have been edited earlier
                return None, f"Media {to_replace_id} is not preferred for this team"
            to_replace.preferred_references.remove(team_reference)

        # Only images can be preferred. When the reviewer doesn't say either
        # way, honor the suggester's default_preferred request.
        set_preferred = overrides.get("set_preferred")
        if set_preferred is None:
            set_preferred = bool(suggestion.contents.get("default_preferred"))
        media_type_enum = suggestion.contents["media_type_enum"]
        preferred_references = []
        if media_type_enum in IMAGE_TYPES and (set_preferred or to_replace_id):
            preferred_references = [team_reference]

        media = MediaCreator.create_media_model(
            suggestion, team_reference, preferred_references
        )

        if to_replace:
            MediaManipulator.createOrUpdate(to_replace, auto_union=False)
        media = MediaManipulator.createOrUpdate(media)
        return str(none_throws(media.key.id())), None

    @classmethod
    def _accept_event_webcast(
        cls, suggestion: Suggestion, overrides: Dict[str, Any]
    ) -> Tuple[Optional[str], Optional[str]]:
        # Reviewer inputs: webcast_type, webcast_channel, webcast_file,
        # webcast_date. Defaults come from the parsed webcast_dict when the
        # suggested URL was cleanly parseable.
        webcast_dict = suggestion.contents.get("webcast_dict") or {}
        webcast_type = overrides.get("webcast_type") or webcast_dict.get("type")
        webcast_channel = overrides.get("webcast_channel") or webcast_dict.get(
            "channel"
        )
        if not webcast_type or not webcast_channel:
            return None, "webcast_type and webcast_channel are required"
        try:
            webcast = Webcast(
                type=WebcastType(webcast_type),
                channel=webcast_channel,
            )
        except ValueError:
            return None, f"Invalid webcast_type {webcast_type}"

        webcast_file = overrides.get("webcast_file") or webcast_dict.get("file")
        if webcast_file:
            webcast["file"] = webcast_file
        webcast_date = overrides.get("webcast_date") or suggestion.contents.get(
            "webcast_date"
        )
        if webcast_date:
            webcast["date"] = webcast_date

        event_key = overrides.get("event_key") or suggestion.target_key or ""
        event = Event.get_by_id(event_key)
        if not event:
            return None, f"Event {event_key} not found"

        EventWebcastAdder.add_webcast(event, webcast)
        return event_key, None

    @classmethod
    def _accept_offseason_event(
        cls, suggestion: Suggestion, overrides: Dict[str, Any]
    ) -> Tuple[Optional[str], Optional[str]]:
        # Reviewer inputs: event_short (required), plus optional overrides of
        # every event field. Everything else defaults from the suggestion.
        contents = suggestion.contents
        event_short = (overrides.get("event_short") or "").lower()
        if not event_short:
            return None, "event_short is required to accept an offseason event"

        start_date_str = overrides.get("start_date") or contents.get("start_date")
        end_date_str = overrides.get("end_date") or contents.get("end_date")
        start_date = (
            datetime.datetime.strptime(start_date_str, "%Y-%m-%d")
            if start_date_str
            else None
        )
        end_date = (
            datetime.datetime.strptime(end_date_str, "%Y-%m-%d")
            if end_date_str
            else None
        )
        # Dateless events violate the APIv3 contract (start_date/end_date are
        # non-nullable) and break strict API clients, so refuse to create one
        if start_date is None or end_date is None:
            return (
                None,
                "start_date and end_date are required to accept an offseason event",
            )

        year = int(overrides.get("year") or start_date.year)
        event_key = f"{year}{event_short}"
        if not Event.validate_key_name(event_key):
            return None, f"Bad event key {event_key}"
        if Event.get_by_id(event_key):
            return None, f"Event {event_key} already exists"

        # A reviewer who clears the field means "unofficial", so only fall
        # back to the suggested code when they didn't touch it. Pasted codes
        # arrive with stray whitespace; " iri " must match IRI.
        raw_first_code = (
            overrides["first_code"]
            if "first_code" in overrides
            else contents.get("first_code")
        )
        first_code = str(raw_first_code or "").strip().upper() or None
        # The suggestion already carries a type derived from its dates
        # (January/February -> preseason); the reviewer may override it
        event_type_enum = EventType(
            int(
                overrides.get(
                    "event_type_enum", contents.get("event_type", EventType.OFFSEASON)
                )
            )
        )

        website = _reviewed_text(overrides, contents, "website")
        venue = _reviewed_text(overrides, contents, "venue", "venue_name")
        venue_address = _reviewed_text(overrides, contents, "venue_address", "address")
        city = _reviewed_text(overrides, contents, "city")
        state_prov = _reviewed_text(overrides, contents, "state")
        country = _reviewed_text(overrides, contents, "country")

        event = Event(
            id=event_key,
            end_date=end_date,
            event_short=event_short,
            event_type_enum=event_type_enum,
            district_key=None,
            venue=venue,
            venue_address=venue_address,
            city=city,
            state_prov=state_prov,
            country=country,
            name=overrides.get("name") or contents.get("name"),
            short_name=overrides.get("short_name"),
            start_date=start_date,
            website=website,
            year=year,
            first_code=first_code,
            official=first_code is not None,
        )
        EventManipulator.createOrUpdate(event)
        return event_key, None

    @classmethod
    def _accept_api_write(
        cls, suggestion: Suggestion, overrides: Dict[str, Any]
    ) -> Tuple[Optional[str], Optional[str]]:
        # Reviewer inputs: auth_types (list of AuthType ints; defaults to the
        # requested types), expiration_days (int; -1 = no expiration; defaults
        # to 7). The key stays valid until `expiration_days` after the event
        # end *or* after the grant, whichever is later, so a key approved long
        # after an event has finished is still usable rather than dead on
        # arrival. Never-expiring keys are a deliberate exception, not a
        # default.
        event_key = suggestion.contents["event_key"]
        event = Event.get_by_id(event_key)
        if not event:
            return None, f"Event {event_key} not found"
        author = none_throws(suggestion.author.get())

        requested_auth_types = suggestion.contents.get("auth_types", [])
        auth_types = overrides.get("auth_types")
        if auth_types is None:
            auth_types = requested_auth_types
        clean_auth_types = [
            AuthType(int(t)) for t in auth_types if int(t) in WRITE_TYPE_NAMES.keys()
        ]

        raw_expiration_days = overrides.get("expiration_days")
        expiration_days = 7 if raw_expiration_days is None else int(raw_expiration_days)
        if expiration_days != -1:
            expiration_event_end = event.end_date + datetime.timedelta(
                days=expiration_days + 1
            )
            expiration_now = datetime.datetime.now() + datetime.timedelta(
                days=expiration_days
            )
            expiration = max(expiration_event_end, expiration_now)
        else:
            expiration = None

        auth_id = ApiAuthAccess.generate_auth_id()
        auth = ApiAuthAccess(
            id=auth_id,
            description="{} @ {}".format(author.display_name, event_key),
            secret=ApiAuthAccess.generate_secret(),
            event_list=[ndb.Key(Event, event_key)],
            auth_types_enum=clean_auth_types,
            owner=suggestion.author,
            expiration=expiration,
        )
        auth.put()
        return auth_id, None

    @classmethod
    def _get_suggestion(cls, suggestion_key: str) -> Optional[Suggestion]:
        return Suggestion.get_by_key_string(suggestion_key)

    @classmethod
    def _write_audit_log(
        cls,
        suggestion: Suggestion,
        user: User,
        endpoint: str,
        overrides: Dict[str, Any],
        created_key: Optional[str],
    ) -> None:
        suggestion_type = SuggestionType(suggestion.target_model)
        kind = AUDIT_TARGET_KINDS[suggestion_type]
        if kind is not None and suggestion.target_key:
            target_key = ndb.Key(kind, suggestion.target_key)
        elif suggestion_type == SuggestionType.OFFSEASON_EVENT and created_key:
            # The event only exists once the suggestion is accepted
            target_key = ndb.Key(Event, created_key)
        else:
            return
        AuditLogEntry(
            account=user.account_key,
            endpoint=endpoint,
            target_key=target_key,
            # The target is the team/event; record which suggestion was acted on
            url_args={"suggestion_key": str(none_throws(suggestion.key).id())},
            form_params={k: [str(v)] for k, v in overrides.items() if v is not None},
        ).put()
