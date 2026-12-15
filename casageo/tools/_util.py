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

"""Contains internal utils for dealing with the client"""

import contextlib
import re
from collections import ChainMap, Counter
from collections.abc import (
    Callable,
    Generator,
    Hashable,
    Iterable,
    Mapping,
    MutableMapping,
    Sequence,
)
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, cast, overload

import flexpolyline.decoding
import pandas as pd
import shapely
from shapely import Point
from shapely.errors import DimensionError

if TYPE_CHECKING:
    import shapely._typing  # pyright: ignore[reportMissingModuleSource]


ietf_bcp47_language_tag_pattern = re.compile(r"[A-Za-z0-9]+(-[A-Za-z0-9]+)*")
iso3166_alpha3_country_code_pattern = re.compile(r"[A-Z]{3}")
# https://www.here.com/docs/bundle/geocoding-and-search-api-developer-guide/page/topics-places/places-category-system-full.html
here_api_category_code_pattern = re.compile(r"!?\d{3}(-\d{4}){0,2}", re.ASCII)
# https://www.here.com/docs/bundle/geocoding-and-search-api-developer-guide/page/topics-places/places-chain-system-full.html
here_api_chain_code_pattern = re.compile(r"!?\d+", re.ASCII)
# https://www.here.com/docs/bundle/geocoding-and-search-api-developer-guide/page/topics-places/food-types-category-system-full.html
here_api_food_type_code_pattern = re.compile(r"!?\d{3}-\d{3}", re.ASCII)


def validate_ietf_bcp47_language_tag(string: str, /) -> str:
    if not ietf_bcp47_language_tag_pattern.fullmatch(string):
        raise ValueError(f"Invalid IETF BCP 47 language tag: {string!r}")
    return string


def validate_ietf_bcp47_language_tag_list(string: str, /, sep: str = ",") -> str:
    return sep.join(
        validate_ietf_bcp47_language_tag(tag)
        for part in string.split(sep)
        if (tag := part.strip())
    )


def validate_iso3166_alpha3_country_code(string: str, /) -> str:
    if not iso3166_alpha3_country_code_pattern.fullmatch(string):
        raise ValueError(f"Invalid ISO 3166-1 alpha-3 country code: {string!r}")
    return string


def validate_here_api_category_code(string: str, /) -> str:
    if not here_api_category_code_pattern.fullmatch(string):
        raise ValueError(f"Invalid HERE API category code: {string!r}")
    return string


def validate_here_api_chain_code(string: str, /) -> str:
    if not here_api_chain_code_pattern.fullmatch(string):
        raise ValueError(f"Invalid HERE API chain code: {string!r}")
    return string


def validate_here_api_food_type_code(string: str, /) -> str:
    if not here_api_food_type_code_pattern.fullmatch(string):
        raise ValueError(f"Invalid HERE API food type code: {string!r}")
    return string


def flexpolyline_points(encoded: str, /) -> "shapely._typing.GeoArray":
    """
    Decode a flexpolyline into an array of points.

    While flexpolyline encodes points as lat-lng, this function returns an array
    of lng-lat points to match GeoPandas.

    If the input contains a third dimension, it will be reflected in the output.
    The type of the third dimension is ignored. The third dimension can be
    removed using ``shapely.force_2d()``.

    Args:
        encoded: The encoded flexpolyline.

    Returns:
        shapely._typing.GeoArray: A NumPy array of points with either (lng, lat)
        or (lng, lat, z) coordinates, depending on whether the input contained a
        third dimension.
    """

    return shapely.points([  # pyright: ignore[reportReturnType]
        (lng, lat, *z) for lat, lng, *z in flexpolyline.decoding.iter_decode(encoded)
    ])


def dict_to_point(pos: Mapping[str, Any], /) -> Point | None:
    with contextlib.suppress(KeyError):
        return Point(pos["lng"], pos["lat"], pos["elv"])
    with contextlib.suppress(KeyError):
        return Point(pos["lng"], pos["lat"])
    return None


def duplicates[T: Hashable](iterable: Iterable[T], /) -> list[T]:
    return [elem for elem, cnt in Counter(iterable).items() if cnt > 1]


def get_average[T](data: Iterable[float], /, default: T = None) -> float | T:
    import statistics

    try:
        return statistics.mean(data)
    except statistics.StatisticsError:
        return default


def list_first[T, D](lst: Sequence[T], /, default: D = None) -> T | D:
    return lst[0] if lst else default


def rename(newname: str, /):
    def decorator(func):
        func.__name__ = newname
        return func

    return decorator


@overload
def and_then[T0](val: T0, /) -> T0: ...
@overload
def and_then[T0, T1](
    val: T0 | None,
    f1: Callable[[T0], T1 | None],
    /,
) -> T1 | None: ...
@overload
def and_then[T0, T1, T2](
    val: T0 | None,
    f1: Callable[[T0], T1 | None],
    f2: Callable[[T1], T2 | None],
    /,
) -> T2 | None: ...
@overload
def and_then[T0, T1, T2, T3](
    val: T0 | None,
    f1: Callable[[T0], T1 | None],
    f2: Callable[[T1], T2 | None],
    f3: Callable[[T2], T3 | None],
    /,
) -> T3 | None: ...
@overload
def and_then[T0, T1, T2, T3, T4](
    val: T0 | None,
    f1: Callable[[T0], T1 | None],
    f2: Callable[[T1], T2 | None],
    f3: Callable[[T2], T3 | None],
    f4: Callable[[T3], T4 | None],
    /,
) -> T4 | None: ...
@overload
def and_then[T0, T1, T2, T3, T4, T5](
    val: T0 | None,
    f1: Callable[[T0], T1 | None],
    f2: Callable[[T1], T2 | None],
    f3: Callable[[T2], T3 | None],
    f4: Callable[[T3], T4 | None],
    f5: Callable[[T4], T5 | None],
    /,
) -> T5 | None: ...
def and_then(val: Any | None, /, *funcs: Callable[[Any], Any | None]) -> Any | None:
    for func in funcs:
        if val is None:
            break
        val = func(val)
    return val


def isscalarna(x: Any, /) -> bool:
    return pd.api.types.is_scalar(x) and cast(bool, pd.isna(x))


def delna[K, V](d: Mapping[K, V], /) -> dict[K, V]:
    return {k: v for k, v in d.items() if not isscalarna(v)}


def replacena[K, V](d: Mapping[K, V], /) -> dict[K, V | None]:
    return {k: (None if isscalarna(v) else v) for k, v in d.items()}


def getpoint(q: Mapping[Hashable, Any], /, key: str) -> Point | None:
    # Dataframes may return None instead of KeyError so we have to check for both.

    if (p := cast(Any, q.get(key))) is not None:
        return Point(p)

    if (
        (lng := cast(Any, q.get(f"{key}_longitude"))) is not None  #
        and (lat := cast(Any, q.get(f"{key}_latitude"))) is not None
    ):
        if (elv := cast(Any, q.get(f"{key}_elevation"))) is not None:
            return Point(lng, lat, elv)
        return Point(lng, lat)

    return None


def point_xy(p: Point, /) -> tuple[float, float]:
    return (p.x, p.y)


def point_longitude(p: Point, /) -> float:
    return p.x


def point_latitude(p: Point, /) -> float:
    return p.y


def point_elevation(p: Point, /) -> float | None:
    try:
        return p.z
    except DimensionError:
        return None


def point_mvalue(p: Point, /) -> float | None:
    try:
        return p.m
    except DimensionError:
        return None


def enlist_if_str[T](s: str | T, /) -> list[str] | T:
    return [s] if isinstance(s, str) else s


def split_if_str(sep: str | None = None, maxsplit: int = -1):
    def splitter[T](s: str | T, /) -> list[str] | T:
        if isinstance(s, str):
            parts = map(str.strip, s.split(sep, maxsplit))
            return [part for part in parts if part]
        return s

    return splitter


def iso_datetime(value: datetime | str | Any) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, str):
        return datetime.fromisoformat(value).isoformat()
    raise TypeError(f"Expected datetime, got {type(value).__name__}")


def minutes_to_seconds(minutes: timedelta | float | int | Any) -> int:
    if isinstance(minutes, timedelta):
        return int(minutes.total_seconds())
    if isinstance(minutes, (int, float)):
        return int(minutes * 60)
    raise TypeError(f"Expected float, int, or timedelta, got {type(minutes).__name__}")


def seconds_to_minutes(seconds: timedelta | float | int | Any) -> int:
    if isinstance(seconds, timedelta):
        return int(seconds.total_seconds() / 60)
    if isinstance(seconds, (int, float)):
        return int(seconds / 60)
    raise TypeError(f"Expected float, int, or timedelta, got {type(seconds).__name__}")


def to_records(
    df: pd.DataFrame, /, *fallbacks: Mapping[str, Any]
) -> Generator[Mapping[Hashable, Any]]:
    chainmap = ChainMap(*cast(tuple[MutableMapping[Hashable, Any], ...], fallbacks))
    return (chainmap.new_child(replacena(r)) for r in df.to_dict(orient="records"))


@rename("IETF BCP47 language tag")
def cli_ietf_bcp47_language_tag(value: str, /) -> str:
    return validate_ietf_bcp47_language_tag(value)


@rename("ISO 3166-1 alpha-3 country code")
def cli_iso3166_alpha3_country_code(value: str, /) -> str:
    return validate_iso3166_alpha3_country_code(value)


@rename("comma-separated ISO 3166-1 alpha-3 country code list")
def cli_iso3166_alpha3_country_code_list(value: str, /) -> list[str]:
    return [validate_iso3166_alpha3_country_code(code) for code in value.split(",")]


@rename("Latitude,Longitude point")
def cli_latlong_point(value: str, /) -> Point:
    lat, lng = value.split(",")
    return Point(float(lng), float(lat))


@rename("positive integer")
def cli_positive_int(value: str, /) -> int:
    if (x := int(value)) > 0:
        return x
    raise ValueError("number must be greater than zero")


@rename("non-negative integer")
def cli_non_negative_int(value: str, /) -> int:
    if (x := int(value)) >= 0:
        return x
    raise ValueError("number must be non-negative")


@rename("ISO 8601 datetime")
def cli_datetime(value: str, /) -> datetime:
    return datetime.fromisoformat(value)


@rename("comma-separated feature list")
def cli_avoidable_feature_list(value: str, /) -> list[str]:
    from casageo.spatial import AvoidableFeature

    features = value.split(",")
    for feature in features:
        if feature not in AvoidableFeature:
            msg = f"avoidable features may only contain {[str(f) for f in AvoidableFeature]}, got {feature!r}"
            raise ValueError(msg)
    return features


@rename("comma-separated HERE API category code list")
def cli_here_api_category_code_list(value: str, /) -> list[str]:
    return [validate_here_api_category_code(code) for code in value.split(",")]


@rename("comma-separated HERE API chain code list")
def cli_here_api_chain_code_list(value: str, /) -> list[str]:
    return [validate_here_api_chain_code(code) for code in value.split(",")]


@rename("comma-separated HERE API food type code list")
def cli_here_api_food_type_code_list(value: str, /) -> list[str]:
    return [validate_here_api_food_type_code(code) for code in value.split(",")]
