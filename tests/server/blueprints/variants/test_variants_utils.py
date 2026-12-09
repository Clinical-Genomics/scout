# -*- coding: utf-8 -*-
from flask import get_template_attribute

from scout.server.blueprints.variants.forms import FiltersForm
from scout.server.blueprints.variants.utils import update_case_panels


def test_modal_prompt_filter_name(app):
    # GIVEN an initialized app
    with app.test_client() as client:
        # WHILE collection a specific jinja macro
        macro = get_template_attribute("variants/utils.html", "modal_prompt_filter_name")
        # and passing to it the required parameters
        # Including a case without HPO phenotype or diagnosis (OMIM terms) assigned
        form = FiltersForm()
        html = macro(form)
        # THEN a string from the modal can be found in the output
        assert "Please name" in html


def test_cadd_cell_spliceai_score(app):
    """Test that the variants list tooltip displays the highest SpliceAI score."""
    with app.test_request_context():
        macro = get_template_attribute("variants/components.html", "cadd_cell")

        html = macro({"spliceai_scores": ["AAA:0.17", "BBB:0.9"]})

        assert "0.9 - Predicted impact on splicing" in html
        assert "Predicted impact on splicing" in html


def test_cadd_cell_spliceai_zero_score(app):
    """Test that a zero SpliceAI score is displayed in the variants list tooltip."""
    with app.test_request_context():
        macro = get_template_attribute("variants/components.html", "cadd_cell")

        html = macro({"spliceai_scores": [0.0]})

        assert "0.0 - No impact on splicing" in html
        assert "No impact on splicing" in html


def test_update_case_panels(adapter, testpanel_obj):
    """Test that a case gets the latest version of its panels, with the fields used by the variant pages."""

    # GIVEN a database with two versions of a hidden gene panel
    testpanel_obj["hidden"] = True
    adapter.panel_collection.insert_one(dict(testpanel_obj))
    testpanel_obj["version"] = testpanel_obj["version"] + 1
    adapter.panel_collection.insert_one(dict(testpanel_obj))

    # AND a case with that panel and a panel missing from the database
    case_obj = {
        "panels": [
            {"panel_name": testpanel_obj["panel_name"]},
            {"panel_name": "missing_panel"},
        ]
    }

    # WHEN updating the case panels
    update_case_panels(adapter, case_obj)

    # THEN only the latest version of the existing panel is added
    assert len(case_obj["latest_panels"]) == 1
    latest_panel = case_obj["latest_panels"][0]
    assert latest_panel["version"] == testpanel_obj["version"]

    # AND it has the panel name, id and gene identifiers used by the variant pages
    assert latest_panel["_id"]
    assert latest_panel["panel_name"] == testpanel_obj["panel_name"]
    assert latest_panel["hgnc_ids"] == [100, 222]
    assert [gene["symbol"] for gene in latest_panel["genes"]] == ["AAA", "BBB"]

    # AND the hidden panel is flagged as removed, while the missing panel is not
    assert case_obj["panels"][0]["removed"] is True
    assert case_obj["panels"][1]["removed"] is False
