import copy
import typing as t
from pathlib import Path

import pytest
from datasette.app import Datasette


@pytest.mark.asyncio
async def test_dashboard_chart(datasette: Datasette) -> None:
    dashboards = datasette._metadata["plugins"]["datasette-dashboards"]
    for slug, dashboard in dashboards.items():
        for chart_slug, chart in dashboard["charts"].items():
            props = chart.keys()
            response = await datasette.client.get(f"/-/dashboards/{slug}/{chart_slug}")
            assert response.status_code == 200
            assert '<li><a href="/-/dashboards">Dashboards</a></li>' in response.text
            assert f"<h1>{dashboard['title']}</h1>" in response.text
            if "title" in props:
                assert chart["title"] in response.text
            if "db" in props and "query" in props:
                assert "View and edit SQL" in response.text


@pytest.mark.asyncio
async def test_dashboard_chart_unknown_dashboard(datasette: Datasette) -> None:
    dashboards = datasette._metadata["plugins"]["datasette-dashboards"]
    dashboard = next(iter(dashboards.values()))
    chart_slug = next(iter(dashboard["charts"].items()))[0]

    response = await datasette.client.get(
        f"/-/dashboards/unknown-dashboard/{chart_slug}"
    )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_dashboard_chart_unknown_chart(datasette: Datasette) -> None:
    dashboards = datasette._metadata["plugins"]["datasette-dashboards"]
    slug = next(iter(dashboards.keys()))

    response = await datasette.client.get(f"/-/dashboards/{slug}/unknown-chart")
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_dashboard_chart_parameters(datasette: Datasette) -> None:
    response = await datasette.client.get(
        "/-/dashboards/job-dashboard/offers-day?date_start=2021-01-01"
    )
    assert response.status_code == 200
    assert (
        "SELECT date(date) as day, count(*) as count FROM offers_view WHERE TRUE  AND date \\u003e= date(:date_start)   GROUP BY day ORDER BY day"
        in response.text
    )


@pytest.mark.asyncio
async def test_dashboard_chart_parameters_bracket_field(
    datasette_db: Path, datasette_metadata: dict[str, t.Any]
) -> None:
    metadata = copy.deepcopy(datasette_metadata)
    metadata["plugins"]["datasette-dashboards"]["job-dashboard"]["charts"][
        "offers-day"
    ][
        "query"
    ] = "SELECT date(date) as day, count(*) as count FROM offers_view WHERE TRUE [[ AND [date] >= date(:date_start) ]] [[ AND [date] <= date(:date_end) ]] GROUP BY day ORDER BY day"
    datasette = Datasette([str(datasette_db)], metadata=metadata)

    response = await datasette.client.get(
        "/-/dashboards/job-dashboard/offers-day?date_start=2021-01-01"
    )
    assert response.status_code == 200
    assert (
        "SELECT date(date) as day, count(*) as count FROM offers_view WHERE TRUE  AND [date] \\u003e= date(:date_start)   GROUP BY day ORDER BY day"
        in response.text
    )


@pytest.mark.asyncio
async def test_dashboard_chart_parameters_empty(datasette: Datasette) -> None:
    response = await datasette.client.get(
        "/-/dashboards/job-dashboard/offers-day?date_start="
    )
    assert response.status_code == 200
    assert (
        "SELECT date(date) as day, count(*) as count FROM offers_view WHERE TRUE   GROUP BY day ORDER BY day"
        in response.text
    )


@pytest.mark.asyncio
async def test_dashboard_chart_no_filters(
    datasette_db: Path, datasette_metadata: dict[str, t.Any]
) -> None:
    metadata = copy.deepcopy(datasette_metadata)
    metadata["plugins"]["datasette-dashboards"]["job-dashboard"].pop("filters")
    datasette = Datasette([str(datasette_db)], metadata=metadata)

    response = await datasette.client.get("/-/dashboards/job-dashboard/offers-day")
    assert response.status_code == 200


@pytest.mark.asyncio
async def test_dashboard_chart_misconfigured_chart_type(
    datasette_db: Path, datasette_metadata: dict[str, t.Any]
) -> None:
    metadata = copy.deepcopy(datasette_metadata)
    metadata["plugins"]["datasette-dashboards"]["job-dashboard"]["charts"][
        "bad-chart"
    ] = {
        "title": "Misconfigured line chart",
        "db": "test",
        "query": "SELECT 1",
        "library": "line",
        "display": {"y": "count"},  # missing required "x"
    }
    datasette = Datasette([str(datasette_db)], metadata=metadata)

    response = await datasette.client.get("/-/dashboards/job-dashboard/bad-chart")
    assert response.status_code == 404
    assert "bad-chart" in response.text
    assert "missing required field" in response.text


@pytest.mark.asyncio
async def test_dashboard_chart_multiline_optional_clause(
    datasette_db: Path, datasette_metadata: dict[str, t.Any]
) -> None:
    metadata = copy.deepcopy(datasette_metadata)
    chart = metadata["plugins"]["datasette-dashboards"]["job-dashboard"]["charts"][
        "offers-day"
    ]
    chart["query"] = (
        "SELECT * FROM jobs WHERE TRUE [[\n"
        " AND date >= date(:date_start)\n"
        "]] [[ AND date <= date(:date_end) ]]"
    )
    for selection, expected, omitted in (
        ("date_start=2021-01-01", "AND date \\u003e= date(:date_start)", ":date_end"),
        ("date_end=2021-12-31", "AND date \\u003c= date(:date_end)", ":date_start"),
    ):
        datasette = Datasette([str(datasette_db)], metadata=copy.deepcopy(metadata))
        response = await datasette.client.get(
            f"/-/dashboards/job-dashboard/offers-day?{selection}"
        )
        assert response.status_code == 200
        assert "[[" not in response.text
        assert expected in response.text
        assert omitted not in response.text


@pytest.mark.asyncio
async def test_dashboard_chart_optional_clause_with_colon_in_literal(
    datasette_db: Path, datasette_metadata: dict[str, t.Any]
) -> None:
    metadata = copy.deepcopy(datasette_metadata)
    chart = metadata["plugins"]["datasette-dashboards"]["job-dashboard"]["charts"][
        "offers-day"
    ]
    chart["query"] = (
        "SELECT count(*) AS count FROM offers_view "
        "WHERE TRUE [[ AND '12:00' = '12:00' AND date >= date(:date_start) ]]"
    )

    datasette = Datasette([str(datasette_db)], metadata=copy.deepcopy(metadata))
    response = await datasette.client.get(
        "/-/dashboards/job-dashboard/offers-day?date_start=2021-01-01"
    )
    assert response.status_code == 200
    assert "[[" not in response.text
    assert "AND \\u002712:00\\u0027 = \\u002712:00\\u0027 AND date \\u003e= date(:date_start)" in response.text

    datasette_empty = Datasette([str(datasette_db)], metadata=copy.deepcopy(metadata))
    response_empty = await datasette_empty.client.get(
        "/-/dashboards/job-dashboard/offers-day"
    )
    assert response_empty.status_code == 200
    assert "[[" not in response_empty.text
    assert ":date_start" not in response_empty.text
    assert "12:00" not in response_empty.text


def test_replace_opts_in_query_ignores_colons_in_literals_identifiers_and_comments() -> None:
    from datasette_dashboards import replace_opts_in_query

    assert (
        replace_opts_in_query(
            "SELECT * FROM events WHERE TRUE [[ AND t = '12:00' AND category = :category ]]",
            {"category": "A"},
        )
        == "SELECT * FROM events WHERE TRUE  AND t = '12:00' AND category = :category "
    )
    assert (
        replace_opts_in_query(
            "SELECT * FROM events WHERE TRUE [[ AND t = 'it''s 12:00' AND category = :category ]]",
            {"category": "A"},
        )
        == "SELECT * FROM events WHERE TRUE  AND t = 'it''s 12:00' AND category = :category "
    )
    assert (
        replace_opts_in_query(
            'SELECT * FROM events WHERE TRUE [[ AND "col:1" = [col:2] AND category = :category ]]',
            {"category": "A"},
        )
        == 'SELECT * FROM events WHERE TRUE  AND "col:1" = [col:2] AND category = :category '
    )
    assert (
        replace_opts_in_query(
            "SELECT * FROM events WHERE TRUE [[ /* :ignored */ -- :also_ignored\n AND category = :category ]]",
            {"category": "A"},
        )
        == "SELECT * FROM events WHERE TRUE  /* :ignored */ -- :also_ignored\n AND category = :category "
    )
    assert (
        replace_opts_in_query(
            "SELECT * FROM events WHERE TRUE [[ AND t = '12:00' ]]",
            {"00": "should-not-match"},
        )
        == "SELECT * FROM events WHERE TRUE "
    )
