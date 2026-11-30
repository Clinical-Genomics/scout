def test_managed_variants_chromosome_only_filter(adapter):
    query = adapter.add_options({}, {"chromosome": "1"})

    assert query == {"chromosome": "1"}


def test_managed_variants_coordinate_filter(adapter):
    query = adapter.add_options({}, {"chromosome": "1", "position": 100, "end": 200})

    assert query["chromosome"] == "1"
    assert query["$or"] == adapter.get_overlap_coords_query(100, 200)
