"""Thin wrapper over the YouTube Data API v3. The rest of the code only uses these methods,
so tests swap in a fake."""
from __future__ import annotations

import time

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube",  # needed for playlists
]
TOKEN_URI = "https://oauth2.googleapis.com/token"


class YouTubeClient:
    def __init__(self, client_id: str, client_secret: str, refresh_token: str):
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build

        creds = Credentials(
            token=None,
            refresh_token=refresh_token,
            client_id=client_id,
            client_secret=client_secret,
            token_uri=TOKEN_URI,
            scopes=SCOPES,
        )
        self.api = build("youtube", "v3", credentials=creds, cache_discovery=False)

    def my_channel(self) -> tuple[str, str]:
        """(id, title) of the channel the refresh token belongs to."""
        items = self.api.channels().list(part="snippet", mine=True).execute().get("items", [])
        if not items:
            raise RuntimeError("This Google account has no YouTube channel.")
        return items[0]["id"], items[0]["snippet"]["title"]

    # --- videos -----------------------------------------------------------
    def upload_video(self, path, body: dict, *, chunk_mb: int = 8, max_retries: int = 5) -> str:
        """Resumable upload with retry on transient errors. Returns the new video id."""
        from googleapiclient.errors import HttpError
        from googleapiclient.http import MediaFileUpload

        media = MediaFileUpload(str(path), chunksize=chunk_mb * 1024 * 1024, resumable=True)
        request = self.api.videos().insert(part="snippet,status", body=body, media_body=media)
        response, retries = None, 0
        while response is None:
            try:
                _, response = request.next_chunk()
            except HttpError as e:
                if e.resp.status in (500, 502, 503, 504) and retries < max_retries:
                    retries += 1
                    time.sleep(2 ** retries)
                    continue
                raise
            except (ConnectionError, TimeoutError):
                if retries < max_retries:
                    retries += 1
                    time.sleep(2 ** retries)
                    continue
                raise
        return response["id"]

    def set_thumbnail(self, video_id: str, path) -> None:
        from googleapiclient.http import MediaFileUpload

        self.api.thumbnails().set(videoId=video_id, media_body=MediaFileUpload(str(path))).execute()

    # --- playlists --------------------------------------------------------
    def list_my_playlists(self) -> dict[str, str]:
        """title -> playlist id for the authorised channel."""
        out, token = {}, None
        while True:
            resp = self.api.playlists().list(part="snippet", mine=True, maxResults=50, pageToken=token).execute()
            for p in resp.get("items", []):
                out[p["snippet"]["title"]] = p["id"]
            token = resp.get("nextPageToken")
            if not token:
                return out

    def create_playlist(self, title: str, privacy: str) -> str:
        body = {"snippet": {"title": title}, "status": {"privacyStatus": privacy}}
        return self.api.playlists().insert(part="snippet,status", body=body).execute()["id"]

    def add_to_playlist(self, playlist_id: str, video_id: str) -> None:
        body = {"snippet": {"playlistId": playlist_id,
                            "resourceId": {"kind": "youtube#video", "videoId": video_id}}}
        self.api.playlistItems().insert(part="snippet", body=body).execute()
