from flask import url_for

from scout.server.extensions import store


def test_acmg(app):
    # GIVEN an initialized app
    with app.test_client() as client:
        # the acmg endpoint endpoint should return an acmg json file
        resp = client.get("/api/v1/acmg")
        assert resp.status_code == 200
        assert resp.data


def test_ccv(app):
    # GIVEN an initialized app
    with app.test_client() as client:
        # the ccv endpoint endpoint should return an ccv json file
        resp = client.get("/api/v1/ccv")
        assert resp.status_code == 200
        assert resp.data


def test_cnv_acmg_api(app):
    """Test the CNV classification endpoint."""
    with app.test_client() as client:
        # WHEN asking for a classification without a CNV type
        resp = client.get("/api/v1/cnv_acmg?criterion=2A")
        # THEN the request is refused
        assert resp.status_code == 400

        # WHEN asking for a loss classification with suggested and given points
        resp = client.get(
            "/api/v1/cnv_acmg?type=cnv_loss&criterion=1A&criterion=3C:0.5&criterion=PVS1"
        )
        # THEN the points are summed, unknown criteria ignored, and the CNV classified
        assert resp.status_code == 200
        assert resp.json["points"] == 0.5
        assert resp.json["criteria_points"] == {"1A": 0, "3C": 0.5}
        assert resp.json["classification"] == "uncertain_significance"
        assert resp.json["conflicts"] == []

        # WHEN combining criteria that should not be combined
        resp = client.get("/api/v1/cnv_acmg?type=cnv_gain&criterion=1B&criterion=2C")
        # THEN a conflict is reported
        assert resp.json["classification"] == "benign"
        assert resp.json["conflicts"]


def _insert_cnv(sv_variant_obj: dict, sub_category: str = "del") -> dict:
    """Insert a CNV with a known interval and return it."""
    sv_variant_obj.update(
        {
            "sub_category": sub_category,
            "chromosome": "1",
            "end_chrom": "1",
            "position": 1000000,
            "end": 2000000,
        }
    )
    sv_variant_obj.pop("acmg_classification", None)
    store.variant_collection.insert_one(sv_variant_obj)
    return sv_variant_obj


def test_variant_cnv_acmg_get(app, institute_obj, case_obj, sv_variant_obj):
    """Test the CNV classification form, with hints."""
    # GIVEN a deletion in the database
    variant = _insert_cnv(sv_variant_obj)
    # GIVEN an established HI gene that it overlaps completely
    store.hgnc_collection.insert_one(
        {
            "hgnc_id": 999999,
            "hgnc_symbol": "HIGENE",
            "build": "37",
            "chromosome": "1",
            "start": 1500000,
            "end": 1600000,
            "haploinsufficiency": "Sufficient Evidence for Haploinsufficiency",
            "triplosensitivity": "No Evidence for Triplosensitivity",
        }
    )

    with app.test_client() as client:
        client.get(url_for("auto_login"))
        # WHEN opening the CNV classification form
        resp = client.get(
            url_for(
                "classify.variant_cnv_acmg",
                institute_id=institute_obj["internal_id"],
                case_name=case_obj["display_name"],
                variant_id=variant["_id"],
            )
        )
        # THEN the loss rubric is shown, with the HI gene as a hint
        assert resp.status_code == 200
        html = resp.data.decode()
        assert 'name="classification_type" value="cnv_loss"' in html
        assert "HIGENE" in html
        assert "2D-4" in html

        # WHEN asking for the gain rubric
        resp = client.get(
            url_for(
                "classify.variant_cnv_acmg",
                institute_id=institute_obj["internal_id"],
                case_name=case_obj["display_name"],
                variant_id=variant["_id"],
                type="cnv_gain",
            )
        )
        # THEN the gain rubric is shown
        html = resp.data.decode()
        assert 'name="classification_type" value="cnv_gain"' in html
        assert "2L" in html


def test_variant_cnv_acmg_post(app, institute_obj, case_obj, sv_variant_obj):
    """Test saving, showing and deleting a CNV classification."""
    # GIVEN a deletion in the database without evaluations
    variant = _insert_cnv(sv_variant_obj)
    store.acmg_collection.delete_many({})

    with app.test_client() as client:
        client.get(url_for("auto_login"))
        # WHEN posting a CNV loss classification, with points outside the allowed range for 2C-1
        resp = client.post(
            url_for(
                "classify.variant_cnv_acmg",
                institute_id=institute_obj["internal_id"],
                case_name=case_obj["display_name"],
                variant_id=variant["_id"],
            ),
            data={
                "classification_type": "cnv_loss",
                "criteria": ["1A", "2C-1", "3A"],
                "points-2C-1": "5",
                "comment-2C-1": "Covers the 5' end of an HI gene",
                "action": "stay",
            },
        )
        # THEN the user is sent to the saved evaluation
        assert resp.status_code == 302

        # THEN the evaluation is stored as a CNV loss evaluation, with points limited to the range
        evaluation_obj = store.acmg_collection.find_one()
        assert evaluation_obj["classification_type"] == "cnv_loss"
        assert evaluation_obj["classification"] == "pathogenic"
        points = {
            criterion["term"]: criterion["points"] for criterion in evaluation_obj["criteria"]
        }
        assert points == {"1A": 0, "2C-1": 1.0, "3A": 0}

        # THEN the variant gets the ACMG classification
        assert store.variant_collection.find_one({"_id": variant["_id"]})["acmg_classification"]

        # THEN the SV variant page lists the evaluation with its CNV points
        resp = client.get(
            url_for(
                "variant.sv_variant",
                institute_id=institute_obj["internal_id"],
                case_name=case_obj["display_name"],
                variant_id=variant["_id"],
            )
        )
        assert resp.status_code == 200
        assert "CNV loss score 1.00" in resp.data.decode()

        # WHEN showing the evaluation
        resp = client.get(url_for("classify.evaluation", evaluation_id=evaluation_obj["_id"]))
        # THEN it is shown on the CNV form
        assert resp.status_code == 200
        assert "Covers the 5&#39; end of an HI gene" in resp.data.decode()

        # WHEN editing the evaluation
        resp = client.get(
            url_for("classify.evaluation", evaluation_id=evaluation_obj["_id"], edit=True)
        )
        # THEN the form has a live summary and can reclassify, staying or returning to the variant
        html = resp.data.decode()
        assert 'id="classification_summary"' in html
        assert 'value="stay" class="btn btn-primary btn-lg flex-fill">Reclassify<' in html
        assert (
            'value="return" class="btn btn-primary btn-lg flex-fill">Reclassify and return<' in html
        )

        # WHEN reclassifying and returning
        resp = client.post(
            url_for(
                "classify.variant_cnv_acmg",
                institute_id=institute_obj["internal_id"],
                case_name=case_obj["display_name"],
                variant_id=variant["_id"],
            ),
            data={"classification_type": "cnv_loss", "criteria": ["1A", "2A"], "action": "return"},
        )
        # THEN the user is sent back to the variant page
        assert resp.status_code == 302
        assert resp.headers["Location"].endswith(f"/sv/variants/{variant['_id']}")
        store.acmg_collection.delete_many({"_id": {"$ne": evaluation_obj["_id"]}})

        # WHEN deleting the evaluation
        client.post(url_for("classify.evaluation", evaluation_id=evaluation_obj["_id"]))
        # THEN the variant classification is reset
        assert store.acmg_collection.find_one() is None
        assert "acmg_classification" not in store.variant_collection.find_one(
            {"_id": variant["_id"]}
        )


def test_variant_cnv_acmg_post_unknown_type(app, institute_obj, case_obj, sv_variant_obj):
    """Test that a CNV classification with an unknown type is not saved."""
    variant = _insert_cnv(sv_variant_obj)
    store.acmg_collection.delete_many({})

    with app.test_client() as client:
        client.get(url_for("auto_login"))
        client.post(
            url_for(
                "classify.variant_cnv_acmg",
                institute_id=institute_obj["internal_id"],
                case_name=case_obj["display_name"],
                variant_id=variant["_id"],
            ),
            data={"classification_type": "snv", "criteria": ["2A"]},
        )
        assert store.acmg_collection.find_one() is None


def test_evaluations_not_accessible_without_case_access(
    app, institute_obj, case_obj, user_obj, sv_variant_obj
):
    """Test that ACMG and ClinGen-CGC-VIGG evaluations can't be shown or deleted by users
    without access to their case."""

    # GIVEN a variant with an ACMG and a ClinGen-CGC-VIGG evaluation
    sv_variant_obj.pop("acmg_classification", None)
    store.variant_collection.insert_one(sv_variant_obj)
    store.submit_evaluation(
        variant_obj=sv_variant_obj,
        user_obj=user_obj,
        institute_obj=institute_obj,
        case_obj=case_obj,
        link="a_link",
        classification="benign",
    )
    store.submit_ccv_evaluation(
        variant_obj=sv_variant_obj,
        user_obj=user_obj,
        institute_obj=institute_obj,
        case_obj=case_obj,
        link="a_link",
        classification="oncogenic",
    )
    acmg_evaluation = store.acmg_collection.find_one()
    ccv_evaluation = store.ccv_collection.find_one()
    assert acmg_evaluation
    assert ccv_evaluation

    # GIVEN a logged in user without access to the institute of the evaluations
    with app.test_client() as client:
        client.get(url_for("auto_login_not_authorized"))

        for endpoint, evaluation in (
            ("classify.evaluation", acmg_evaluation),
            ("classify.ccv_evaluation", ccv_evaluation),
        ):
            url = url_for(endpoint, evaluation_id=evaluation["_id"])

            # WHEN showing the evaluation THEN access is denied
            assert client.get(url).status_code == 403

            # WHEN deleting the evaluation THEN access is denied
            assert client.post(url).status_code == 403

        # THEN both evaluations still exist
        assert store.acmg_collection.find_one({"_id": acmg_evaluation["_id"]})
        assert store.ccv_collection.find_one({"_id": ccv_evaluation["_id"]})
