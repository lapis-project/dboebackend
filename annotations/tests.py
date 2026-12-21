import json
from unittest.mock import Mock, patch

from django.test import SimpleTestCase, override_settings
from rest_framework.test import APIRequestFactory

from .api_views import dboe_query, dboe_query_by_id


@override_settings(ES_DBOE="http://localhost:9200")
class DboeQueryTests(SimpleTestCase):
    def setUp(self):
        self.factory = APIRequestFactory()

    @patch("urllib3.HTTPConnectionPool.urlopen", autospec=True)
    def test_query_by_id(self, urlopen):
        source = {"title": "Example"}
        urlopen.side_effect = [
            self.elasticsearch_response({"count": 1}),
            self.elasticsearch_response({"hits": {"hits": [{"_source": source}]}}),
        ]

        response = dboe_query_by_id(
            self.factory.get("/api/dboe-query-by-id/d144_153_qdbn-d16e129"),
            dboe_id="d144_153_qdbn-d16e129",
        )

        self.assertEqual(response.data, {"results": source})
        query = {
            "query": {
                "multi_match": {
                    "query": "d144_153_qdbn-d16e129",
                    "fields": ["_id"],
                }
            }
        }
        self.assertEqual(urlopen.call_args_list[0].args[1:3], ("GET", "/dboe/_count"))
        self.assertEqual(urlopen.call_args_list[1].args[1:3], ("GET", "/dboe/_search"))
        self.assertEqual(json.loads(urlopen.call_args_list[0].args[3]), query)
        self.assertEqual(
            json.loads(urlopen.call_args_list[1].args[3]),
            {**query, "from": 0, "size": 1},
        )

    @patch("urllib3.HTTPConnectionPool.urlopen", autospec=True)
    def test_query_returns_search_response(self, urlopen):
        results = {"hits": {"total": 2, "hits": [{"_source": {"title": "Example"}}]}}
        urlopen.side_effect = [
            self.elasticsearch_response({"count": 2}),
            self.elasticsearch_response(results),
        ]

        response = dboe_query(self.factory.get("/api/dboe-query/", {"q": "example"}))

        self.assertEqual(response.data, {"results": results})
        query = {"query": {"multi_match": {"query": "example", "fields": ["*"]}}}
        self.assertEqual(json.loads(urlopen.call_args_list[0].args[3]), query)
        self.assertEqual(
            json.loads(urlopen.call_args_list[1].args[3]),
            {**query, "from": 0, "size": 2},
        )

    @patch("urllib3.HTTPConnectionPool.urlopen", autospec=True)
    def test_query_with_no_matches(self, urlopen):
        results = {"hits": {"total": 0, "hits": []}}
        urlopen.side_effect = [
            self.elasticsearch_response({"count": 0}),
            self.elasticsearch_response(results),
        ]

        response = dboe_query(self.factory.get("/api/dboe-query/", {"q": "missing"}))

        self.assertEqual(response.data, {"results": results})
        self.assertEqual(json.loads(urlopen.call_args_list[1].args[3])["size"], 0)

    @patch("urllib3.HTTPConnectionPool.urlopen", autospec=True)
    def test_empty_query_returns_none_without_search(self, urlopen):
        response = dboe_query(self.factory.get("/api/dboe-query/"))

        self.assertEqual(response.data, {"results": None})
        urlopen.assert_not_called()

    @staticmethod
    def elasticsearch_response(data):
        return Mock(
            status=200,
            data=json.dumps(data).encode(),
            getheaders=Mock(return_value={}),
        )
