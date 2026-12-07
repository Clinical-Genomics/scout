# -*- coding: utf-8 -*-
import logging

from flask import Flask
from mongomock import MongoClient

from scout.adapter import MongoAdapter
from scout.server.extensions import store


def test_init_app_logs_connected_database(caplog) -> None:
    """Log the connected database name even when it differs from configuration."""
    app = Flask(__name__)
    database = MongoClient()["environment_database"]
    app.config.update(MONGO_DBNAME="configured_database", MONGO_DATABASE=database)
    adapter = MongoAdapter()

    with caplog.at_level(logging.INFO, logger="scout.adapter.mongo.base"):
        adapter.init_app(app)

    assert adapter.db is database
    assert "Database name: environment_database" in caplog.messages
    assert "Database name: configured_database" not in caplog.messages


def test_collection_stats(mock_app):
    """test the function that returns the stats for a database collection"""

    with mock_app.app_context():
        stats = store.collection_stats("case")
        assert "avgObjSize" in stats
