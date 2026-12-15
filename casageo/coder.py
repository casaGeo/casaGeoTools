#  Copyright 2026 casaGeo Data + Services GmbH <info@casageo.de>
#
#  Licensed under the Apache License, Version 2.0 (the "License");
#  you may not use this file except in compliance with the License.
#  You may obtain a copy of the License at
#
#      https://www.apache.org/licenses/LICENSE-2.0
#
#  Unless required by applicable law or agreed to in writing, software
#  distributed under the License is distributed on an "AS IS" BASIS,
#  WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
#  See the License for the specific language governing permissions and
#  limitations under the License.
#
#  SPDX-License-Identifier: Apache-2.0

"""
This module provides geocoding and search operations.
"""

import argparse
import logging
import os
import sys
from collections.abc import Generator, Mapping, Sequence
from enum import StrEnum
from itertools import batched
from typing import Any, Final, cast

from geopandas import GeoDataFrame
from pandas import DataFrame
from typing_extensions import deprecated

from casageo.tools import CasaGeoClient, _util
from casageo.tools._types import CasaGeoResult, MultiResult, multi_results_to_dataframe
from casageo.tools._util import (
    and_then,
    delna,
    dict_to_point,
    duplicates,
    get_average,
    getpoint,
    point_xy,
    split_if_str,
    to_records,
)

# Constants


class AddressNamesMode(StrEnum):
    """Address name selection modes."""

    DEFAULT = "default"
    MATCHED = "matched"
    NORMALIZED = "normalized"


class PostalCodeMode(StrEnum):
    """Postal code processing modes."""

    DEFAULT = "default"
    CITY_LOOKUP = "cityLookup"
    DISTRICT_LOOKUP = "districtLookup"


# Coder

DEFAULT_REQUEST_ID: Final[int] = 1
"""The default ID value for single-shot requests."""

DEFAULT_ADDRESS_NAMES_MODE: Final[AddressNamesMode] = AddressNamesMode.DEFAULT
"""The default address names mode."""

DEFAULT_POSTAL_CODE_MODE: Final[PostalCodeMode] = PostalCodeMode.DEFAULT
"""The default postal code mode."""

# Geocode

GEOCODE_CHUNK_SIZE: Final[int] = 5
"""The internal chunk size for :func:`geocode` queries."""

MINIMUM_GEOCODE_LIMIT: Final[int] = 1
"""The minimum limit on the number of computed results for :func:`geocode` queries."""

MAXIMUM_GEOCODE_LIMIT: Final[int] = 100
"""The maximum limit on the number of computed results for :func:`geocode` queries."""

DEFAULT_GEOCODE_LIMIT: Final[int] = 20
"""The default limit on the number of computed results for :func:`geocode` queries."""

# POI

POI_CHUNK_SIZE: Final[int] = 5
"""The internal chunk size for :func:`poi` queries."""

MINIMUM_POI_LIMIT: Final[int] = 1
"""The minimum limit on the number of computed results for :func:`poi` queries."""

MAXIMUM_POI_LIMIT: Final[int] = 100
"""The maximum limit on the number of computed results for :func:`poi` queries."""

DEFAULT_POI_LIMIT: Final[int] = 20
"""The default limit on the number of computed results for :func:`poi` queries."""

_logger = logging.getLogger(__name__)


class GeocodeResult(CasaGeoResult):
    """
    Represents the result of a singular :func:`geocode` query.

    :meta private:
    """

    def dataframe(
        self,
        id_: Any | None = None,
        *,
        address_details: bool = False,
        coordinates: bool = False,
        match_quality: bool = False,
        error_info: bool = False,
    ) -> GeoDataFrame:
        """
        Return the result as a GeoDataFrame.

        The shape of the resulting dataframe matches the result of the
        :func:`geocode` function, except that error information is only
        included when ``error_info`` is set to ``True``.

        Args:
            id_: Fixed identifier to be added to each row. Defaults to 1.
            address_details: Include additional address details in the result.
            coordinates: Include numeric coordinate columns in the result.
            match_quality: Include match quality scores in the result.
            error_info: Include error information in the result.

        Returns:
            ~geopandas.GeoDataFrame: The list of determined locations as
            a GeoDataFrame.
        """

        if id_ is None:
            id_ = DEFAULT_REQUEST_ID

        def item2row(item, subid: int, navid: int) -> dict[str, Any]:
            row = {}

            address = item.get("address", {})
            scoring = item.get("scoring", {})

            if True:
                # fmt: off
                row["id"]               = id_
                row["subid"]            = subid
                row["navid"]            = navid
                row["address"]          = item.get("title")
                row["resulttype"]       = item.get("resultType")
                row["position"]         = and_then(item.get("position"), dict_to_point)
                row["navigation"]       = and_then(item.get("access"), dict_to_point)
                row["distance"]         = item.get("distance")
                row["relevance"]        = scoring.get("queryScore")
                row["timestamp"]        = self._timestamp
                # fmt: on

            if address_details:
                # fmt: off
                row["postaladdress"]    = address.get("label")
                row["country"]          = address.get("countryName")
                row["countrycode"]      = address.get("countryCode")
                row["state"]            = address.get("state")
                row["statecode"]        = address.get("stateCode")
                row["county"]           = address.get("county")
                row["countycode"]       = address.get("countyCode")
                row["city"]             = address.get("city")
                row["district"]         = address.get("district")
                row["subdistrict"]      = address.get("subdistrict")
                row["street"]           = address.get("street")
                # row["streets"]          = address.get("streets")
                row["block"]            = address.get("block")
                row["subblock"]         = address.get("subblock")
                row["postalcode"]       = address.get("postalCode")
                row["housenumber"]      = address.get("houseNumber")
                row["building"]         = address.get("building")
                row["unit"]             = address.get("unit")
                # fmt: on

            if coordinates:
                position = item.get("position", {})
                access = item.get("access", {})
                # fmt: off
                row["position_longitude"]       = position.get("lng")
                row["position_latitude"]        = position.get("lat")
                row["navigation_longitude"]     = access.get("lng")
                row["navigation_latitude"]      = access.get("lat")
                # fmt: on

            if match_quality:
                score = scoring.get("fieldScore", {})
                # fmt: off
                row["mq_country"]       = score.get("country")
                row["mq_countrycode"]   = score.get("countryCode")
                row["mq_state"]         = score.get("state")
                row["mq_statecode"]     = score.get("stateCode")
                row["mq_county"]        = score.get("county")
                row["mq_countycode"]    = score.get("countyCode")
                row["mq_city"]          = score.get("city")
                row["mq_district"]      = score.get("district")
                row["mq_subdistrict"]   = score.get("subdistrict")
                row["mq_street"]        = and_then(score.get("streets"), get_average)
                # row["mq_streets"]       = score.get("streets")
                row["mq_block"]         = score.get("block")
                row["mq_subblock"]      = score.get("subblock")
                row["mq_postalcode"]    = score.get("postalCode")
                row["mq_housenumber"]   = score.get("houseNumber")
                row["mq_building"]      = score.get("building")
                row["mq_unit"]          = score.get("unit")
                row["mq_placename"]     = score.get("placeName")
                row["mq_ontologyname"]  = score.get("ontologyName")
                # fmt: on

            return row

        data = [
            item2row(item | {"access": access}, subid, navid)
            for subid, item in enumerate(self._data.get("items") or [{}])
            for navid, access in enumerate(item.get("access") or [{}])
        ]

        df = GeoDataFrame(data, geometry="position", crs="EPSG:4326")

        if error_info:
            err = self.error()
            # fmt: off
            df["error_code"]        = getattr(err, "code", "generic") if err else None
            df["error_message"]     = str(err) if err else None
            # fmt: on

        return df


class PoiResult(CasaGeoResult):
    """
    Represents the result of a singular :func:`poi` query.

    :meta private:
    """

    def dataframe(
        self,
        id_: Any | None = None,
        *,
        address_details: bool = False,
        coordinates: bool = False,
        category_codes: bool = False,
        error_info: bool = False,
    ) -> GeoDataFrame:
        """
        Return the result as a GeoDataFrame.

        The shape of the resulting dataframe matches the result of the
        :func:`poi` function, except that error information is only
        included when ``error_info`` is set to ``True``.

        Args:
            id_: Fixed identifier to be added to each row. Defaults to 1.
            address_details: Include additional address details in the result.
            coordinates: Include numeric coordinate columns in the result.
            category_codes: Include category, chain and food type IDs in the result.
            error_info: Include error information in the result.

        Returns:
            ~geopandas.GeoDataFrame: The list of determined locations as
            a GeoDataFrame.
        """

        if id_ is None:
            id_ = DEFAULT_REQUEST_ID

        def item2row(item, subid: int, navid: int) -> dict[str, Any]:
            row = {}

            address = item.get("address", {})

            if True:
                # fmt: off
                row["id"]               = id_
                row["subid"]            = subid
                row["navid"]            = navid
                row["title"]            = item.get("title")
                row["resulttype"]       = item.get("resultType")
                row["position"]         = and_then(item.get("position"), dict_to_point)
                row["navigation"]       = and_then(item.get("access"), dict_to_point)
                row["distance"]         = item.get("distance")
                row["timestamp"]        = self._timestamp
                # fmt: on

            if address_details:
                # fmt: off
                row["postaladdress"]    = address.get("label")
                row["country"]          = address.get("countryName")
                row["countrycode"]      = address.get("countryCode")
                row["state"]            = address.get("state")
                row["statecode"]        = address.get("stateCode")
                row["county"]           = address.get("county")
                row["countycode"]       = address.get("countyCode")
                row["city"]             = address.get("city")
                row["district"]         = address.get("district")
                row["subdistrict"]      = address.get("subdistrict")
                row["street"]           = address.get("street")
                row["streets"]          = address.get("streets")
                row["block"]            = address.get("block")
                row["subblock"]         = address.get("subblock")
                row["postalcode"]       = address.get("postalCode")
                row["housenumber"]      = address.get("houseNumber")
                row["building"]         = address.get("building")
                row["unit"]             = address.get("unit")
                # fmt: on

            if coordinates:
                position = item.get("position", {})
                access = item.get("access", {})
                # fmt: off
                row["position_longitude"]       = position.get("lng")
                row["position_latitude"]        = position.get("lat")
                row["navigation_longitude"]     = access.get("lng")
                row["navigation_latitude"]      = access.get("lat")
                # fmt: on

            if category_codes:
                # fmt: off
                row["here_categories"]  = and_then(item.get("categories"), lambda cs: [c["id"] for c in cs])
                row["here_chains"]      = and_then(item.get("chains"),     lambda cs: [c["id"] for c in cs])
                row["here_foodtypes"]   = and_then(item.get("foodTypes"),  lambda cs: [c["id"] for c in cs])
                # fmt: on

            return row

        data = [
            item2row(item | {"access": access}, subid, navid)
            for subid, item in enumerate(self._data.get("items") or [{}])
            for navid, access in enumerate(item.get("access") or [{}])
        ]

        df = GeoDataFrame(data, geometry="position", crs="EPSG:4326")

        if error_info:
            err = self.error()
            # fmt: off
            df["error_code"]        = getattr(err, "code", "generic") if err else None
            df["error_message"]     = str(err) if err else None
            # fmt: on

        return df

    # https://www.here.com/docs/bundle/geocoding-and-search-api-developer-guide/page/topics-places/places-category-system-full.html
    def category_dataframe(self) -> DataFrame:
        """
        Returns a DataFrame containing category information about the search results.
        """
        data: list[dict[str, Any]] = []
        for index, item in enumerate(self._data.get("items", [])):
            for category in item.get("categories", []):
                data.append(row := {})
                # fmt: off
                row["subid"]                = index
                row["category_code"]        = category.get("id")
                row["category_name"]        = category.get("name")
                row["category_isprimary"]   = category.get("primary", False)
                # fmt: on

        return DataFrame(data)

    def contact_dataframe(self) -> DataFrame:
        """
        Returns a DataFrame containing contact information about the search results.
        """
        data: list[dict[str, Any]] = []
        for index, item in enumerate(self._data.get("items", [])):
            for contact_map in item.get("contacts", []):
                for contact_type, contact_info_list in contact_map.items():
                    for contact_info in contact_info_list:
                        data.append(row := {})
                        categories = contact_info.get("categories")
                        # fmt: off
                        row["subid"]                = index
                        row["contact_type"]         = contact_type
                        row["contact_label"]        = contact_info.get("label")
                        row["contact_value"]        = contact_info.get("value")
                        row["contact_categories"]   = [ct["id"] for ct in categories] if categories is not None else None  # type: ignore[assignment]
                        # fmt: on

        return DataFrame(data)

    # TODO: Opening hours information dataframe method.


@deprecated("Class AddressResult is a deprecated alias for GeocodeResult")
class AddressResult(GeocodeResult):
    """
    Deprecated alias for :class:`GeocodeResult`.

    .. version-deprecated:: 1.1.0
        The class was renamed to :class:`GeocodeResult`.

    :meta private:
    """


def geocode(
    client: CasaGeoClient,
    queries: DataFrame,
    defaults: Mapping[str, Any] | None = None,
    *,
    address_details: bool = False,
    coordinates: bool = False,
    match_quality: bool = False,
) -> GeoDataFrame:
    """
    Geocode addresses.

    See :ref:`coder-geocode-queries` in the module documentation.

    Args:
        client (CasaGeoClient): The client object authorizing these queries.
        queries (~pandas.DataFrame): The dataframe of queries.
        defaults: An optional mapping of default values for missing input columns.
        address_details: Include additional address details in the result.
        coordinates: Include numeric coordinate columns in the result.
        match_quality: Include match quality scores in the result.

    Returns:
        ~geopandas.GeoDataFrame: The list of results as an EPSG:4326
        GeoDataFrame. The shape is described under
        :ref:`coder-geocode-output-columns` in the module documentation.

        The geometry column of the dataframe is the ``position`` column.
        If you want to work with navigation points instead, change it to
        the ``navigation`` column instead.

    Raises:
        InsufficientCreditsError: If the account does not have enough credits.
        CasaGeoError: If the request could not be executed for another reason.
    """
    mrs = geocode_results(
        client,
        queries,
        defaults,
        address_details=address_details,
        coordinates=coordinates,
        match_quality=match_quality,
    )
    return cast(GeoDataFrame, multi_results_to_dataframe(mrs))


def geocode_results(
    client: CasaGeoClient,
    queries: DataFrame,
    defaults: Mapping[str, Any] | None = None,
    *,
    address_details: bool = False,
    coordinates: bool = False,
    match_quality: bool = False,
) -> Generator[MultiResult[GeocodeResult]]:
    """:meta private:"""

    fallbacks = [defaults] if defaults else []

    ids = queries.get("id", queries.index).to_list()
    if any(dups := duplicates(ids)):
        raise ValueError(f"Duplicate ID values: {dups}")

    options = {
        "address_details": address_details,
        "coordinates": coordinates,
        "match_quality": match_quality,
    }

    jsonqueries = [
        delna({
            "address": q.get("address"),
            "country": q.get("country"),
            "state": q.get("state"),
            "county": q.get("county"),
            "city": q.get("city"),
            "district": q.get("district"),
            "street": q.get("street"),
            "housenumber": q.get("housenumber"),
            "postalcode": q.get("postalcode"),
            "position": and_then(getpoint(q, "position"), point_xy),
            "language": q.get("language", client.preferred_language),
            "political_view": q.get("political_view", client.preferred_political_view),
            "limit": q.get("limit", DEFAULT_GEOCODE_LIMIT),
            "countries": and_then(q.get("countries"), split_if_str(",")),
            "address_names_mode": q.get(
                "address_names_mode", DEFAULT_ADDRESS_NAMES_MODE
            ),
            "postal_code_mode": q.get("postal_code_mode", DEFAULT_POSTAL_CODE_MODE),
        })
        for q in to_records(queries, *fallbacks)
    ]

    # Convert to a list immediately to catch errors early.
    batches = list(batched(zip(ids, jsonqueries, strict=True), GEOCODE_CHUNK_SIZE))

    start_index = 0
    for batch in batches:
        try:
            json = client.request(
                "POST",
                "api/v2/address",
                json={
                    "options": options,
                    "queries": [q for _, q in batch],
                },
            )
            _logger.debug("Address Response: %r", json)
        except Exception as err:
            _logger.exception("Address Request Error")
            json = {
                "error": {
                    "code": "client_exception",
                    "message": f"{err.__class__.__name__}: {err}",
                },
            }

        yield MultiResult(
            json=json,
            ids=[i for i, _ in batch],
            options=options,
            result_type=GeocodeResult,
            start_index=start_index,
        )
        start_index += len(batch)


def poi(
    client: CasaGeoClient,
    queries: DataFrame,
    defaults: Mapping[str, Any] | None = None,
    *,
    address_details: bool = False,
    coordinates: bool = False,
    category_codes: bool = False,
) -> GeoDataFrame:
    """
    Search for points of interest (POI) around given positions.

    See :ref:`coder-poi-queries` in the module documentation.

    Args:
        client (CasaGeoClient): The client object authorizing these queries.
        queries (~pandas.DataFrame): The dataframe of queries.
        defaults: An optional mapping of default values for missing input columns.
        address_details: Include additional address details in the result.
        coordinates: Include numeric coordinate columns in the result.
        category_codes: Include HERE category, chain and food type identifiers in the result.

    Returns:
        ~geopandas.GeoDataFrame: The list of results as an EPSG:4326
        GeoDataFrame. The shape is described under
        :ref:`coder-poi-output-columns` in the module documentation.

        The geometry column of the dataframe is the ``position`` column.
        If you want to work with navigation points instead, change it to
        the ``navigation`` column instead.

    Raises:
        InsufficientCreditsError: If the account does not have enough credits.
        CasaGeoError: If the request could not be executed for another reason.
    """
    mrs = poi_results(
        client,
        queries,
        defaults,
        address_details=address_details,
        coordinates=coordinates,
        category_codes=category_codes,
    )
    return cast(GeoDataFrame, multi_results_to_dataframe(mrs))


def poi_results(
    client: CasaGeoClient,
    queries: DataFrame,
    defaults: Mapping[str, Any] | None = None,
    *,
    address_details: bool = False,
    coordinates: bool = False,
    category_codes: bool = False,
) -> Generator[MultiResult[PoiResult]]:
    """:meta private:"""

    fallbacks = [defaults] if defaults else []

    ids = queries.get("id", queries.index).to_list()
    if any(dups := duplicates(ids)):
        raise ValueError(f"Duplicate ID values: {dups}")

    options = {
        "address_details": address_details,
        "coordinates": coordinates,
        "category_codes": category_codes,
    }

    jsonqueries = [
        delna({
            "position": and_then(getpoint(q, "position"), point_xy),
            "language": q.get("language", client.preferred_language),
            "political_view": q.get("political_view", client.preferred_political_view),
            "limit": q.get("limit", DEFAULT_POI_LIMIT),
            "countries": and_then(q.get("countries"), split_if_str(",")),
            "address_names_mode": q.get(
                "address_names_mode", DEFAULT_ADDRESS_NAMES_MODE
            ),
            "postal_code_mode": q.get("postal_code_mode", DEFAULT_POSTAL_CODE_MODE),
        })
        for q in to_records(queries, *fallbacks)
    ]

    # Convert to a list immediately to catch errors early.
    batches = list(batched(zip(ids, jsonqueries, strict=True), POI_CHUNK_SIZE))

    start_index = 0
    for batch in batches:
        try:
            json = client.request(
                "POST",
                "api/v2/poi",
                json={
                    "options": options,
                    "queries": [q for _, q in batch],
                },
            )
            _logger.debug("POI Response: %r", json)
        except Exception as err:
            _logger.exception("POI Request Error")
            json = {
                "error": {
                    "code": "client_exception",
                    "message": f"{err.__class__.__name__}: {err}",
                },
            }

        yield MultiResult(
            json=json,
            ids=[i for i, _ in batch],
            options=options,
            result_type=PoiResult,
            start_index=start_index,
        )
        start_index += len(batch)


@deprecated("Function coder.address() is a deprecated alias for coder.geocode()")
def address(
    client: CasaGeoClient,
    queries: DataFrame,
    defaults: Mapping[str, Any] | None = None,
    *,
    address_details: bool = False,
    coordinates: bool = False,
    match_quality: bool = False,
) -> GeoDataFrame:
    """
    Deprecated alias for :func:`geocode`.

    .. version-deprecated:: 1.1.0
        The function was renamed to :func:`geocode`.
    """
    return geocode(
        client,
        queries,
        defaults,
        address_details=address_details,
        coordinates=coordinates,
        match_quality=match_quality,
    )


def _main(args: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Provides geocoding operations.",
        allow_abbrev=False,
    )
    subparsers = parser.add_subparsers(
        title="subcommands",
        required=True,
        metavar="COMMAND",
    )

    # Subcommand Parent Parser

    parent_parser = argparse.ArgumentParser(add_help=False, conflict_handler="resolve")
    common_params = parent_parser.add_argument_group(title="common parameters")
    common_params.add_argument(
        "--language",
        type=_util.cli_ietf_bcp47_language_tag,
        help="the preferred language for the response",
    )
    common_params.add_argument(
        "--political-view",
        type=_util.cli_iso3166_alpha3_country_code,
        help="the political view of the query regarding disputed territories",
    )
    common_params.add_argument(
        "--limit",
        type=_util.cli_positive_int,
        help="limit on the number of search results (max 100)",
    )
    common_params.add_argument(
        "--countries",
        type=_util.cli_iso3166_alpha3_country_code_list,
        help="limits the search to the specified countries",
    )
    common_params.add_argument(
        "--address-names-mode",
        choices=list(AddressNamesMode),
        help="the address names mode",
    )
    common_params.add_argument(
        "--postal-code-mode",
        choices=list(PostalCodeMode),
        help="the postal code mode",
    )
    common_params.add_argument(
        "--with-id",
        help="sets the value of the 'id' column",
        metavar="ID",
        dest="id",
    )

    # Address Subcommand

    address_parser = subparsers.add_parser(
        "address",
        help="geocode an address",
        description="Geocode an address using a free-form string or structured fields.",
        parents=[parent_parser],
        allow_abbrev=False,
    )
    address_parser.set_defaults(command=address)

    address_params = address_parser.add_argument_group(title="address parameters")
    address_params.add_argument(
        "address",
        nargs="?",
        help="free-form address string",
    )
    address_params.add_argument("--country", help="the name of a country")
    address_params.add_argument("--state", help="the name of a state or province")
    address_params.add_argument("--county", help="the name of a county")
    address_params.add_argument("--city", help="the name of a city")
    address_params.add_argument("--district", help="the name of a district")
    address_params.add_argument("--street", help="the name of a street")
    address_params.add_argument("--housenumber", help="a house number")
    address_params.add_argument("--postalcode", help="a postal code")
    address_params.add_argument(
        "--position",
        type=_util.cli_latlong_point,
        help="the search center position",
    )

    address_dfparams = address_parser.add_argument_group(title="dataframe parameters")
    address_dfparams.add_argument(
        "--with-address-details",
        action="store_true",
        help="include detailed address components in the output",
    )
    address_dfparams.add_argument(
        "--with-coordinates",
        action="store_true",
        help="include latitude and longitude in the output",
    )
    address_dfparams.add_argument(
        "--with-match-quality",
        action="store_true",
        help="include match quality information in the output",
    )
    address_dfparams.add_argument(
        "--with-navigation-points",
        action="store_true",
        help="include navigation points in the output",
    )

    # POI Subcommand

    poi_parser = subparsers.add_parser(
        "poi",
        help="search for points of interest",
        description="Search for points of interest (POI) around a given position.",
        parents=[parent_parser],
        allow_abbrev=False,
    )
    poi_parser.set_defaults(command=poi)

    poi_params = poi_parser.add_argument_group(title="poi parameters")
    poi_params.add_argument(
        "position",
        type=_util.cli_latlong_point,
        help="the search center position",
    )

    poi_dfparams = poi_parser.add_argument_group(title="dataframe parameters")
    poi_dfparams.add_argument(
        "--with-address-details",
        action="store_true",
        help="include detailed address components in the output",
    )
    poi_dfparams.add_argument(
        "--with-coordinates",
        action="store_true",
        help="include latitude and longitude in the output",
    )
    poi_dfparams.add_argument(
        "--with-category-codes",
        action="store_true",
        help="include HERE category codes in the output",
    )
    poi_dfparams.add_argument(
        "--with-navigation-points",
        action="store_true",
        help="include navigation points in the output",
    )

    # Main Function Body

    options = parser.parse_args(args)
    api_key = os.getenv("CASAGEOTOOLS_API_KEY") or sys.exit(
        "Please specify an API key in the environment variable CASAGEOTOOLS_API_KEY"
    )

    client = CasaGeoClient(api_key)
    queries = DataFrame([{k: v for k, v in vars(options).items() if v is not None}])
    kwargs = {
        k.removeprefix("with_"): v
        for k, v in vars(options).items()
        if k.startswith("with_")
    }
    results = options.command(client, queries, **kwargs)
    results.to_csv(sys.stdout, sep=";", index=False)


# if __name__ == "__main__":
#     try:
#         _main()
#     except CasaGeoError as e:
#         sys.exit(f"{e.__class__.__name__}: {e}")
