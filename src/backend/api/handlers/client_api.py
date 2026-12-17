import json
import uuid

from google.appengine.ext import ndb
from pyre_extensions import none_throws

from backend.api.client_api_auth_helper import ClientApiAuthHelper
from backend.api.client_api_types import (
    AddApiReadKeyMessage,
    AddApiReadKeyResponse,
    AddWebhookMessage,
    AddWebhookResponse,
    ApiKeysResponse,
    ApiReadKeyMessage,
    ApiWriteKeyMessage,
    ApiWriteKeyRequestMessage,
    ApiWriteKeyRequestResponse,
    BaseResponse,
    DeleteApiReadKeyMessage,
    EventMatchVideosSuggestionMessage,
    EventMatchVideosSuggestionResponse,
    EventMediaSuggestionMessage,
    EventMediaSuggestionResponse,
    FavoriteCollection,
    FavoriteMessage,
    ListDevicesResponse,
    ListWebhooksResponse,
    MatchVideoSuggestionMessage,
    MatchVideoSuggestionResponse,
    MediaSuggestionMessage,
    ModelPreferenceMessage,
    PingRequest,
    RegisteredMobileClient,
    RegistrationRequest,
    SubscriptionCollection,
    SubscriptionMessage,
    TeamSocialMediaSuggestionMessage,
    TeamSocialMediaSuggestionResponse,
    UpdatePreferencesInternalResponse,
    VerifyWebhookMessage,
    VideoPlaylistMessage,
    VideoPlaylistResponse,
    VoidRequest,
    WebhookIdMessage,
    WebhookMessage,
    WebhookTestMessage,
)
from backend.api.handlers.decorators import client_api_method
from backend.common.auth import delete_user
from backend.common.consts.auth_type import WRITE_TYPE_NAMES
from backend.common.consts.client_type import (
    ClientType,
    ENUMS as CLIENT_TYPE_MAP,
    FCM_CLIENTS,
    NAMES as CLIENT_TYPE_NAMES,
)
from backend.common.consts.messaging_id_type import (
    ENUMS as MESSAGING_ID_TYPE_MAP,
    MessagingIdType,
    NAMES as MESSAGING_ID_TYPE_NAMES,
)
from backend.common.consts.notification_type import (
    TYPE_NAMES as NOTIFICATION_TYPE_NAMES,
    TYPES as NOTIFICATION_NAME_TO_TYPE,
)
from backend.common.helpers.account_deletion import AccountDeletionHelper
from backend.common.helpers.mytba_helper import MyTBAHelper
from backend.common.helpers.season_helper import SeasonHelper
from backend.common.helpers.tbans_helper import TBANSHelper
from backend.common.helpers.youtube_video_helper import YouTubeVideoHelper
from backend.common.models.api_auth_access import ApiAuthAccess
from backend.common.models.event import Event
from backend.common.models.favorite import Favorite
from backend.common.models.match import Match
from backend.common.models.mobile_client import MobileClient
from backend.common.models.subscription import Subscription
from backend.common.models.team import Team
from backend.common.suggestions.suggestion_creator import (
    SuggestionCreationStatus,
    SuggestionCreator,
)
from backend.common.suggestions.suggestion_notifier import SuggestionNotifier

# Accounts are matched to sign-ins by email, so a provider that doesn't check who owns
# the email could delete someone else's account
ACCOUNT_DELETION_SIGN_IN_PROVIDERS = {"google.com", "apple.com"}


def _parse_messaging_id_type(req: RegistrationRequest) -> MessagingIdType | None:
    """The request's `mobile_id_type`, defaulting to token, or None if it's invalid."""
    mobile_id_type = req.get("mobile_id_type")
    if mobile_id_type is None:
        return MessagingIdType.TOKEN
    # The request body isn't validated against `RegistrationRequest`, and a list or
    # object would raise on the lookup instead of being rejected
    if not isinstance(mobile_id_type, str):
        return None
    return MESSAGING_ID_TYPE_MAP.get(mobile_id_type)


def _installation_token_keys(account_key: ndb.Key, fid: str) -> list[ndb.Key]:
    """The account's FCM registration tokens for the app install `fid` identifies."""
    return [
        client.key
        for client in MobileClient.query(ancestor=account_key).fetch()
        if client.is_token_for_installation(fid)
    ]


@client_api_method(RegistrationRequest, BaseResponse)
def register_mobile_client(req: RegistrationRequest) -> BaseResponse:
    current_user = ClientApiAuthHelper.get_current_user()
    if current_user is None:
        return BaseResponse(code=401, message="Unauthorized to register")

    # TODO should this be stringified?
    account_key = none_throws(current_user.account_key)
    user_id = str(account_key.id())

    gcm_id = req["mobile_id"]
    os = CLIENT_TYPE_MAP[req["operating_system"]]
    name = req.get("name", "Unnamed Device")
    uuid = req["device_uuid"]

    messaging_id_type = _parse_messaging_id_type(req)
    if messaging_id_type is None:
        return BaseResponse(
            code=400, message=f"Unknown mobile_id_type: {req.get('mobile_id_type')}"
        )
    # Only FCM clients are sent to, so a FID on any other platform would never be
    # delivered, while still replacing the install's FCM token below
    if messaging_id_type == MessagingIdType.FID and os not in FCM_CLIENTS:
        return BaseResponse(
            code=400,
            message=f"mobile_id_type fid isn't supported for {req['operating_system']}",
        )

    # Dedup on `messaging_id`: an FCM token or FID is unique per (app install,
    # device), so the same one re-registering is the same client.
    # `device_uuid` is unreliable as a dedup key on iOS (regenerated from
    # UIDevice.identifierForVendor on each launch / reinstall).
    existing = MobileClient.query(
        MobileClient.messaging_id == gcm_id,
        ancestor=account_key,
    ).get()
    if existing:
        existing.user_id = user_id
        existing.client_type = os
        existing.device_uuid = uuid
        existing.display_name = name
        existing.messaging_id_type = messaging_id_type
        existing.put()
        response = BaseResponse(code=304, message="Client already exists")
    else:
        MobileClient(
            parent=account_key,
            user_id=user_id,
            messaging_id=gcm_id,
            messaging_id_type=messaging_id_type,
            client_type=os,
            device_uuid=uuid,
            display_name=name,
        ).put()
        response = BaseResponse(code=200, message="Registration successful")

    if messaging_id_type == MessagingIdType.FID:
        # An app that switches to FID registration keeps its old FCM token valid, so
        # the device would get every notification twice. This runs after the FID is
        # stored, so a failed write can't leave the device with neither registration.
        ndb.delete_multi(_installation_token_keys(account_key, gcm_id))

    return response


def _registered_mobile_client(client: MobileClient) -> RegisteredMobileClient:
    registered = RegisteredMobileClient(
        name=client.display_name,
        operating_system=CLIENT_TYPE_NAMES[client.client_type].lower(),
        mobile_id=client.messaging_id,
        device_uuid=client.device_uuid,
    )
    # A webhook's `mobile_id` is a URL, so there's no messaging ID type to report
    if not client.is_webhook:
        registered["mobile_id_type"] = MESSAGING_ID_TYPE_NAMES[client.messaging_id_type]
    return registered


@client_api_method(VoidRequest, ListDevicesResponse)
def list_mobile_clients(req: VoidRequest) -> ListDevicesResponse:
    current_user = ClientApiAuthHelper.get_current_user()
    if current_user is None:
        return ListDevicesResponse(
            code=401,
            message="Unauthorized to list devices",
            devices=[],
        )

    account_key = none_throws(current_user.account_key)
    mobile_clients = MobileClient.query(ancestor=account_key).fetch(1000)
    return ListDevicesResponse(
        code=200,
        message="",
        devices=[_registered_mobile_client(d) for d in mobile_clients],
    )


@client_api_method(RegistrationRequest, BaseResponse)
def unregister_mobile_client(req: RegistrationRequest) -> BaseResponse:
    current_user = ClientApiAuthHelper.get_current_user()
    if current_user is None:
        return BaseResponse(code=401, message="Unauthorized to unregister")

    account_key = none_throws(current_user.account_key)

    messaging_id_type = _parse_messaging_id_type(req)
    if messaging_id_type is None:
        return BaseResponse(
            code=400, message=f"Unknown mobile_id_type: {req.get('mobile_id_type')}"
        )

    gcm_id = req["mobile_id"]
    to_delete = MobileClient.query(
        MobileClient.messaging_id == gcm_id,
        ancestor=account_key,
    ).fetch(keys_only=True)
    if messaging_id_type == MessagingIdType.FID:
        # The install's old FCM token is all TBA has for a device that signs out
        # before its FID registration reaches it
        to_delete += _installation_token_keys(account_key, gcm_id)
    if not to_delete:
        # Record doesn't exist, so we can't remove it
        return BaseResponse(code=404, message="User doesn't exist. Can't remove it")
    ndb.delete_multi(to_delete)
    return BaseResponse(code=200, message="User deleted")


@client_api_method(VoidRequest, BaseResponse)
def delete_account(req: VoidRequest) -> BaseResponse:
    if not ClientApiAuthHelper.has_valid_app_check_token():
        return BaseResponse(code=403, message="App Check verification failed")

    current_user = ClientApiAuthHelper.get_current_user()
    if current_user is None:
        return BaseResponse(code=401, message="Unauthorized to delete account")

    if current_user.sign_in_provider not in ACCOUNT_DELETION_SIGN_IN_PROVIDERS:
        return BaseResponse(
            code=403, message="Sign in with Google or Apple to delete your account"
        )

    # The sign-in goes last, since a failed deletion can't be retried without it
    AccountDeletionHelper.delete_account(none_throws(current_user.account_key))
    delete_user(current_user.firebase_uid)
    return BaseResponse(code=200, message="Account deleted")


@client_api_method(PingRequest, BaseResponse)
def ping_mobile_client(req: PingRequest) -> BaseResponse:
    current_user = ClientApiAuthHelper.get_current_user()
    if current_user is None:
        return BaseResponse(code=401, message="Unauthorized to ping client")

    account_key = none_throws(current_user.account_key)
    gcm_id = req["mobile_id"]

    clients = MobileClient.query(
        MobileClient.messaging_id == gcm_id, ancestor=account_key
    ).fetch(1)
    if len(clients) == 0:
        return BaseResponse(
            code=404,
            message="Invalid push token for user",
        )
    else:
        client: MobileClient = clients[0]
        success, valid_client = TBANSHelper.ping(client)
        if success:
            return BaseResponse(code=200, message="Ping sent")
        else:
            return BaseResponse(code=500, message="Failed to ping client")


@client_api_method(MediaSuggestionMessage, BaseResponse)
def suggest_team_media(request: MediaSuggestionMessage) -> BaseResponse:
    current_user = ClientApiAuthHelper.get_current_user()
    if current_user is None:
        return BaseResponse(code=401, message="Unauthorized to make suggestions")

    account_key = none_throws(current_user.account_key)

    # For now, only allow team media suggestions
    if request["reference_type"] != "team":
        # Trying to suggest a media for an invalid model type
        return BaseResponse(code=400, message="Bad model type")

    if request["year"] not in SeasonHelper.get_valid_years():
        return BaseResponse(code=400, message="Bad year")

    # Need to split deletehash out into its own private dict. Don't want that to be exposed via API...
    private_details_json = None
    if request["details_json"]:
        incoming_details = json.loads(request["details_json"])
        private_details = None
        if "deletehash" in incoming_details:
            private_details = {"deletehash": incoming_details.pop("deletehash")}
        private_details_json = json.dumps(private_details) if private_details else None

    status, _ = SuggestionCreator.createTeamMediaSuggestion(
        author_account_key=account_key,
        media_url=request["media_url"],
        team_key=request["reference_key"],
        year_str=str(request["year"]),
        private_details_json=private_details_json,
    ).get_result()

    if status == SuggestionCreationStatus.BAD_URL:
        return BaseResponse(code=400, message="Bad suggestion url")
    elif status == SuggestionCreationStatus.SUCCESS:
        return BaseResponse(code=200, message="Suggestion added")
    else:
        return BaseResponse(code=304, message="Suggestion already exists")


@client_api_method(EventMediaSuggestionMessage, EventMediaSuggestionResponse)
def suggest_event_media(
    request: EventMediaSuggestionMessage,
) -> EventMediaSuggestionResponse:
    current_user = ClientApiAuthHelper.get_current_user()
    if current_user is None:
        return EventMediaSuggestionResponse(
            code=401,
            message="Unauthorized to make suggestions",
            status="unauthorized",
        )

    event_key = request["event_key"]
    if not Event.validate_key_name(event_key) or Event.get_by_id(event_key) is None:
        return EventMediaSuggestionResponse(
            code=404,
            message="Event not found",
            status="bad_event",
        )

    status, _ = SuggestionCreator.createEventMediaSuggestion(
        author_account_key=none_throws(current_user.account_key),
        media_url=request["media_url"],
        event_key=event_key,
    ).get_result()

    if status == SuggestionCreationStatus.SUCCESS:
        return EventMediaSuggestionResponse(
            code=200,
            message="Suggestion added",
            status="success",
        )
    if status == SuggestionCreationStatus.SUGGESTION_EXISTS:
        return EventMediaSuggestionResponse(
            code=304,
            message="Suggestion is already pending review",
            status="suggestion_exists",
        )
    if status == SuggestionCreationStatus.MEDIA_EXISTS:
        return EventMediaSuggestionResponse(
            code=304,
            message="Media is already approved",
            status="media_exists",
        )
    return EventMediaSuggestionResponse(
        code=400,
        message="Bad suggestion url",
        status="bad_url",
    )


@client_api_method(TeamSocialMediaSuggestionMessage, TeamSocialMediaSuggestionResponse)
def suggest_team_social_media(
    request: TeamSocialMediaSuggestionMessage,
) -> TeamSocialMediaSuggestionResponse:
    current_user = ClientApiAuthHelper.get_current_user()
    if current_user is None:
        return TeamSocialMediaSuggestionResponse(
            code=401,
            message="Unauthorized to make suggestions",
            status="unauthorized",
        )

    team_key = request["team_key"]
    if not Team.validate_key_name(team_key) or Team.get_by_id(team_key) is None:
        return TeamSocialMediaSuggestionResponse(
            code=404,
            message="Team not found",
            status="bad_team",
        )

    status, _ = SuggestionCreator.createTeamMediaSuggestion(
        author_account_key=none_throws(current_user.account_key),
        media_url=request["media_url"],
        team_key=team_key,
        year_str=None,
        is_social=True,
    ).get_result()

    if status == SuggestionCreationStatus.SUCCESS:
        return TeamSocialMediaSuggestionResponse(
            code=200,
            message="Suggestion added",
            status="success",
        )
    if status == SuggestionCreationStatus.SUGGESTION_EXISTS:
        return TeamSocialMediaSuggestionResponse(
            code=304,
            message="Suggestion is already pending review",
            status="suggestion_exists",
        )
    if status == SuggestionCreationStatus.MEDIA_EXISTS:
        return TeamSocialMediaSuggestionResponse(
            code=304,
            message="Media is already approved",
            status="media_exists",
        )
    return TeamSocialMediaSuggestionResponse(
        code=400,
        message="Bad suggestion url",
        status="bad_url",
    )


@client_api_method(MatchVideoSuggestionMessage, MatchVideoSuggestionResponse)
def suggest_match_video(
    request: MatchVideoSuggestionMessage,
) -> MatchVideoSuggestionResponse:
    current_user = ClientApiAuthHelper.get_current_user()
    if current_user is None:
        return MatchVideoSuggestionResponse(
            code=401,
            message="Unauthorized to make suggestions",
            status="unauthorized",
        )

    match_key = request["match_key"]
    if not Match.validate_key_name(match_key) or Match.get_by_id(match_key) is None:
        return MatchVideoSuggestionResponse(
            code=404,
            message="Match not found",
            status="bad_match",
        )

    youtube_id = YouTubeVideoHelper.parse_id_from_url(request["youtube_url"])
    if not youtube_id:
        return MatchVideoSuggestionResponse(
            code=400,
            message="Bad suggestion url",
            status="bad_url",
        )

    status = SuggestionCreator.createMatchVideoYouTubeSuggestion(
        author_account_key=none_throws(current_user.account_key),
        youtube_id=youtube_id,
        match_key=match_key,
    )

    if status == SuggestionCreationStatus.SUCCESS:
        return MatchVideoSuggestionResponse(
            code=200,
            message="Suggestion added",
            status="success",
        )
    if status == SuggestionCreationStatus.SUGGESTION_EXISTS:
        return MatchVideoSuggestionResponse(
            code=304,
            message="Suggestion is already pending review",
            status="suggestion_exists",
        )
    return MatchVideoSuggestionResponse(
        code=304,
        message="Video is already approved",
        status="video_exists",
    )


@client_api_method(VideoPlaylistMessage, VideoPlaylistResponse)
def resolve_video_playlist(request: VideoPlaylistMessage) -> VideoPlaylistResponse:
    current_user = ClientApiAuthHelper.get_current_user()
    if current_user is None:
        return VideoPlaylistResponse(
            code=401,
            message="Unauthorized to resolve playlists",
            videos=[],
        )

    playlist_id = request["playlist_id"]
    if not playlist_id:
        return VideoPlaylistResponse(code=400, message="Missing playlist", videos=[])

    try:
        videos = YouTubeVideoHelper.videos_in_playlist(playlist_id).get_result()
    except Exception:
        return VideoPlaylistResponse(
            code=500, message="Unable to load playlist", videos=[]
        )

    return VideoPlaylistResponse(code=200, message="Playlist loaded", videos=videos)


@client_api_method(
    EventMatchVideosSuggestionMessage, EventMatchVideosSuggestionResponse
)
def suggest_event_match_videos(
    request: EventMatchVideosSuggestionMessage,
) -> EventMatchVideosSuggestionResponse:
    current_user = ClientApiAuthHelper.get_current_user()
    if current_user is None:
        return EventMatchVideosSuggestionResponse(
            code=401,
            message="Unauthorized to make suggestions",
            status="unauthorized",
            num_added=0,
        )

    event_key = request["event_key"]
    if not Event.validate_key_name(event_key) or Event.get_by_id(event_key) is None:
        return EventMatchVideosSuggestionResponse(
            code=404,
            message="Event not found",
            status="bad_event",
            num_added=0,
        )

    valid_match_keys = {
        key.id()
        for key in Match.query(Match.event == ndb.Key(Event, event_key)).fetch(
            keys_only=True
        )
    }

    num_added = 0
    for video in request["videos"]:
        match_key = f"{event_key}_{video['match_partial']}"
        if not video["video_id"] or match_key not in valid_match_keys:
            continue

        status = SuggestionCreator.createMatchVideoYouTubeSuggestion(
            author_account_key=none_throws(current_user.account_key),
            youtube_id=video["video_id"],
            match_key=match_key,
        )
        if status == SuggestionCreationStatus.SUCCESS:
            num_added += 1

    return EventMatchVideosSuggestionResponse(
        code=200,
        message=f"Added {num_added} suggestions",
        status="success",
        num_added=num_added,
    )


@client_api_method(VoidRequest, FavoriteCollection)
def list_favorites(req: VoidRequest) -> FavoriteCollection:
    current_user = ClientApiAuthHelper.get_current_user()
    if current_user is None:
        return FavoriteCollection(
            code=401,
            message="Unauthorized to list favorites",
            favorites=[],
        )

    account_key = none_throws(current_user.account_key)
    favorites = Favorite.query(ancestor=account_key).fetch()
    output = [
        FavoriteMessage(model_key=f.model_key, model_type=f.model_type)
        for f in favorites
    ]
    return FavoriteCollection(
        code=200,
        message="",
        favorites=output,
    )


@client_api_method(VoidRequest, SubscriptionCollection)
def list_subscriptions(req: VoidRequest) -> SubscriptionCollection:
    current_user = ClientApiAuthHelper.get_current_user()
    if current_user is None:
        return SubscriptionCollection(
            code=401,
            message="Unauthorized to list subscriptions",
            subscriptions=[],
        )

    account_key = none_throws(current_user.account_key)
    subscriptions = Subscription.query(ancestor=account_key).fetch()
    output = [
        SubscriptionMessage(
            model_key=s.model_key,
            model_type=s.model_type,
            notifications=[NOTIFICATION_TYPE_NAMES[n] for n in s.notification_types],
        )
        for s in subscriptions
    ]
    return SubscriptionCollection(
        code=200,
        message="",
        subscriptions=output,
    )


@client_api_method(ModelPreferenceMessage, BaseResponse)
def update_model_preferences(req: ModelPreferenceMessage) -> BaseResponse:
    current_user = ClientApiAuthHelper.get_current_user()
    if current_user is None:
        return BaseResponse(
            code=401,
            message="Unauthorized to update model preferences",
        )

    account_key = none_throws(current_user.account_key)
    user_id = str(account_key.id())
    model_key = req["model_key"]
    model_type = req["model_type"]

    unknown = [t for t in req["notifications"] if t not in NOTIFICATION_NAME_TO_TYPE]
    if unknown:
        return BaseResponse(
            code=400, message=f"Unknown notification types: {', '.join(unknown)}"
        )

    favorite_response: BaseResponse
    subscription_response: BaseResponse

    if req["favorite"]:
        fav = Favorite(
            parent=account_key,
            user_id=user_id,
            model_key=model_key,
            model_type=model_type,
        )
        result = MyTBAHelper.add_favorite(fav, req["device_key"])
        if result:
            favorite_response = BaseResponse(code=200, message="Favorite added")
        else:
            favorite_response = BaseResponse(
                code=304, message="Favorite already exists"
            )
    else:
        result = MyTBAHelper.remove_favorite(
            account_key, model_key, model_type, req["device_key"]
        )
        if result:
            favorite_response = BaseResponse(code=200, message="Favorite deleted")
        else:
            favorite_response = BaseResponse(code=404, message="Favorite not found")

    if req["notifications"]:
        sub = Subscription(
            parent=account_key,
            user_id=user_id,
            model_key=model_key,
            model_type=req["model_type"],
            notification_types=[
                NOTIFICATION_NAME_TO_TYPE[t] for t in req["notifications"]
            ],
        )
        result = MyTBAHelper.add_subscription(sub, req["device_key"])
        if result:
            subscription_response = BaseResponse(
                code=200, message="Subscription updated"
            )
        else:
            subscription_response = BaseResponse(
                code=304,
                message="Subscription already exists",
            )
    else:
        result = MyTBAHelper.remove_subscription(
            account_key, model_key, model_type, req["device_key"]
        )
        if result:
            subscription_response = BaseResponse(
                code=200, message="Subscription removed"
            )
        else:
            subscription_response = BaseResponse(
                code=404, message="Subscription not found"
            )

    output = UpdatePreferencesInternalResponse(
        favorite=favorite_response,
        subscription=subscription_response,
    )
    return BaseResponse(code=0, message=json.dumps(output))


def _api_read_key_message(key: ApiAuthAccess) -> ApiReadKeyMessage:
    return ApiReadKeyMessage(
        key=none_throws(key.key.string_id()),
        description=key.description,
        created=key.created.isoformat() if key.created else None,
    )


@client_api_method(VoidRequest, ApiKeysResponse)
def list_api_keys(req: VoidRequest) -> ApiKeysResponse:
    current_user = ClientApiAuthHelper.get_current_user()
    if current_user is None:
        return ApiKeysResponse(
            code=401,
            message="Unauthorized to list API keys",
            read_keys=[],
            write_keys=[],
        )

    read_keys = [_api_read_key_message(k) for k in current_user.api_read_keys]
    write_keys = [
        ApiWriteKeyMessage(
            auth_id=none_throws(k.key.string_id()),
            secret=k.secret or "",
            description=k.description,
            event_keys=[none_throws(e.string_id()) for e in k.event_list],
            auth_types=[
                WRITE_TYPE_NAMES[t] for t in k.auth_types_enum if t in WRITE_TYPE_NAMES
            ],
            expiration=k.expiration.isoformat() if k.expiration else None,
        )
        for k in current_user.api_write_keys
    ]
    return ApiKeysResponse(
        code=200,
        message="",
        read_keys=read_keys,
        write_keys=write_keys,
    )


@client_api_method(AddApiReadKeyMessage, AddApiReadKeyResponse)
def add_api_read_key(req: AddApiReadKeyMessage) -> AddApiReadKeyResponse:
    current_user = ClientApiAuthHelper.get_current_user()
    if current_user is None:
        return AddApiReadKeyResponse(code=401, message="Unauthorized to add an API key")

    description = req.get("description", "").strip()
    if not description:
        return AddApiReadKeyResponse(code=400, message="A description is required")

    api_key = current_user.add_api_read_key(description)
    return AddApiReadKeyResponse(
        code=200,
        message="Read API key added",
        read_key=_api_read_key_message(api_key),
    )


@client_api_method(DeleteApiReadKeyMessage, BaseResponse)
def delete_api_read_key(req: DeleteApiReadKeyMessage) -> BaseResponse:
    current_user = ClientApiAuthHelper.get_current_user()
    if current_user is None:
        return BaseResponse(code=401, message="Unauthorized to delete an API key")

    api_key = current_user.api_read_key(req["key_id"])
    if api_key is None:
        return BaseResponse(code=404, message="API key not found")

    current_user.delete_api_key(api_key)
    return BaseResponse(code=200, message="Read API key deleted")


@client_api_method(ApiWriteKeyRequestMessage, ApiWriteKeyRequestResponse)
def request_api_write_key(
    req: ApiWriteKeyRequestMessage,
) -> ApiWriteKeyRequestResponse:
    current_user = ClientApiAuthHelper.get_current_user()
    if current_user is None:
        return ApiWriteKeyRequestResponse(
            code=401,
            message="Unauthorized to request write keys",
            status="unauthorized",
        )

    event_key = req["event_key"].strip()
    if not Event.validate_key_name(event_key):
        return ApiWriteKeyRequestResponse(
            code=404,
            message="Event not found",
            status=SuggestionCreationStatus.BAD_EVENT.value,
        )

    affiliation = req["affiliation"].strip()
    auth_types = req["auth_types"]
    account_key = none_throws(current_user.account_key)
    status = SuggestionCreator.createApiWriteSuggestion(
        author_account_key=account_key,
        event_key=event_key,
        affiliation=affiliation,
        auth_types=auth_types,
    )

    if status == SuggestionCreationStatus.SUCCESS:
        SuggestionNotifier.apiwrite_requested(
            account_key,
            event_key,
            role=affiliation,
            auth_types=SuggestionCreator.requestable_auth_types(
                none_throws(Event.get_by_id(event_key)), auth_types
            ),
        )
        return ApiWriteKeyRequestResponse(
            code=200, message="Write key request added", status=status.value
        )
    if status == SuggestionCreationStatus.NO_AFFILIATION:
        return ApiWriteKeyRequestResponse(
            code=400, message="An affiliation is required", status=status.value
        )
    return ApiWriteKeyRequestResponse(
        code=404, message="Event not found", status=status.value
    )


def _webhook_message(webhook: MobileClient) -> WebhookMessage:
    return WebhookMessage(
        webhook_id=str(webhook.key.id()),
        name=webhook.display_name,
        url=webhook.messaging_id,
        secret=webhook.secret or "",
        verified=webhook.verified,
    )


def _get_webhook(account_key: ndb.Key, webhook_id: str) -> MobileClient | None:
    if not webhook_id.isdigit():
        return None
    webhook = MobileClient.get_by_id(int(webhook_id), parent=account_key)
    if webhook is None or webhook.client_type != ClientType.WEBHOOK:
        return None
    return webhook


@client_api_method(VoidRequest, ListWebhooksResponse)
def list_webhooks(req: VoidRequest) -> ListWebhooksResponse:
    current_user = ClientApiAuthHelper.get_current_user()
    if current_user is None:
        return ListWebhooksResponse(
            code=401, message="Unauthorized to list webhooks", webhooks=[]
        )

    webhooks = MobileClient.query(
        MobileClient.client_type == ClientType.WEBHOOK,
        ancestor=none_throws(current_user.account_key),
    ).fetch()
    return ListWebhooksResponse(
        code=200, message="", webhooks=[_webhook_message(w) for w in webhooks]
    )


@client_api_method(AddWebhookMessage, AddWebhookResponse)
def add_webhook(req: AddWebhookMessage) -> AddWebhookResponse:
    current_user = ClientApiAuthHelper.get_current_user()
    if current_user is None:
        return AddWebhookResponse(code=401, message="Unauthorized to add a webhook")

    name = req.get("name", "").strip()
    url = req.get("url", "").strip()
    if not name or not url:
        return AddWebhookResponse(code=400, message="A name and URL are required")

    account_key = none_throws(current_user.account_key)
    secret = uuid.uuid4().hex
    verification_code = TBANSHelper.verify_webhook(url, secret)
    webhook = MobileClient.query(
        MobileClient.messaging_id == url, ancestor=account_key
    ).get()
    if webhook is None:
        webhook = MobileClient(
            parent=account_key,
            user_id=str(account_key.id()),
            messaging_id=url,
            display_name=name,
            client_type=ClientType.WEBHOOK,
        )
    webhook.secret = secret
    webhook.verification_code = verification_code
    webhook.verified = False
    webhook.put()
    return AddWebhookResponse(
        code=200, message="Webhook added", webhook=_webhook_message(webhook)
    )


@client_api_method(VerifyWebhookMessage, BaseResponse)
def verify_webhook(req: VerifyWebhookMessage) -> BaseResponse:
    current_user = ClientApiAuthHelper.get_current_user()
    if current_user is None:
        return BaseResponse(code=401, message="Unauthorized to verify a webhook")

    webhook = _get_webhook(none_throws(current_user.account_key), req["webhook_id"])
    if webhook is None:
        return BaseResponse(code=404, message="Webhook not found")

    if req.get("code", "").strip() != webhook.verification_code:
        return BaseResponse(code=400, message="Incorrect verification code")

    webhook.verified = True
    webhook.put()
    return BaseResponse(code=200, message="Webhook verified")


@client_api_method(WebhookIdMessage, BaseResponse)
def send_webhook_verification(req: WebhookIdMessage) -> BaseResponse:
    current_user = ClientApiAuthHelper.get_current_user()
    if current_user is None:
        return BaseResponse(code=401, message="Unauthorized to verify a webhook")

    webhook = _get_webhook(none_throws(current_user.account_key), req["webhook_id"])
    if webhook is None:
        return BaseResponse(code=404, message="Webhook not found")

    webhook.verification_code = TBANSHelper.verify_webhook(
        webhook.messaging_id, none_throws(webhook.secret)
    )
    webhook.verified = False
    webhook.put()
    return BaseResponse(code=200, message="Verification code sent")


@client_api_method(WebhookIdMessage, BaseResponse)
def delete_webhook(req: WebhookIdMessage) -> BaseResponse:
    current_user = ClientApiAuthHelper.get_current_user()
    if current_user is None:
        return BaseResponse(code=401, message="Unauthorized to delete a webhook")

    webhook = _get_webhook(none_throws(current_user.account_key), req["webhook_id"])
    if webhook is None:
        return BaseResponse(code=404, message="Webhook not found")

    webhook.key.delete()
    return BaseResponse(code=200, message="Webhook deleted")


@client_api_method(WebhookTestMessage, BaseResponse)
def send_webhook_test(req: WebhookTestMessage) -> BaseResponse:
    current_user = ClientApiAuthHelper.get_current_user()
    if current_user is None:
        return BaseResponse(code=401, message="Unauthorized to test a webhook")

    notification_type = NOTIFICATION_NAME_TO_TYPE.get(req["notification_type"])
    if notification_type is None:
        return BaseResponse(code=400, message="Unknown notification type")

    webhook = _get_webhook(none_throws(current_user.account_key), req["webhook_id"])
    if webhook is None:
        return BaseResponse(code=404, message="Webhook not found")
    if not webhook.verified:
        return BaseResponse(code=400, message="Webhook is not verified")

    sent = TBANSHelper.send_webhook_test(
        webhook,
        notification_type,
        event_key=req.get("event_key"),
        match_key=req.get("match_key"),
        district_key=req.get("district_key"),
    )
    if not sent:
        return BaseResponse(
            code=400,
            message="Failed to send the test. Check that the keys are valid for this notification type.",
        )
    return BaseResponse(code=200, message="Test notification sent")
