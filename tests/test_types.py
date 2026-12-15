#  Copyright 2026 casaGeo Data + Services GmbH
#
#  Licensed under the Apache License, Version 2.0 (the "License");
#  you may not use this file except in compliance with the License.
#  You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
#  Unless required by applicable law or agreed to in writing, software
#  distributed under the License is distributed on an "AS IS" BASIS,
#  WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
#  See the License for the specific language governing permissions and
#  limitations under the License.
#
#  SPDX-License-Identifier: Apache-2.0

import unittest
from datetime import datetime
from unittest.mock import patch
from uuid import uuid4

from pandas import DataFrame

import casageo.coder as cc
import casageo.tools as ct
from casageo.tools._errors import APIReturnTypeError, CasaGeoError, SubqueryError
from casageo.tools._types import MultiResult

API_KEY = "XXXXX-XXXXX-XXXXX-XXXXX"


class TestMultiResult(unittest.TestCase):
    def test_invalid_response_envelope_becomes_query_errors(self):
        results = MultiResult(
            ["not", "an", "object"],
            ids=["one", "two"],
            options={},
            start_index=4,
        )

        self.assertEqual(len(results), 2)
        self.assertEqual(results.json(), ["not", "an", "object"])
        for index, result in enumerate(results, start=4):
            error = result.error()
            assert isinstance(error, CasaGeoError)
            self.assertIn(f"at index [{index}]", error.__notes__)

    def test_invalid_results_container_becomes_query_errors(self):
        results = MultiResult(
            {"results": "not a list"},
            ids=["one", "two"],
            options={},
            start_index=5,
        )

        self.assertEqual(len(results), 2)
        for index, result in enumerate(results, start=5):
            error = result.error()
            assert isinstance(error, CasaGeoError)
            self.assertIn(f"at index [{index}]", error.__notes__)

    def test_invalid_entry_does_not_discard_valid_entries_or_metadata(self):
        timestamp = datetime.fromisoformat("2026-01-02T03:04:05")
        request_id = uuid4()
        response = {
            "timestamp": timestamp.isoformat(),
            "request_id": str(request_id),
            "results": [
                {"value": {"valid": True}},
                {"value": "not an object"},
            ],
        }

        results = MultiResult(
            response,
            ids=["one", "two"],
            options={},
            start_index=7,
        )

        self.assertEqual(len(results), 2)
        self.assertTrue(results[0])
        self.assertEqual(results[0].json(), {"valid": True})
        error = results[1].error()
        assert isinstance(error, APIReturnTypeError)
        self.assertEqual(error.__notes__, ["at index [8]"])
        self.assertEqual(results.timestamp(), timestamp)
        self.assertEqual(results.uuid(), request_id)
        self.assertEqual(response["results"][1], {"value": "not an object"})

    def test_missing_results_preserves_error_indices_without_mutating_response(self):
        response = {
            "results": [{"error": {"code": "failed", "message": "Request failed"}}],
        }

        results = MultiResult(
            response,
            ids=["one", "two"],
            options={},
            start_index=8,
        )

        self.assertEqual(len(results), 2)
        self.assertEqual(
            response,
            {
                "results": [{"error": {"code": "failed", "message": "Request failed"}}],
            },
        )

        indices = []
        for result in results:
            error = result.error()
            assert isinstance(error, SubqueryError)
            assert error.index is not None
            indices.append(error.index)
        self.assertEqual(indices, [8, 9])

    def test_invalid_error_container_becomes_query_errors(self):
        results = MultiResult(
            {"error": "not an object"},
            ids=["one", "two"],
            options={},
            start_index=3,
        )

        self.assertEqual(len(results), 2)
        for index, result in enumerate(results, start=3):
            error = result.error()
            assert isinstance(error, CasaGeoError)
            self.assertIn(f"at index [{index}]", error.__notes__)


class TestMalformedGeocodeBatch(unittest.TestCase):
    def setUp(self):
        self.client = ct.CasaGeoClient(API_KEY)

    def tearDown(self):
        self.client.close()

    @patch("casageo.tools._client.CasaGeoClient.request", autospec=True)
    def test_later_batch_is_processed_after_malformed_response(self, mock):
        mock.side_effect = [
            ["not", "an", "object"],
            {"results": [{"value": {"items": []}}]},
        ]
        queries = DataFrame({"id": range(6), "address": ["address"] * 6})

        results = cc.geocode(self.client, queries)

        mock.assert_called()
        self.assertEqual(mock.call_count, 2)
        self.assertEqual(results["id"].to_list(), list(range(6)))
        self.assertTrue(results["error_message"].iloc[:5].notna().all())
        self.assertIsNone(results["error_message"].iloc[5])


if __name__ == "__main__":
    unittest.main()
