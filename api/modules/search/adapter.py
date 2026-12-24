"""Bounded Elasticsearch HTTP adapter. No caller-controlled DSL, host or index."""

import threading
from typing import Protocol
import httpx

_ES_POOL_LOCK = threading.Lock()
_ES_POOL: dict[tuple, "Elasticsearch"] = {}

MAPPING = {
    "dynamic": "strict",
    "properties": {
        "id": {"type": "keyword"},
        "store_id": {"type": "keyword"},
        "store_name": {"type": "text"},
        "store_location": {"type": "text"},
        "name": {"type": "text"},
        "description": {"type": "text"},
        "category": {"type": "keyword"},
        "attributes": {"type": "flattened"},
        "currency": {"type": "keyword"},
        "asking_price_minor": {"type": "long"},
        "negotiable": {"type": "boolean"},
        "available": {"type": "boolean"},
        "image_url": {"type": "keyword", "index": False},
        "revision": {"type": "long"},
        "visible": {"type": "boolean"},
        "variants": {
            "type": "nested",
            "dynamic": "strict",
            "properties": {
                "id": {"type": "keyword"},
                "attributes": {"type": "flattened"},
                "asking_price_minor": {"type": "long"},
                "available": {"type": "boolean"},
                "units": {
                    "type": "nested",
                    "dynamic": "strict",
                    "properties": {
                        "name": {"type": "keyword"},
                        "base_units_per_unit": {"type": "keyword"},
                        "minimum_quantity": {"type": "keyword"},
                        "increment": {"type": "keyword"},
                    },
                },
            },
        },
    },
}


class SearchUnavailable(RuntimeError):
    pass


class ProjectionPort(Protocol):
    def upsert(self, index: str, ident: str, document: dict, version: int): ...
    def search(
        self, alias: str, query: str, store_id, category, offset: int, size: int
    ): ...


class Elasticsearch:
    def __init__(self, settings, *, pooled: bool = False):
        url = settings.SEARCH_URL.get_secret_value()
        if not url:
            raise SearchUnavailable("Search is not configured")
        self._pooled = pooled
        self.client = httpx.Client(
            base_url=url.rstrip("/") + "/",
            verify=settings.SERVICE_CA_FILE or True,
            timeout=httpx.Timeout(
                settings.IO_TIMEOUT_SECONDS, connect=settings.IO_CONNECT_TIMEOUT_SECONDS
            ),
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
            headers={
                "Authorization": "ApiKey " + settings.SEARCH_API_KEY.get_secret_value()
            }
            if settings.SEARCH_API_KEY.get_secret_value()
            else {},
            follow_redirects=False,
        )

    def close(self):
        if not self._pooled:
            self.client.close()

    def request(self, method, path, *, body=None, params=None, allowed=()):
        try:
            response = self.client.request(method, path, json=body, params=params)
            if response.status_code in allowed:
                return response
            response.raise_for_status()
            return response
        except (httpx.HTTPError, ValueError):
            raise SearchUnavailable("Search temporarily unavailable") from None

    def create(self, index):
        response = self.request(
            "PUT",
            index,
            body={
                "settings": {"number_of_shards": 1, "number_of_replicas": 0},
                "mappings": MAPPING,
            },
            allowed=(400,),
        )
        if (
            response.status_code == 400
            and response.json().get("error", {}).get("type")
            != "resource_already_exists_exception"
        ):
            raise SearchUnavailable("Index definition rejected")
        return response.status_code != 400

    def cutover(self, alias, index):
        response = self.request("GET", "_alias/" + alias, allowed=(404,))
        old = [] if response.status_code == 404 else list(response.json())
        actions = [{"remove": {"index": name, "alias": alias}} for name in old]
        actions.append({"add": {"index": index, "alias": alias}})
        self.request("POST", "_aliases", body={"actions": actions})

    def upsert(self, index, ident, document, version):
        # Persistent tombstone documents retain version ordering beyond ES gc_deletes.
        self.request(
            "PUT",
            index + "/_doc/" + ident,
            body=document,
            params={"version": version, "version_type": "external_gte"},
            allowed=(409,),
        )

    def refresh(self, index):
        self.request("POST", index + "/_refresh")

    def search(self, alias, query, store_id, category, offset, size):
        filters = [{"term": {"visible": True}}]
        if store_id:
            filters.append({"term": {"store_id": str(store_id)}})
        if category:
            filters.append({"term": {"category": category}})
        must = (
            [
                {
                    "multi_match": {
                        "query": query,
                        "fields": [
                            "name^3",
                            "description",
                            "store_name",
                            "store_location",
                        ],
                    }
                }
            ]
            if query
            else [{"match_all": {}}]
        )
        body = {
            "from": offset,
            "size": size,
            "track_total_hits": False,
            "_source": ["id", "revision"],
            "query": {"bool": {"filter": filters, "must": must}},
        }
        return self.request("POST", alias + "/_search", body=body).json()["hits"][
            "hits"
        ]


def shared_elasticsearch(settings) -> Elasticsearch:
    """Return a pooled Elasticsearch client reused across requests."""
    url = settings.SEARCH_URL.get_secret_value()
    if not url:
        raise SearchUnavailable("Search is not configured")
    key = (
        url.rstrip("/"),
        settings.SEARCH_API_KEY.get_secret_value(),
        settings.SERVICE_CA_FILE or True,
        settings.IO_TIMEOUT_SECONDS,
        settings.IO_CONNECT_TIMEOUT_SECONDS,
    )
    with _ES_POOL_LOCK:
        instance = _ES_POOL.get(key)
        if instance is None or instance.client.is_closed:
            instance = Elasticsearch(settings, pooled=True)
            _ES_POOL[key] = instance
        return instance
