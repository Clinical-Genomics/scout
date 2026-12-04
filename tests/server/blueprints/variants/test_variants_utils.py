# -*- coding: utf-8 -*-
from flask import get_template_attribute

from scout.server.blueprints.variants.forms import FiltersForm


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
